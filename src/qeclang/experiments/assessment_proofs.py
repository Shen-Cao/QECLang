"""Bounded native evidence preparation for CSS assessments (no publication)."""
from copy import deepcopy
from dataclasses import fields

from qeclang.analysis.certificate_io import certificate_record, verify_certificate_record
from qeclang.analysis.certificates import LogicalWitness, certify_rank
from qeclang.analysis.logicals import css_logicals
from qeclang.analysis.low_weight import certify_low_weight, low_weight_id
from qeclang.workflow.low_weight_payload import BRANCH_SCHEMA, exclusion_payload
from qeclang.workflow.json_input import JSONLimits, validate_json_data


class EvidenceFailure(Exception):
    """Prepared data failed an independent or structural evidence check."""
    def __init__(self, stage, reason):
        self.stage = stage
        super().__init__(reason)


def checked_ranks(code, limits, result):
    ranks = {}
    for sector, matrix in (('x', code.hx), ('z', code.hz)):
        proof = certify_rank(matrix, max_bits=limits.max_rank_bits)
        try:
            record = certificate_record(matrix, proof)
        except (ValueError, TypeError) as error:
            raise EvidenceFailure('rank', f'{sector} rank evidence is invalid') from error
        if not verify_certificate_record(matrix, record, max_axis=limits.max_axis,
                                         max_bits=limits.max_rank_bits):
            raise EvidenceFailure('rank', f'{sector} rank record failed independent verification')
        result['rank_certificates'][sector] = record
        result['work']['rank_records_verified'] += 1
        ranks[sector] = record['claim']['rank']
    k = code.n - ranks['x'] - ranks['z']
    if not 0 <= k <= code.n:
        raise EvidenceFailure('rank', 'checked ranks are inconsistent with a CSS code')
    result.update(rank_x=ranks['x'], rank_z=ranks['z'], k=k)


def _checked_upper(code, record):
    if not verify_certificate_record(code, record, max_axis=code.n, max_bits=2*code.n):
        raise EvidenceFailure('upper_witness', 'logical upper witness failed independent verification')
    return record


def supplied_uppers(code, supplied, limits, result):
    """Admit externally obtained witnesses on this exact presentation."""
    if (type(supplied) is not dict or len(supplied) > 2
            or any(type(key) is not str or key not in ('x', 'z') for key in supplied)):
        raise ValueError('upper_witnesses must be a mapping from x/z to portable certificates')
    reader = limits.inspection.artifacts
    policy = JSONLimits(**{item.name: getattr(reader, item.name) for item in fields(JSONLimits)})
    validate_json_data(supplied, limits=policy)
    for sector, entry in result['sectors'].items():
        if sector not in supplied:
            entry['status'] = 'missing_upper'
            continue
        record = _checked_upper(code, deepcopy(supplied[sector]))
        if record.get('kind') != 'css_logical' or record['claim'].get('sector') != sector:
            raise EvidenceFailure('supplied_upper', 'upper witness uses a different kind or sector')
        entry.update(initial_upper=record['claim']['distance_upper_bound'], upper_witness=record, status='upper_ready')
        result['work']['initial_witnesses_verified'] += 1


def initial_uppers(code, result):
    logicals = css_logicals(code)
    if len(logicals.x) != result['k'] or len(logicals.z) != result['k']:
        raise EvidenceFailure('upper_basis', 'logical basis disagrees with certified dimension')
    for sector, operators, duals in (('x', logicals.x, logicals.z), ('z', logicals.z, logicals.x)):
        operator, dual = min(zip(operators, duals), key=lambda pair: (pair[0].bit_count(), *pair))
        try:
            record = certificate_record(code, LogicalWitness(sector, operator, dual, operator.bit_count()))
        except (ValueError, TypeError) as error:
            raise EvidenceFailure('upper_witness', 'initial logical representative is invalid') from error
        record = _checked_upper(code, record)
        result['sectors'][sector].update(initial_upper=operator.bit_count(), upper_witness=record,
                                          status='upper_ready')
        result['work']['initial_witnesses_verified'] += 1


def exclusion_attempts(code, limits, result, *, permutations=()):
    """Try weight3, then smaller layers only after an actual found witness.

    Every call receives the aggregate remainder. No producer refusal is
    interpreted as a lower bound; a refusal ends that sector's producer path.
    """
    for sector in ('x', 'z'):
        entry = result['sectors'][sector]
        if entry['upper_witness'] is None:
            continue
        through = limits.exclusion_through
        if through >= 4 or limits.exclusion_method == 'syndrome_branch':
            through = min(through, entry['upper_witness']['claim']['distance_upper_bound'] - 1)
        while through >= 1:
            remaining = limits.max_exclusion_steps - result['work']['exclusion_steps']
            options = dict(max_steps=remaining, max_axis=limits.max_axis, max_bits=limits.max_exclusion_bits,
                           max_indices=limits.max_exclusion_indices)
            if limits.exclusion_method == 'syndrome_branch':
                from qeclang.analysis.syndrome_branch import branch_record_id, certify_syndrome_branch
                record = certify_syndrome_branch(code, sector, through, permutations=permutations, **options)
                identity = branch_record_id
            else:
                record = certify_low_weight(code, sector, through=through, **options)
                identity = low_weight_id
            try:
                exclusion_payload(record)
            except (ValueError, TypeError) as error:
                raise EvidenceFailure('exclusion_producer', 'producer returned malformed exclusion data') from error
            if ((limits.exclusion_method == 'syndrome_branch') != (record['schema'] == BRANCH_SCHEMA)
                    or (record['schema'] == BRANCH_SCHEMA and record['status'] != 'budget_exhausted'
                        and record['permutations'] != permutations)):
                raise EvidenceFailure('exclusion_producer', 'report differs from the requested method or symmetries')
            if (record['source'] != result['source'] or record['sector'] != sector or record['through'] != through
                    or record['record_id'] != identity(record) or record['steps'] > remaining):
                raise EvidenceFailure('exclusion_producer', 'producer report violates source/request/work binding')
            result['work']['exclusion_steps'] += record['steps']
            result['work']['exclusion_calls'] += 1
            entry['attempts'].append({'through': through, 'step_allowance': remaining,
                                      'steps': record['steps'], 'status': record['status'], 'record': record})
            if record['status'] == 'excluded':
                entry['selected_exclusion'] = record
                break
            if record['status'] == 'budget_exhausted':
                break
            found = _checked_upper(code, record['witness'])
            if found['claim']['sector'] != sector:
                raise EvidenceFailure('upper_witness', 'found witness uses a different sector')
            if found['claim']['distance_upper_bound'] < entry['upper_witness']['claim']['distance_upper_bound']:
                entry['upper_witness'] = found
            weight = entry['upper_witness']['claim']['distance_upper_bound']
            through = min(through-1, weight-1)
