"""Execution and reader obligations for bounded, degeneracy-aware CSS exclusions."""
from qeclang.analysis.certificate_io import presentation_fingerprint, verify_certificate_record
from .budget import BudgetExceeded
from .lift_inspection import InspectionQuota
from .low_weight_payload import BRANCH_SCHEMA
from .relations import RelationError


def _payload(source, exclusion, upper):
    """Combine evidence after both premises have been checked on this source."""
    if (exclusion['source'] != presentation_fingerprint(source) or upper['source'] != exclusion['source']
            or upper['claim']['sector'] != exclusion['sector']):
        raise RelationError('exclusion and upper witness must share a source and sector')
    low = exclusion['through'] + 1
    high = upper['claim']['distance_upper_bound']
    if low > high:
        raise RelationError('checked upper witness conflicts with checked exclusion')
    return {'schema': 'qeclang.workflow.distance_claim.v1', 'source': upper['source'],
            'sector': exclusion['sector'], 'lower_bound': low, 'upper_bound': high,
            'status': 'exact' if low == high else 'bounded'}


def combine_sectors(code, first, second):
    """Take the minimum sector distance using already verified finite intervals."""
    source = presentation_fingerprint(code)
    if (first['source'] != source or second['source'] != source
            or {first['sector'], second['sector']} != {'x', 'z'}):
        raise RelationError('full CSS distance requires one X and one Z claim on this presentation')
    low = min(first['lower_bound'], second['lower_bound'])
    high = min(first['upper_bound'], second['upper_bound'])
    return {'schema': 'qeclang.workflow.distance_claim.v1', 'source': source,
            'sector': 'pauli', 'lower_bound': low, 'upper_bound': high,
            'status': 'exact' if low == high else 'bounded'}


def witness_interval(code, witness):
    """Establish finite [1,w] from a source-bound nontrivial logical witness.

    Logical existence follows from the odd-pairing certificate. The lower bound
    one is universal for a nontrivial physical Pauli; no excluded search layer,
    logical-dimension computation, or producer distance status is used.
    Workflow execution bounds this parity/fingerprint work by admitted matrix
    axes, payload and node counts, without adding an arithmetic ledger counter.
    Standalone inspection additionally charges its certificate-node budget.
    """
    if (type(witness) is not dict or witness.get('kind') != 'css_logical'
            or not verify_certificate_record(code, witness, max_axis=code.n, max_bits=2*code.n)):
        raise RelationError('witness distance requires a valid source-bound CSS logical certificate')
    claim = witness['claim']
    high = claim['distance_upper_bound']
    return {'schema': 'qeclang.workflow.distance_claim.v1', 'source': witness['source'],
            'sector': claim['sector'], 'lower_bound': 1, 'upper_bound': high,
            'status': 'exact' if high == 1 else 'bounded'}


def _check_exclusion(code, record, **limits):
    if record.get('schema') == BRANCH_SCHEMA:
        from qeclang.analysis.syndrome_branch_check import check_syndrome_branch
        return check_syndrome_branch(code, record, **limits)
    from qeclang.analysis.low_weight import check_low_weight
    return check_low_weight(code, record, **limits)


def _check_request(op, params, code, record, allowance):
    if (type(record) is not dict or record.get('through') != params['through']
            or record.get('sector') != params['sector'] or record.get('source') != presentation_fingerprint(code)
            or type(record.get('steps')) is not int or not 0 <= record['steps'] <= allowance):
        raise RelationError('low-weight report differs from its request or source')
    if (op == 'css.exclude_sparse') != (record.get('schema') == BRANCH_SCHEMA):
        raise RelationError('exclusion proof method differs from its request')
    if (op == 'css.exclude_sparse' and record.get('status') != 'budget_exhausted'
            and record.get('permutations') != params.get('permutations', [])):
        raise RelationError('branch proof site permutations differ from its request')


