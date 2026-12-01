"""Independently checked, bounded CSS evidence assessments for study comparison."""
from dataclasses import asdict, dataclass, field

from qeclang.algebra import BinaryMatrix
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.codes import CSSCode
from qeclang.io import to_dict
from qeclang.workflow import ExecutionLimits, InspectionLimits, Program, execute, inspect_run
from qeclang.workflow.json_input import JSONLimitExceeded
from qeclang.workflow.low_weight_payload import LowWeightPayloadLimitExceeded, permutation_entries
from .assessment_proofs import EvidenceFailure, checked_ranks, exclusion_attempts, initial_uppers, supplied_uppers

SCHEMA = 'qeclang.css_assessment.v1'


@dataclass(frozen=True)
class AssessmentLimits:
    """Separate payload/work budgets; none is a peak-memory or wall-time promise.

    Rank payload and auxiliary row counts are aggregate two-certificate proxies.
    The row cap also bounds zero-width matrices in rank-zero certificates.
    Basis payload bounds exact logical-frame preparation before elimination;
    generic elimination time is outside the counted work units and is limited
    only indirectly by admitted dimensions and payload. Exclusion steps are shared across X/Z and
    every strictly smaller retry. Execution and independent inspection use their
    own explicit policies; no stored study result supplies any assurance.
    """
    max_axis: int = 128
    max_matrix_bits: int = 2_000_000
    max_rank_bits: int = 8_000_000
    max_rank_rows: int = 100_000
    max_basis_bits: int = 8_000_000
    max_exclusion_steps: int = 1_000_000
    max_exclusion_bits: int = 8_000_000
    max_exclusion_indices: int = 100_000
    execution: ExecutionLimits = field(default_factory=lambda: ExecutionLimits(
        max_candidates=0, max_exclusion_steps=0, max_rank_steps=0, max_basis_bits=0))
    inspection: InspectionLimits = field(default_factory=InspectionLimits)
    exclusion_through: int = 3
    exclusion_method: str = 'syndrome_classes'

    def __post_init__(self):
        for name in ('max_axis', 'max_matrix_bits', 'max_rank_bits', 'max_rank_rows', 'max_basis_bits',
                     'max_exclusion_steps', 'max_exclusion_bits', 'max_exclusion_indices'):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f'{name} must be a nonnegative integer')
        if not isinstance(self.execution, ExecutionLimits) or not isinstance(self.inspection, InspectionLimits):
            raise TypeError('assessment requires ExecutionLimits and InspectionLimits policies')
        if (type(self.exclusion_through) is not int or self.exclusion_through < 1
                or self.exclusion_through.bit_length() > 4096):
            raise ValueError('exclusion_through must be a positive portable integer')
        if self.exclusion_method not in ('syndrome_classes', 'syndrome_branch'):
            raise ValueError('unknown exclusion_method')


def _base(code, limits):
    return {'schema': SCHEMA, 'status': 'partial', 'n': code.n, 'k': None,
            'rank_x': None, 'rank_z': None, 'source': None,
            'rank_certificates': {'x': None, 'z': None},
            'sectors': {s: {'status': 'not_attempted', 'initial_upper': None, 'upper_witness': None,
                            'attempts': [], 'selected_exclusion': None, 'interval': None,
                            'interval_node': None} for s in ('x', 'z')},
            'pauli': None, 'pauli_node': None, 'program': None, 'run': None, 'inspection': None,
            'work': {'input_matrix_bits': 0, 'rank_proxy_bits': 0, 'rank_proxy_rows': 0,
                     'basis_proxy_bits': 0,
                     'rank_records_verified': 0, 'initial_witnesses_verified': 0,
                     'exclusion_steps': 0, 'exclusion_calls': 0, 'execution': None, 'inspection': None},
            'limits': asdict(limits), 'stage': 'input', 'reason': None,
            'assurance': 'no_checked_distance_claim'}


def _refuse(result, stage, reason, *, status='partial'):
    result.update(status=status, stage=stage, reason=reason)
    return result


