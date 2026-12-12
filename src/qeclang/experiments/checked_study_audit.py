"""Read-only replay of representative selection, proof scores, and trial lineage."""
from dataclasses import dataclass, field, replace
import sqlite3

from qeclang.constructions.cyclic_affine import AffineLimits
from qeclang.constructions.records import canonical_json, to_dict
from qeclang.provenance import runtime_provenance
from qeclang.workflow.json_input import JSONLimitExceeded
from . import checked_study_storage as storage
from .assessment import AssessmentLimits
from .checked_score import check_historical_policy, inspect_representative
from .checked_study import config_from_dict, recognize_candidate
from .refinement_evidence import remaining_inspection
from .study import _proposal


@dataclass(frozen=True)
class StudyReplayLimits:
    """Cumulative reader caps, with assessment shape and payload caps per score."""
    max_trials: int = 1000
    max_evaluations: int = 256
    max_input_bytes: int = 128_000_000
    max_proposal_sites: int = 1_000_000
    max_lift_comparison_units: int = 2_000_000
    affine: AffineLimits = field(default_factory=AffineLimits)
    assessment: AssessmentLimits = field(default_factory=AssessmentLimits)

    def __post_init__(self):
        for name in ('max_trials', 'max_evaluations', 'max_input_bytes', 'max_proposal_sites',
                     'max_lift_comparison_units'):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value < 2**63-1:
                raise ValueError(f'{name} must be a nonnegative bounded integer')
        if not isinstance(self.affine, AffineLimits) or not isinstance(self.assessment, AssessmentLimits):
            raise TypeError('expected AffineLimits and AssessmentLimits')


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _count(db, table, maximum):
    n, = db.execute(f'SELECT COUNT(*) FROM (SELECT 1 FROM {table} LIMIT ?)', (maximum+1,)).fetchone()
    if n > maximum:
        raise JSONLimitExceeded(f'{table} exceeds the reader row budget')
    return n


def _read_row(db, index, usage, byte_limit, *, include_score, schema):
    row = storage.stored_trial(db, index, max_bytes=byte_limit-usage['selected_bytes'],
                               include_score=include_score, schema=schema)
    usage['selected_bytes'] += row['selected_bytes']
    return row


def _identify(lift, config, stored, limits, usage):
    declared = config.affine
    policy = AffineLimits(max_order=min(declared.max_order, limits.affine.max_order),
                          max_terms=min(declared.max_terms, limits.affine.max_terms),
                          max_bits=min(declared.max_bits, limits.affine.max_bits),
                          max_steps=min(declared.max_steps, limits.affine.max_steps-usage['affine_steps']))
    rep, identity = recognize_candidate(lift, replace(config, affine=policy))
    usage['affine_steps'] += identity['canonical_steps'] + identity['verification_steps']
    if identity['status'] == 'unresolved' and policy != declared:
        raise JSONLimitExceeded('reader could not resolve the historical affine decision under its limits')
    _require(canonical_json(identity) == canonical_json(stored), 'affine action or identity differs')
    return rep, identity


