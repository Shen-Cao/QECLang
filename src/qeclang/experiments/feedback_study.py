"""Resumable mutation studies with evidence-based selection between tied parents."""
from contextlib import closing
from dataclasses import asdict, dataclass, field, replace
import json

from qeclang.constructions.cyclic_affine import AffineLimits
from qeclang.constructions.records import canonical_json, digest
from qeclang.provenance import runtime_provenance
from . import checked_study_storage as base
from . import feedback_storage as storage
from .checked_study import CheckedStudyConfig, _bounded_text, _take_trial, assessment_from_dict, study_metadata
from .refinement_decision import ContenderLimits, compare_snapshot


@dataclass(frozen=True)
class FeedbackPolicy:
    """Comparison and proof retention limits for strict parent-distance ties."""
    mode: str = "refine_ties"
    contender: ContenderLimits = field(default_factory=ContenderLimits)
    max_comparisons: int = 100
    max_receipt_bytes: int = 8_000_000
    max_total_receipt_bytes: int = 64_000_000

    def __post_init__(self):
        if self.mode not in ("earliest", "refine_ties"):
            raise ValueError("feedback mode must be earliest or refine_ties")
        if not isinstance(self.contender, ContenderLimits):
            raise TypeError("contender must be ContenderLimits")
        for name in ("max_comparisons", "max_receipt_bytes", "max_total_receipt_bytes"):
            if type(getattr(self, name)) is not int or not 0 <= getattr(self, name) < 2**63:
                raise ValueError(f"{name} must be a nonnegative SQLite integer")


def policy_from_dict(data):
    values = dict(data["contender"])
    values["assessment"] = assessment_from_dict(values["assessment"])
    values["affine"] = AffineLimits(**values["affine"])
    policy = FeedbackPolicy(**{**data, "contender": ContenderLimits(**values)})
    if canonical_json(asdict(policy)) != canonical_json(data):
        raise ValueError("feedback policy is incomplete or noncanonical")
    return policy


def _parent(db, trial):
    if trial is None:
        return ()
    row = db.execute("""SELECT manifest,k,lower_bound,neg_weight,neg_degree FROM checked_evaluations
        WHERE first_trial=? AND k IS NOT NULL""", (trial,)).fetchone()
    if row is None:
        raise ValueError("winner must reference a scored representative")
    return ({"trial": trial, "construction": json.loads(row[0]), "evaluation": {"objective": list(row[1:])}},)


def _priority(objective):
    k, lower, weight, degree = objective
    return lower, k, weight, degree


def _event(db, trial, parent, config, policy, prior, current, runtime):
    incumbent, comparisons, spent, retained = prior
    status, first, k, lower, weight, degree = db.execute("""SELECT t.status,t.first_trial,e.k,
        e.lower_bound,e.neg_weight,e.neg_degree FROM checked_trials t LEFT JOIN checked_evaluations e
        ON t.first_trial=e.first_trial WHERE t.trial=?""", (trial,)).fetchone()
    event = dict(trial=trial, incumbent_before=incumbent, winner_after=incumbent, reason="unscored",
                 comparison_status=None, decision=None, allowance=None, steps=0)
    if status == "cached":
        return {**event, "reason": "cached"}, None
    if status != "evaluated" or k is None:
        return event, None
    if first != trial:
        raise ValueError("a fresh evaluation must belong to the current trial")
    if not parent:
        return {**event, "reason": "first_eligible", "winner_after": trial}, None
    old = _priority(parent[0]["evaluation"]["objective"])
    new = _priority((k, lower, weight, degree))
    if new > old:
        return {**event, "reason": "higher_priority", "winner_after": trial}, None
    if new < old:
        return {**event, "reason": "lower_priority"}, None
    if policy.mode == "earliest":
        return {**event, "reason": "earliest_tie"}, None
    if comparisons >= policy.max_comparisons:
        return {**event, "reason": "comparison_limit"}, None
    _, _, base_steps, base_bytes = current
    room = min(policy.max_receipt_bytes, policy.max_total_receipt_bytes-retained,
               config.max_storage_bytes-base_bytes-retained)
    if room <= 0:
        return {**event, "reason": "receipt_limit"}, None
    remaining = config.max_total_exclusion_steps - base_steps - spent
    limits = replace(policy.contender, max_exclusion_steps=min(remaining, policy.contender.max_exclusion_steps))
    receipt = compare_snapshot(None, incumbent, trial, limits=limits, reader=runtime, connection=db)
    if receipt["status"] not in ("checked", "budget_exhausted"):
        raise ArithmeticError("comparison rejected the study's eligible representatives: " + str(receipt["reason"]))
    steps = receipt["usage"]["exclusion_steps"]
    if type(steps) is not int or not 0 <= steps <= limits.max_exclusion_steps:
        raise ArithmeticError("feedback comparison exceeded its additional exclusion allowance")
    event.update(allowance=limits.max_exclusion_steps, steps=steps)
    text = _bounded_text(receipt, room)
    if text is None:
        return {**event, "reason": "receipt_discarded", "comparison_status": "storage_limit",
                "decision": "unresolved"}, None
    event.update(comparison_status=receipt["status"], decision=receipt["decision"], reason="comparison_retained")
    if receipt["status"] == "checked" and receipt["decision"] == "challenger_better":
        event.update(winner_after=trial, reason="comparison_promoted")
    return event, text