def _program(code, sectors):
    source = to_dict(code)
    source.pop('name', None)
    nodes = [dict(id='code', op='css.literal', inputs=[], params={'code': source})]
    baselines, selected = {}, {}
    for sector, entry in sectors.items():
        if entry['upper_witness'] is None:
            continue
        upper, baseline = sector+'_upper', sector+'_witness_distance'
        nodes += [dict(id=upper, op='css.import_witness', inputs=['code'],
                        params={'certificate': sectors[sector]['upper_witness']}),
                  dict(id=baseline, op='css.witness_distance', inputs=['code', upper], params={})]
        baselines[sector] = selected[sector] = baseline
    outputs = ['code', *baselines.values()]
    if len(baselines) == 2:
        nodes.append(dict(id='witness_distance', op='css.full_distance',
                          inputs=['code', baselines['x'], baselines['z']], params={}))
        outputs.append('witness_distance')
    for sector in baselines:
        proof = sectors[sector]['selected_exclusion']
        if proof is None:
            continue
        absence, combined = sector+'_exclusion', sector+'_distance'
        nodes += [dict(id=absence, op='css.import_exclusion', inputs=['code'], params={'record': proof}),
                  dict(id=combined, op='css.combine_distance',
                       inputs=['code', absence, sector+'_upper'], params={})]
        selected[sector] = combined
    if len(selected) == 2 and selected != baselines:
        nodes.append(dict(id='distance', op='css.full_distance',
                          inputs=['code', selected['x'], selected['z']], params={}))
    for name in (*selected.values(), nodes[-1]['id']):
        if name not in outputs:
            outputs.append(name)
    return Program.from_dict({'schema': 'qeclang.program.v1', 'nodes': nodes, 'outputs': outputs})


def _checked_intervals(result):
    review, run = result['inspection'], result['run']
    if review['status'] not in ('checked', 'checked_prefix'):
        return
    for claim in review['claims']:
        if claim['predicate'] not in ('sector_distance', 'logical_distance'):
            continue
        value = run['artifacts'][claim['evidence']]['payload']
        if value['sector'] == 'pauli':
            result['pauli'], result['pauli_node'] = value.copy(), claim['node']
        else:
            result['sectors'][value['sector']].update(interval=value.copy(), interval_node=claim['node'],
                                                      status=value['status'])
    if result['pauli'] is not None:
        result['assurance'] = 'independently_checked_finite_intervals'
    elif any(sector['interval'] is not None for sector in result['sectors'].values()):
        result['assurance'] = 'independently_checked_sector_interval'