def _score(rep, row, state, limits, config):
    key = row['representative_fingerprint']
    available = min(config.assessment.max_exclusion_steps,
                    config.max_total_exclusion_steps - state['historical_exclusion_steps'])
    score, spent = row['score'], row['evaluation_steps']
    _require(row['effective_exclusion_steps'] == available and type(spent) is int and 0 <= spent <= available,
             'saved evaluation exceeds its historical step allowance')
    if score['status'] == 'storage_limit':
        _require(score == {'status': 'storage_limit', 'stage': 'storage', 'k': None, 'pauli': None,
                           'reason': 'retained proof exceeds storage allowance', 'objective': None,
                           'representative': key, 'exclusion_steps': spent}, 'invalid unscored storage refusal')
        objective = None
    else:
        if 'workflow' in state:
            policy = remaining_inspection(limits.assessment.inspection, state)
        else:
            remaining = limits.assessment.inspection.max_exclusion_verify_steps - state['exclusion_verify_steps']
            policy = replace(limits.assessment.inspection, max_exclusion_verify_steps=remaining)
        reader = replace(limits.assessment, inspection=policy)
        review = inspect_representative(rep, score, limits=reader, max_lift_comparison_units=
                                        limits.max_lift_comparison_units - state['lift_comparison_units'])
        usage = review['reader_usage']
        for name in ('exclusion_verify_steps', 'lift_comparison_units', 'rank_records_verified'):
            state[name] += usage[name]
        if 'workflow' in state:
            for name, amount in usage.get('workflow', {}).items():
                state['workflow'][name] = state['workflow'].get(name, 0) + amount
        if review['reader_status'] == 'budget_exhausted':
            raise JSONLimitExceeded(review['reason'])
        _require(review['reader_status'] == 'checked', review['reason'] or 'invalid scientific evidence')
        _require(review['status'] == row['evaluation_status'], 'indexed eligibility differs from the checked evidence')
        check_historical_policy(rep, score, limits=replace(config.assessment, max_exclusion_steps=available),
                                max_lift_comparison_units=config.max_lift_comparison_units, reader_usage=usage)
        objective = review['objective']
    _require(canonical_json(objective) == canonical_json(row['objective']),
             'indexed objective differs from the checked score')
    state['historical_exclusion_steps'] += spent
    return objective


def _study_header(db, limits, result, *, schema=storage.SCHEMA):
    used = result['reader_usage']
    meta = storage.metadata(db, max_bytes=limits.max_input_bytes, schema=schema)
    used['selected_bytes'], = db.execute('SELECT length(CAST(payload AS BLOB)) FROM checked_metadata WHERE id=1').fetchone()
    if schema == storage.PORTFOLIO_SCHEMA:
        from .portfolio_study.model import EVALUATOR, config_from_dict as portfolio_config
        config, evaluator = portfolio_config(meta['config']), EVALUATOR
    else:
        config, evaluator = config_from_dict(meta['config']), 'checked-representative.v1'
    result.update(config_fingerprint=meta['config_fingerprint'], producer=meta['provenance'])
    _require(type(meta['provenance']) is dict
             and meta['provenance'].get('proposal_algorithm') == 'cyclic-scalar-fixed-support.v1'
             and meta['provenance'].get('evaluation_algorithm') == evaluator,
             'unsupported checked study algorithm identity')
    result['same_runtime'] = all(meta['provenance'].get(k) == v for k, v in result['reader'].items())
    n = _count(db, 'checked_trials', limits.max_trials)
    e = _count(db, 'checked_evaluations', limits.max_evaluations)
    _require(n <= config.max_trials and e <= config.max_evaluations, 'stored rows exceed the study policy')
    if n * config.lift > limits.max_proposal_sites:
        raise JSONLimitExceeded('trial proposal domains exceed the cumulative reader site allowance')
    return config, meta, n, e