def _summary(db, study, meta, max_frontier, reason):
    result = base.summary(db, study, stop_reason=reason, max_frontier=max_frontier)
    winner, comparisons, steps, size = storage.totals(db)
    return {**result, "schema": storage.SCHEMA, "mode": meta["policy"]["mode"],
            "policy_fingerprint": meta["policy_fingerprint"], "winner_trial": winner,
            "comparisons": comparisons, "comparison_steps": steps, "assessment_steps": result["exclusion_steps"],
            "total_exclusion_steps": steps+result["exclusion_steps"], "receipt_bytes": size,
            "total_stored_bytes": size+result["stored_bytes"],
            "event_reasons": dict(db.execute("SELECT reason,COUNT(*) FROM feedback_events GROUP BY reason"))}


def run_feedback_study(path, config: CheckedStudyConfig, *, policy=FeedbackPolicy(), target_trials):
    """Reach a total trial count, retaining the winner selected after every proposal.

    Baseline assessments and tie comparisons share the configured cumulative
    exclusion work and retained JSON ceilings. SQLite metadata, pages and
    bounded scalar columns are outside the JSON byte count. A comparison whose
    receipt does not fit consumes its performed work and keeps the incumbent.
    """
    if not isinstance(config, CheckedStudyConfig) or not isinstance(policy, FeedbackPolicy):
        raise TypeError("expected CheckedStudyConfig and FeedbackPolicy")
    if config.strategy != "mutate":
        raise ValueError("feedback selection requires the mutate proposal strategy")
    if type(target_trials) is not int or not 0 <= target_trials <= config.max_trials:
        raise ValueError("target_trials must lie within max_trials")
    runtime = runtime_provenance()
    study = study_metadata(config, runtime)
    settings = asdict(policy)
    meta = {"schema": storage.SCHEMA, "policy": settings, "policy_fingerprint": digest(settings)}
    with closing(base.connect(path)) as db:
        storage.initialize(db, study, meta)
        while True:
            db.execute("BEGIN IMMEDIATE")
            try:
                trial, evaluations, spent, size = base.totals(db)
                if trial >= target_trials:
                    return _summary(db, study, meta, config.max_frontier, "target_reached")
                prior = storage.totals(db)
                parent = _parent(db, prior[0])
                combined = trial, evaluations, spent+prior[2], size+prior[3]
                if not _take_trial(db, config, combined, history=parent):
                    return _summary(db, study, meta, config.max_frontier, "storage_limit")
                event, text = _event(db, trial, parent, config, policy, prior, base.totals(db), runtime)
                storage.insert_event(db, event, text)
                db.commit()
            except BaseException:
                db.rollback()
                raise


def read_feedback_study(path, *, max_frontier=100):
    """Read historical work, parent and Pareto summaries in one snapshot."""
    if type(max_frontier) is not int or not 0 <= max_frontier < 2**63:
        raise ValueError("max_frontier must be a nonnegative SQLite integer")
    with storage.snapshot(path) as db:
        study, meta = base.metadata(db), storage.metadata(db)
        return _summary(db, study, meta, min(max_frontier, study["config"]["max_frontier"]), "snapshot")


def read_feedback_event(path, trial, *, max_bytes=32_000_000):
    """Read the selected proposal, native score and parent event under a joint byte budget."""
    if type(max_bytes) is not int or max_bytes < 0:
        raise ValueError("max_bytes must be a nonnegative integer")
    with storage.snapshot(path) as db:
        study = base.metadata(db, max_bytes=max_bytes)
        size = len(canonical_json(study))
        meta = storage.metadata(db, max_bytes=max_bytes-size)
        size += len(canonical_json(meta))
        row = base.stored_trial(db, trial, max_bytes=max_bytes-size)
        size += row["selected_bytes"]
        event = storage.stored_event(db, trial, max_bytes=max_bytes-size)
        return {**meta, "study": study, "trial": row, "event": event, "selected_bytes": size+event["selected_bytes"]}


__all__ = ["FeedbackPolicy", "run_feedback_study", "read_feedback_study", "read_feedback_event"]