def execute_exclusion(op, args, params, ledger):
    from .operations import UnavailableEvidence
    code = args[0]
    if op == 'css.witness_distance':
        return witness_interval(*args)
    if op == 'css.full_distance':
        return combine_sectors(*args)
    if op == 'css.transport_distance':
        from .distance_transport import transport_interval_conclusion, transport_interval_work
        ledger.charge('transports', 1)
        work = transport_interval_work(args[0], args[1], params, max_axis=ledger.limits.max_axis)
        ledger.charge('interval_transport_work', work)
        return transport_interval_conclusion(*args, params, max_axis=ledger.limits.max_axis, max_work=work)
    options = dict(max_axis=ledger.limits.max_axis, max_bits=ledger.limits.max_exclusion_bits,
                   max_indices=ledger.limits.max_exclusion_indices)
    if op in ('css.exclude', 'css.exclude_sparse'):
        options['max_bits'] = min(options['max_bits'], ledger.limits.max_basis_bits)
        options['max_steps'] = min(params['max_steps'], ledger.remaining('exclusion_steps'))
        if op == 'css.exclude_sparse':
            from qeclang.analysis.syndrome_branch import certify_syndrome_branch
            result = certify_syndrome_branch(code, params['sector'], params['through'],
                                             permutations=params.get('permutations', []), **options)
        else:
            from qeclang.analysis.low_weight import certify_low_weight
            result = certify_low_weight(code, params['sector'], through=params['through'], **options)
        _check_request(op, params, code, result, options['max_steps'])
        ledger.charge('exclusion_steps', result['steps'])
        return result
    exclusion = params['record'] if op == 'css.import_exclusion' else args[1]
    if exclusion['status'] != 'excluded':
        raise UnavailableEvidence('combining distance bounds requires a completed exclusion proof')
    remaining = ledger.remaining('exclusion_verify_steps')
    review = _check_exclusion(code, exclusion, max_steps=remaining, **options)
    ledger.charge('exclusion_verify_steps', review.steps)
    if review.status == 'budget_exhausted':
        raise _VerificationLimit(review.reason or 'low-weight verification limit exceeded')
    if review.status != 'checked_exclusion':
        raise RelationError('low-weight exclusion failed independent verification')
    if op == 'css.import_exclusion':
        return exclusion
    upper = args[2]
    if (upper['kind'] != 'css_logical'
            or not verify_certificate_record(code, upper, max_axis=code.n, max_bits=2*code.n)):
        raise RelationError('distance premises failed independent verification')
    return _payload(code, exclusion, upper)


class _VerificationLimit(BudgetExceeded):
    def __init__(self, message):
        self.detail = {'resource': 'exclusion_verification'}
        Exception.__init__(self, message)


def inspect_exclusion(node, code, record, key, reader):
    params = node.params
    if node.op == 'css.import_exclusion':
        if record != params['record'] or record['status'] != 'excluded':
            raise RelationError('saved exclusion differs from the supplied input')
        if record['sector'] != node.sector or record['source'] != presentation_fingerprint(code):
            raise RelationError('low-weight report differs from its request or source')
    else:
        _check_request(node.op, params, code, record, params['max_steps'])
    review = _check_exclusion(code, record, max_steps=reader.limits.max_exclusion_verify_steps
                              - reader.counts['exclusion_verify_steps'],
                              max_axis=reader.limits.artifacts.max_axis, max_bits=reader.limits.artifacts.max_matrix_bits,
                              max_indices=reader.limits.max_exclusion_indices)
    reader.charge('exclusion_verify_steps', review.steps)
    if review.status == 'budget_exhausted':
        raise InspectionQuota(review.reason or 'low-weight verification exceeded reader limits')
    if review.status == 'no_evidence' and record['status'] == 'budget_exhausted':
        return None
    fact = {'node': node.id, 'scope': 'instance', 'source': record['source'], 'sector': node.sector,
            'evidence': key}
    if review.status == 'checked_exclusion':
        return {**fact, 'predicate': 'nontrivial_weight_exclusion', 'through': record['through']}
    if review.status == 'checked_witness':
        return {**fact, 'predicate': 'distance_upper_bound', 'bound': record['claim']['upper_bound']}
    raise RelationError(review.reason or 'invalid low-weight evidence')


def inspect_combination(node, args, value, key, checked_exclusions, input_keys):
    # The earlier nodes' checks refer to the exact digests named by this edge.
    if input_keys[1] not in checked_exclusions:
        raise RelationError('combine_distance requires an independently checked exclusion')
    expected = _payload(*args)
    if expected != value:
        raise RelationError('stored distance claim differs from its verified premises')
    claim = {k: v for k, v in expected.items() if k != 'schema'}
    return {**claim, 'node': node.id, 'scope': 'instance', 'predicate': 'sector_distance',
            'value': claim['upper_bound'] if claim['status'] == 'exact' else None,
            'evidence': key, 'premises': input_keys[1:]}


def inspect_witness_distance(node, args, value, key, input_keys):
    expected = witness_interval(*args)
    if expected['sector'] != node.sector or expected != value:
        raise RelationError('stored witness interval differs from its checked logical premise')
    return {**{k: v for k, v in expected.items() if k != 'schema'}, 'node': node.id,
            'scope': 'instance', 'predicate': 'sector_distance', 'evidence': key,
            'value': expected['upper_bound'] if expected['status'] == 'exact' else None,
            'premises': input_keys[1:]}


def inspect_full(node, args, value, key, checked_intervals, input_keys):
    if not all(ref in checked_intervals for ref in input_keys[1:]):
        raise RelationError('full CSS distance requires two independently established interval premises')
    expected = combine_sectors(*args)
    if expected != value:
        raise RelationError('stored full CSS distance differs from its checked sector intervals')
    return {**{k: v for k, v in expected.items() if k != 'schema'}, 'node': node.id,
            'scope': 'instance', 'predicate': 'logical_distance', 'evidence': key,
            'value': value['upper_bound'] if value['status'] == 'exact' else None,
            'premises': input_keys[1:]}