def _replay_trial(db, i, parent, raw_seen, evaluated, config, limits, used, *, schema=storage.SCHEMA):
    row = _read_row(db, i, used, limits.max_input_bytes, include_score=False, schema=schema)
    lift, proposal = _proposal(config, i, () if parent is None else (parent,))
    used['proposal_sites'] += config.lift
    _require(canonical_json(proposal) == canonical_json(row['proposal']), 'proposal or selected parent differs')
    rep, identity = _identify(lift, config, row['identity'], limits, used)
    raw, fp = identity['source'], identity['representative']
    _require(row['raw_fingerprint'] == raw and row['representative_fingerprint'] == fp and
             row['exact_repeat'] == (raw in raw_seen), 'incorrect proposal identity or repeat marker')
    raw_seen.add(raw)
    manifest = to_dict(rep) if rep is not None else None
    _require(canonical_json(manifest) == canonical_json(row['representative']),
             'assessed presentation differs from the replayed representative')
    size = len(canonical_json({'identity': identity, 'proposal': proposal, 'representative': manifest}))
    if rep is None:
        status, first = 'identity_refused', None
    elif fp in evaluated:
        first, first_manifest = evaluated[fp]
        _require(canonical_json(manifest) == first_manifest, 'cache hit differs from its original manifest')
        status = 'cached'
    elif len(evaluated) == config.max_evaluations:
        status, first = 'evaluation_limit', None
    else:
        status, first = 'evaluated', i
    _require((row['trial_status'], row['first_trial']) == (status, first), 'incorrect representative cache transition')
    if status != 'evaluated':
        return row, None, size
    row = _read_row(db, i, used, limits.max_input_bytes, include_score=True, schema=schema)
    if schema == storage.PORTFOLIO_SCHEMA:
        from .portfolio_study.audit import check_score
        objective = check_score(rep, row, used, limits, config)
    else:
        before_workflow = used.get('workflow', {}).copy()
        before_lift = used['lift_comparison_units']
        objective = _score(rep, row, used, limits, config)
        if 'workflow' in used:
            row['_baseline_units'] = {'lift': used['lift_comparison_units']-before_lift,
                                      'workflow': {k: v-before_workflow.get(k, 0)
                                                   for k, v in used['workflow'].items()}}
    evaluated[fp] = i, canonical_json(manifest)
    score_size = len(canonical_json(row['score']))
    if row['evaluation_status'] != 'storage_limit':
        _require(score_size <= config.max_score_bytes, 'individual saved score exceeds the study limit')
    return row, objective, size + len(canonical_json(manifest)) + score_size


def _audit(db, limits, result, *, schema=storage.SCHEMA):
    used = result['reader_usage']
    config, _, n, e = _study_header(db, limits, result, schema=schema)
    raw_seen, evaluated, best, priority = set(), {}, None, None
    retained = 0
    for i in range(n):
        result['at_trial'] = i
        row, objective, size = _replay_trial(db, i, best, raw_seen, evaluated, config, limits, used, schema=schema)
        retained += size
        if row['trial_status'] == 'evaluated':
            if objective is not None:
                k, lower, weight, degree = objective
                order = (lower, k, weight, degree, -i)
                if priority is None or order > priority:
                    best = {'construction': row['representative'], 'trial': i, 'evaluation': {'objective': objective}}
                    priority = order
            result['verified_evaluations'] += 1
        result['verified_trials'] += 1
    _require(len(evaluated) == e, 'orphaned representative evaluation')
    _require(retained <= config.max_storage_bytes and
             storage.totals(db) == (n, e, used['historical_' + storage.work_field(schema)], retained),
             'stored aggregate counts differ from the admitted trial records')
    result.update(status='checked', at_trial=None, best_parent=None if best is None else best['trial'])


def audit_checked_study(path, *, limits=StudyReplayLimits()):
    """Replay the proposal decisions and inspect distinct proofs in a single snapshot.

    Spending is reconciled against historical counters. The audit checks evidence
    and deterministic parent selection without running rank or distance producers.
    """
    if not isinstance(limits, StudyReplayLimits):
        raise TypeError('limits must be StudyReplayLimits')
    result = dict(schema='qeclang.checked_study_audit.v1', status='invalid_record', reason=None,
                  at_trial=None, verified_trials=0, verified_evaluations=0, best_parent=None,
                  reader=runtime_provenance(), reader_usage=dict(selected_bytes=0, proposal_sites=0, affine_steps=0,
                  exclusion_verify_steps=0, lift_comparison_units=0, rank_records_verified=0,
                  historical_exclusion_steps=0))
    try:
        with storage.snapshot(path) as db:
            _audit(db, limits, result)
    except JSONLimitExceeded as error:
        result.update(status='budget_exhausted', reason=str(error))
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error) as error:
        result.update(status='invalid_record', reason=str(error))
    return result
