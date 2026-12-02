"""Independent inspection of a portable two-representative distance decision."""
from qeclang.constructions.records import canonical_json, digest
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, validate_json_data
from . import checked_study_storage as storage
from .checked_study import config_from_dict
from .refinement_decision import ContenderLimits, SCHEMA, interval_decision
from .refinement_subjects import bind_subject, charge_reader, checked_baseline, reader_policy
from .score_refinement import inspect_refinement

_ARMS = ('incumbent', 'challenger')


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _interval(endpoints):
    low, high = endpoints['lower_bound'], endpoints['upper_bound']
    return {'lower_bound': low, 'upper_bound': high, 'status': 'exact' if low == high else 'bounded'}


def _baselines(receipt, config, limits, usage):
    subjects = receipt['subjects']
    _require(type(subjects) is dict and set(subjects) == set(_ARMS), 'expected both comparison subjects')
    reps, intervals = {}, {}
    for arm in _ARMS:
        subject = subjects[arm]
        if type(subject) is not dict or type(subject.get('trial')) is not int:
            raise ValueError('invalid selected subject')
        first = subject['first_trial']
        _require((first is None) == (subject['score'] is None) and (first is None or type(first) is int),
                 'subject score and evaluation linkage disagree')
        rep, _ = bind_subject(config, subject, limits, usage)
        status, interval = checked_baseline(rep, subject, config, limits, usage)
        _require(subject['baseline_status'] == status and canonical_json(subject['baseline']) == canonical_json(interval),
                 'baseline interval or eligibility differs from its checked premises')
        reps[arm], intervals[arm] = rep, interval
    left, right = (subjects[a] for a in _ARMS)
    if left['trial'] == right['trial']:
        for key in ('proposal', 'identity', 'first_trial', 'representative', 'score'):
            _require(canonical_json(left[key]) == canonical_json(right[key]), 'same trial has conflicting input data')
    if left['first_trial'] is not None and left['first_trial'] == right['first_trial']:
        _require(canonical_json(left['score']) == canonical_json(right['score']) and
                 canonical_json(left['representative']) == canonical_json(right['representative']),
                 'shared original evaluation has conflicting evidence')
    return reps, intervals


def _finish(receipt, reps, intervals, limits, usage):
    attempts, subjects = receipt['attempts'], receipt['subjects']
    _require(type(attempts) is list and len(attempts) <= 2, 'invalid contender attempt count')
    if len(attempts) > limits.max_calls:
        raise JSONLimitExceeded('receipt exceeds the independent call count limit')
    finite = all(interval is not None for interval in intervals.values())
    same = finite and canonical_json(subjects['incumbent']['representative']) == canonical_json(
        subjects['challenger']['representative'])
    _require((finite and receipt['status'] == 'checked') or (not finite and receipt['status'] == 'ineligible'),
             'comparison eligibility differs from the admitted scores')
    _require(not attempts or (finite and not same), 'attempts require two distinct scored representatives')
    seen = set()
    origins = {arm: 'baseline' if intervals[arm] else None for arm in _ARMS}
    for request in attempts:
        arm = request['arm']
        _require(arm in _ARMS and arm not in seen, 'duplicate or unknown refined subject')
        seen.add(arm)
        refinement = request['refinement']
        _require(type(request['threshold']) is int and request['threshold'] == refinement['threshold'],
                 'threshold differs from the refinement')
        if refinement['status'] == 'budget_exhausted':
            _require(refinement.get('result') is None, 'reader refusal contains an unverified interval')
            continue
        review = inspect_refinement(reps[arm], subjects[arm]['score'], refinement,
                                    limits=reader_policy(limits, usage),
                                    max_lift_comparison_units=limits.max_lift_comparison_units-usage['lift_comparison_units'])
        charge_reader(usage, review['reader_usage'])
        if review['reader_status'] == 'budget_exhausted':
            raise JSONLimitExceeded(review['reason'])
        _require(review['reader_status'] == 'checked', review['reason'] or 'invalid refinement')
        _require(canonical_json(_interval(review['baseline']['pauli'])) == canonical_json(intervals[arm]),
                 'refinement has a different baseline')
        intervals[arm] = _interval(review['result']['pauli'])
        origins[arm] = refinement['evidence_origin']
    for arm in _ARMS:
        _require(canonical_json(subjects[arm]['final']) == canonical_json(intervals[arm])
                 and subjects[arm]['evidence_origin'] == origins[arm], 'final endpoint or evidence origin mismatch')
    if not finite:
        return 'unresolved'
    return 'same_representative' if same else interval_decision(intervals['incumbent'], intervals['challenger'])


def inspect_contender_decision(receipt, *, limits=ContenderLimits()):
    """Verify physical subjects, finite endpoints and their ordering without SQLite or new search.

    Study identity and trial indices are historical labels. This reader does
    not establish database authorship, the original scheduling decision, or
    actual expenditure. Its own input and proof-check allowances govern admission.
    """
    if not isinstance(limits, ContenderLimits):
        raise TypeError('limits must be ContenderLimits')
    usage = dict(proposal_sites=0, affine_steps=0, lift_comparison_units=0, rank_records_verified=0,
                 exclusion_verify_steps=0, workflow={})
    out = dict(schema='qeclang.contender_inspection.v1', scope='declared_representatives_and_distance_order',
               reader_status='invalid_record', decision=None, intervals=None, reason=None, reader_usage=usage)
    try:
        validate_json_data(receipt, limits=JSONLimits(max_bytes=limits.max_input_bytes, max_payload_items=8_000_000,
                                                     max_integer_bits=4096))
        _require(type(receipt) is dict and receipt.get('schema') == SCHEMA
                 and receipt.get('scope') == 'two_checked_representative_full_pauli_distances',
                 'unsupported contender comparison')
        if receipt['status'] in ('invalid_record', 'budget_exhausted'):
            _require(receipt['decision'] == 'unresolved', 'a refused comparison claimed an ordering')
            return {**out, 'reader_status': 'no_finite_comparison', 'reason': 'producer reports no decision'}
        meta = receipt['study']
        _require(type(meta) is dict and meta.get('schema') == storage.SCHEMA
                 and digest(meta['config']) == meta['config_fingerprint'], 'invalid study config binding')
        config = config_from_dict(meta['config'])
        reps, intervals = _baselines(receipt, config, limits, usage)
        decision = _finish(receipt, reps, intervals, limits, usage)
        _require(decision == receipt['decision'], 'claimed comparison differs from the verified intervals')
        return {**out, 'reader_status': 'checked' if receipt['status'] == 'checked' else 'no_finite_comparison',
                'decision': decision, 'intervals': intervals}
    except JSONLimitExceeded as error:
        out.update(reader_status='budget_exhausted', reason=str(error))
    except (KeyError, TypeError, ValueError) as error:
        out['reason'] = str(error)
    return out
