"""Replay proof-guided parent choices against a single feedback-study snapshot."""
from dataclasses import dataclass, replace
import sqlite3

from qeclang.constructions.records import canonical_json
from qeclang.provenance import runtime_provenance
from qeclang.workflow.json_input import JSONLimitExceeded
from . import checked_study_storage as base
from . import feedback_storage as storage
from .checked_study_audit import StudyReplayLimits, _count, _replay_trial, _require, _study_header
from .feedback_audit_receipt import audit_receipt
from .feedback_study import policy_from_dict


@dataclass(frozen=True)
class FeedbackReplayLimits(StudyReplayLimits):
    """Cumulative limits for trajectory replay, including all retained pair inspections."""
    max_comparisons: int = 256
    max_refinement_calls: int = 512

    def __post_init__(self):
        super().__post_init__()
        for key in ("max_comparisons", "max_refinement_calls"):
            value = getattr(self, key)
            if type(value) is not int or not 0 <= value < 2**63-1:
                raise ValueError(f"{key} must be a nonnegative bounded integer")


def _scheduled(row, objective, parent, policy, count, room):
    if row["trial_status"] == "cached":
        return "cached", False
    if objective is None:
        return "unscored", False
    if parent is None:
        return "first_eligible", True
    old = parent["evaluation"]["objective"]
    new_priority = (objective[1], objective[0], *objective[2:])
    old_priority = (old[1], old[0], *old[2:])
    if new_priority != old_priority:
        better = new_priority > old_priority
        return ("higher_priority" if better else "lower_priority"), better
    if policy.mode == "earliest":
        return "earliest_tie", False
    if count >= policy.max_comparisons:
        return "comparison_limit", False
    if room <= 0:
        return "receipt_limit", False
    return None, False


def _base_reservation(row, remaining_before, added):
    if row["trial_status"] == "evaluated":
        refusal = dict(status="storage_limit", objective=None, k=None, pauli=None,
                       representative=row["representative_fingerprint"], stage="storage",
                       reason="retained proof exceeds storage allowance",
                       exclusion_steps=row["effective_exclusion_steps"])
        needed = added - len(canonical_json(row["score"])) + len(canonical_json(refusal))
        _require(needed <= remaining_before, "historical base trial lacked room for its required refusal slot")
    _require(added <= remaining_before, "base assessment exceeds the shared storage limit")


def _event(db, row, objective, parent, policy, config, meta, res, limits):
    used = res["reader_usage"]
    event = storage.stored_event(db, row["trial"], max_bytes=limits.max_input_bytes-used["selected_bytes"])
    used["selected_bytes"] += event["selected_bytes"]
    old = None if parent is None else parent["trial"]
    _require(event["incumbent_before"] == old, "event incumbent differs from the replayed winner")
    room = min(policy.max_receipt_bytes, policy.max_total_receipt_bytes-res["receipt_bytes"],
               config.max_storage_bytes-res["base_bytes"]-res["receipt_bytes"])
    reason, promote = _scheduled(row, objective, parent, policy, res["comparisons"], room)
    if reason is not None:
        _require(event["receipt"] is None and event["steps"] == 0 and
                 all(event[k] is None for k in ("comparison_status", "decision", "allowance")),
                 "unscheduled event carries a comparison or spend")
    else:
        if res["comparisons"] >= limits.max_comparisons:
            raise JSONLimitExceeded("feedback events exceed the reader comparison count")
        allowance = min(policy.contender.max_exclusion_steps,
                        config.max_total_exclusion_steps-used["historical_exclusion_steps"])
        _require(event["allowance"] == allowance and 0 <= event["steps"] <= allowance,
                 "event differs from the shared historical exclusion allowance")
        if event["receipt"] is None:
            _require(event["comparison_status"] == "storage_limit" and event["decision"] == "unresolved",
                     "a discarded comparison cannot grant an ordering")
            reason = "receipt_discarded"
            res["discarded_comparisons"] += 1
        else:
            _require(0 < event["receipt_bytes"] <= room, "retained comparison exceeds its storage allowance")
            effective = replace(policy.contender, max_exclusion_steps=allowance)
            verdict = audit_receipt(event, parent["row"], row, meta, config, effective, limits, used)
            promote = verdict == "challenger_better"
            reason = "comparison_promoted" if promote else "comparison_retained"
            res["verified_comparisons"] += int(verdict is not None)
            res["promotions"] += int(promote)
        res["comparisons"] += 1
        used["historical_exclusion_steps"] += event["steps"]
        res["comparison_steps"] += event["steps"]
        res["receipt_bytes"] += event["receipt_bytes"]
    winner = row["trial"] if promote else old
    _require(event["reason"] == reason and event["winner_after"] == winner,
             "saved event reason or winner differs from the replayed decision")
    res["event_reasons"][reason] = res["event_reasons"].get(reason, 0) + 1
    if promote:
        return {"construction": row["representative"], "trial": row["trial"],
                "evaluation": {"objective": objective}, "row": row}
    return parent