def assess_css(code: CSSCode, *, limits=AssessmentLimits(), upper_witnesses=None, site_permutations=None) -> dict:
    """Prepare native evidence, execute an explicit program, and inspect its claims.

    Initial logical representatives supply independently verified upper witnesses.
    Passing a mapping of sector labels to portable logical certificates uses
    only those supplied uppers and skips the logical-basis allocation. A single
    valid sector can yield a checked sector interval.
    By default every sector attempts through=3. Higher-weight half-support
    requests are capped below a verified upper weight. A found witness of weight w>1 triggers a
    smaller exclusion request through min(w,current_best_upper)-1. All producer
    attempts retain their record and allowance, including budget refusals.

    sectors[s].interval and pauli contain only inspected finite distance_claim
    payloads. Their interval_node/pauli_node names select portable archive claims.
    The program establishes witness-only baselines before stronger joins, so an
    execution refusal may retain useful checked-prefix intervals. A reader refusal
    releases no distance claims. Rank records are checked separately; k stays None
    until both verify, and k=0 never receives a finite distance.
    """
    if not isinstance(code, CSSCode) or not isinstance(limits, AssessmentLimits):
        raise TypeError('assessment requires a packed CSSCode and AssessmentLimits')
    if not isinstance(code.hx, BinaryMatrix) or not isinstance(code.hz, BinaryMatrix) or code.hx.ncols != code.hz.ncols:
        raise ValueError('malformed packed CSS matrices')
    if code.n.bit_length() > 4096:
        raise ValueError('source dimension exceeds portable integer bounds')
    result = _base(code, limits)
    result['upper_source'] = 'paired_logical_basis' if upper_witnesses is None else 'supplied_certificates'
    n, mx, mz = code.n, code.hx.nrows, code.hz.nrows
    result['work']['input_matrix_bits'] = (mx+mz)*n + mx*mz
    if max(n, mx, mz) > limits.max_axis or result['work']['input_matrix_bits'] > limits.max_matrix_bits:
        return _refuse(result, 'input', 'packed axes or validation payload exceed limits', status='budget_exhausted')
    permutations = [] if site_permutations is None else site_permutations
    if type(permutations) is not list or (permutations and limits.exclusion_method != 'syndrome_branch'):
        raise ValueError('site permutations require a JSON array and the syndrome_branch method')
    try:
        permutation_entries(permutations, width=n, max_indices=limits.max_exclusion_indices)
    except LowWeightPayloadLimitExceeded as error:
        return _refuse(result, 'symmetry_admission', str(error), status='budget_exhausted')
    if any((x & z).bit_count() % 2 for x in code.hx.rows for z in code.hz.rows):
        raise ValueError('input CSS checks do not commute')
    result['source'] = presentation_fingerprint(code)
    rank_bits = sum(m*n + 2*min(m, n)*(m+n) for m in (mx, mz))
    rank_rows = sum(m+n+2*min(m, n) for m in (mx, mz))
    result['work']['rank_proxy_bits'] = rank_bits
    result['work']['rank_proxy_rows'] = rank_rows
    if rank_bits > limits.max_rank_bits or rank_rows > limits.max_rank_rows:
        return _refuse(result, 'rank', 'aggregate rank-certificate payload or rows exceed limits', status='budget_exhausted')
    try:
        checked_ranks(code, limits, result)
        if upper_witnesses is not None:
            supplied_uppers(code, upper_witnesses, limits, result)
        if result['k'] == 0:
            result.update(status='no_logicals', stage='complete', assurance='independently_checked_ranks')
            for sector in result['sectors'].values():
                sector['status'] = 'no_logicals'
            return result
        if upper_witnesses is None:
            basis_bits = 8*n*n + 2*(mx+mz)*(n+1)
            result['work']['basis_proxy_bits'] = basis_bits
            if basis_bits > limits.max_basis_bits:
                return _refuse(result, 'upper_basis', 'logical-basis payload exceeds max_basis_bits')
            initial_uppers(code, result)
        elif not upper_witnesses:
            return _refuse(result, 'supplied_upper', 'no logical upper witnesses were supplied')
        exclusion_attempts(code, limits, result, permutations=permutations)
    except JSONLimitExceeded as error:
        return _refuse(result, 'supplied_upper', str(error), status='budget_exhausted')
    except EvidenceFailure as error:
        return _refuse(result, error.stage, str(error))
    try:
        program = _program(code, result['sectors'])
    except ValueError as error:
        return _refuse(result, 'program_admission', str(error))
    result['program'] = program.to_dict()
    result['run'] = execute(program, limits=limits.execution)
    result['work']['execution'] = result['run']['ledger']
    result['inspection'] = inspect_run(program, result['run'], limits=limits.inspection, allow_prefix=True)
    result['work']['inspection'] = result['inspection']['reader_usage']
    _checked_intervals(result)
    if result['run']['status'] != 'completed' or result['inspection']['status'] != 'checked':
        return _refuse(result, 'execution_or_inspection',
                       f"execution={result['run']['status']}; inspection={result['inspection']['status']}")
    if result['pauli'] is None:
        if upper_witnesses is not None and len(upper_witnesses) < 2:
            return _refuse(result, 'supplied_upper', 'a full interval requires both sector premises')
        return _refuse(result, 'inspection', 'no independently checked full-distance claim was emitted')
    result.update(status=result['pauli']['status'], stage='complete')
    return result


__all__ = ['AssessmentLimits', 'assess_css', 'SCHEMA']