def _audit(db, limits, res):
    used = res["reader_usage"]
    config, meta, n, e = _study_header(db, limits, res)
    _require(config.strategy == "mutate", "feedback runs require the mutation grammar")
    config_meta = storage.metadata(db, max_bytes=limits.max_input_bytes-used["selected_bytes"])
    used["selected_bytes"] += len(canonical_json(config_meta))
    policy = policy_from_dict(config_meta["policy"])
    res.update(mode=policy.mode, policy_fingerprint=config_meta["policy_fingerprint"])
    _require(_count(db, "feedback_events", limits.max_trials) == n, "expected one feedback event per trial")
    raw, evaluated, parent = set(), {}, None
    for i in range(n):
        res["at_trial"] = i
        if used["proposal_sites"] + config.lift > limits.max_proposal_sites:
            raise JSONLimitExceeded("feedback replay exceeds the cumulative proposal-site allowance")
        previous = used["historical_exclusion_steps"]
        row, objective, added = _replay_trial(db, i, parent, raw, evaluated, config, limits, used)
        _base_reservation(row, config.max_storage_bytes-res["base_bytes"]-res["receipt_bytes"], added)
        res["base_bytes"] += added
        res["assessment_steps"] += used["historical_exclusion_steps"]-previous
        parent = _event(db, row, objective, parent, policy, config, meta, res, limits)
        res["verified_trials"] += 1
        res["verified_evaluations"] += int(row["trial_status"] == "evaluated")
    winner = parent["trial"] if parent else None
    _require(e == len(evaluated) and base.totals(db) == (n, e, res["assessment_steps"], res["base_bytes"]),
             "base evaluation rows or totals are inconsistent")
    _require(storage.totals(db) == (winner, res["comparisons"], res["comparison_steps"], res["receipt_bytes"]),
             "feedback summary disagrees with the independently replayed events")
    res.update(status="checked", at_trial=None, best_parent=winner, winner_trial=winner,
               total_exclusion_steps=used["historical_exclusion_steps"],
               total_stored_bytes=res["base_bytes"]+res["receipt_bytes"])


def audit_feedback_study(path, *, limits=FeedbackReplayLimits()):
    """Verify the complete saved trajectory, subject bindings and strict promotions.

    Discarded receipts retain a historical work charge and leave the incumbent
    in place. Their unavailable search results and actual past spend cannot
    establish any mathematical comparison.
    """
    if not isinstance(limits, FeedbackReplayLimits):
        raise TypeError("limits must be FeedbackReplayLimits")
    usage = dict(selected_bytes=0, affine_steps=0, proposal_sites=0, lift_comparison_units=0,
                 rank_records_verified=0, exclusion_verify_steps=0, workflow={},
                 historical_exclusion_steps=0, refinement_calls=0)
    result = dict(schema="qeclang.feedback_study_audit.v1", status="invalid_record", reason=None,
                  at_trial=None, best_parent=None, winner_trial=None, verified_trials=0,
                  verified_evaluations=0, comparisons=0, verified_comparisons=0, discarded_comparisons=0,
                  promotions=0, assessment_steps=0, comparison_steps=0, receipt_bytes=0, base_bytes=0,
                  total_exclusion_steps=None, total_stored_bytes=None, event_reasons={},
                  reader=runtime_provenance(), reader_usage=usage)
    try:
        with storage.snapshot(path) as db:
            _audit(db, limits, result)
    except JSONLimitExceeded as error:
        result.update(status="budget_exhausted", reason=str(error))
    except (KeyError, IndexError, AttributeError, TypeError, ValueError, OSError, sqlite3.Error) as error:
        result.update(status="invalid_record", reason=str(error))
    return result


__all__ = ["FeedbackReplayLimits", "audit_feedback_study"]
