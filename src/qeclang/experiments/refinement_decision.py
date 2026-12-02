"""Targeted comparison of two checked scalar cyclic representative distances."""
from dataclasses import asdict, dataclass, field, replace
import sqlite3

from qeclang.constructions.cyclic_affine import AffineLimits
from qeclang.provenance import runtime_provenance
from qeclang.workflow.json_input import JSONLimitExceeded
from .assessment import AssessmentLimits
from .refinement_subjects import bind_subject, charge_reader, checked_baseline, read_pair, reader_policy
from .score_refinement import refine_representative

SCHEMA = "qeclang.contender_comparison.v1"


@dataclass(frozen=True)
class ContenderLimits:
    """Joint input, recognition, producer and exclusion-verification allowances for a pair.

    Assessment shape/workspace and execution limits apply per refinement.
    Reader work counters are shared across both baselines and all refinements.
    """
    max_input_bytes: int = 32_000_000
    max_proposal_sites: int = 100_000
    max_calls: int = 2
    max_exclusion_steps: int = 200_000
    max_lift_comparison_units: int = 8_000_000
    affine: AffineLimits = field(default_factory=AffineLimits)
    assessment: AssessmentLimits = field(default_factory=lambda: AssessmentLimits(
        exclusion_method="syndrome_branch", exclusion_through=5))

    def __post_init__(self):
        for key in ("max_input_bytes", "max_proposal_sites", "max_calls", "max_exclusion_steps",
                    "max_lift_comparison_units"):
            if type(getattr(self, key)) is not int or not 0 <= getattr(self, key) < 2**63:
                raise ValueError(f"{key} must be a nonnegative bounded integer")
        if not isinstance(self.affine, AffineLimits) or not isinstance(self.assessment, AssessmentLimits):
            raise TypeError("expected AffineLimits and AssessmentLimits")


def interval_decision(incumbent, challenger):
    """Order distance intervals only when all allowed distances imply the conclusion."""
    if challenger["lower_bound"] > incumbent["upper_bound"]:
        return "challenger_better"
    if incumbent["lower_bound"] > challenger["upper_bound"]:
        return "incumbent_better"
    if incumbent["lower_bound"] == incumbent["upper_bound"] == challenger["lower_bound"] == challenger["upper_bound"]:
        return "equal"
    return "unresolved"


def contender_threshold(arm, incumbent, challenger):
    """Select a strict distance predicate that can tighten the overlap."""
    li, ui = incumbent["lower_bound"], incumbent["upper_bound"]
    lc, uc = challenger["lower_bound"], challenger["upper_bound"]
    if arm == "challenger":
        if lc <= li < uc:
            return li
        # Touching intervals admit either a smaller challenger or equality
        # at the incumbent's lower endpoint.
        return li - 1 if lc < li == uc else None
    if arm != "incumbent":
        raise ValueError("unknown contender role")
    if lc > li:
        threshold = lc - 1
    elif uc < ui:
        threshold = uc
    else:
        threshold = li
    return threshold if li <= threshold < ui else None


def _compare(reps, result, limits):
    subjects, usage = result["subjects"], result["usage"]
    incumbent, challenger = subjects["incumbent"], subjects["challenger"]
    if any(subject["baseline"] is None for subject in subjects.values()):
        result.update(status="ineligible", reason="both representatives require checked finite distances")
        return
    if incumbent["representative_fingerprint"] == challenger["representative_fingerprint"]:
        result.update(status="checked", decision="same_representative", reason="identical assessed construction")
        return
    result["status"] = "checked"
    reason = "checked intervals overlap"
    for arm in ("challenger", "incumbent"):
        decision = interval_decision(incumbent["final"], challenger["final"])
        if decision != "unresolved":
            break
        threshold = contender_threshold(arm, incumbent["final"], challenger["final"])
        if threshold is None:
            continue
        if subjects[arm]["final"]["lower_bound"] > limits.assessment.exclusion_through:
            reason = "all permitted exclusion layers are already certified"
            continue
        if usage["calls"] >= limits.max_calls:
            reason = "refinement call limit reached"
            break
        allowance = min(limits.max_exclusion_steps-usage["exclusion_steps"], limits.assessment.max_exclusion_steps)
        if allowance <= 0:
            reason = "additional exclusion-production allowance exhausted"
            break
        policy = replace(reader_policy(limits, usage), max_exclusion_steps=allowance)
        subject = subjects[arm]
        available_units = limits.max_lift_comparison_units-usage["lift_comparison_units"]
        refinement = refine_representative(reps[arm], subject["score"], threshold=threshold, limits=policy,
                                           max_lift_comparison_units=available_units)
        used = refinement["exclusion_steps"]
        if type(used) is not int or not 0 <= used <= allowance:
            raise ValueError("refinement violated the additional producer budget")
        usage["calls"] += 1
        usage["exclusion_steps"] += used
        charge_reader(usage, refinement["reader_usage"])
        if (usage["exclusion_verify_steps"] > limits.assessment.inspection.max_exclusion_verify_steps or
                usage["lift_comparison_units"] > limits.max_lift_comparison_units):
            raise ValueError("refinement violated the cumulative reader policy")
        result["attempts"].append({"arm": arm, "threshold": threshold, "allowance": allowance, "refinement": refinement})
        if refinement["status"] == "budget_exhausted":
            reason = refinement.get("reason") or "refinement reader budget exhausted"
            break
        if refinement["status"] != "checked":
            raise ValueError(refinement.get("reason") or "refinement failed independent checking")
        old = subject["baseline"]
        previous, new = refinement["baseline"]["pauli"], refinement["result"]["pauli"]
        if (any(old[k] != previous[k] for k in ("lower_bound", "upper_bound")) or
                not old["lower_bound"] <= new["lower_bound"] <= new["upper_bound"] <= old["upper_bound"]):
            raise ValueError("refinement fails to preserve the independently checked baseline")
        status = "exact" if new["lower_bound"] == new["upper_bound"] else "bounded"
        subject["final"] = {"lower_bound": new["lower_bound"], "upper_bound": new["upper_bound"], "status": status}
        subject["evidence_origin"] = refinement["evidence_origin"]
        reason = refinement.get("reason") or "refinement retained overlapping intervals"
    result["decision"] = interval_decision(incumbent["final"], challenger["final"])
    result["reason"] = reason if result["decision"] == "unresolved" else None


def compare_study_contenders(path, incumbent_trial, challenger_trial, *, limits=ContenderLimits()):
    """Compare the finite Pauli distances of two checked study representatives.

    Both selected rows come from one read-only snapshot. Their raw supports
    and representative bindings are checked independently of their saved
    objectives. Comparison does not replay the study's full parent trajectory.
    Each distinct representative is eligible for at most one new threshold
    query. Evidence-bearing reports retain the original programs and runs.
    """
    return compare_snapshot(path, incumbent_trial, challenger_trial, limits=limits, reader=runtime_provenance())


def compare_snapshot(path, incumbent_trial, challenger_trial, *, limits, reader, connection=None):
    """Compare within an existing study transaction or open a read-only snapshot."""
    if connection is not None and not connection.in_transaction:
        raise ValueError("an existing comparison connection must hold a transaction")
    if not isinstance(limits, ContenderLimits):
        raise TypeError("limits must be ContenderLimits")
    usage = dict(selected_bytes=0, affine_steps=0, proposal_sites=0, calls=0, exclusion_steps=0,
                 exclusion_verify_steps=0, lift_comparison_units=0, rank_records_verified=0, workflow={})
    result = {"schema": SCHEMA, "scope": "two_checked_representative_full_pauli_distances",
              "status": "invalid_record", "decision": "unresolved", "reason": None,
              "limits": asdict(limits), "reader": reader, "study": None, "subjects": {},
              "attempts": [], "usage": usage}
    try:
        config, rows = read_pair(path, incumbent_trial, challenger_trial, limits, result, connection=connection)
        reps, bound_rows, reviewed = {}, {}, {}
        for arm, trial in (("incumbent", incumbent_trial), ("challenger", challenger_trial)):
            row = rows[trial]
            if trial not in bound_rows:
                bound_rows[trial] = bind_subject(config, row, limits, usage)
            rep, template = bound_rows[trial]
            subject = dict(template)
            result["subjects"][arm], reps[arm] = subject, rep
            # Rows sharing a first evaluation bind the identical SQL score cell.
            key = subject["first_trial"]
            if key is None or key not in reviewed:
                status, interval = checked_baseline(rep, subject, config, limits, usage)
                if key is not None:
                    reviewed[key] = status, interval
            else:
                status, interval = reviewed[key]
            subject.update(baseline_status=status, baseline=interval, final=interval,
                           evidence_origin="baseline" if interval is not None else None)
        _compare(reps, result, limits)
    except JSONLimitExceeded as error:
        result.update(status="budget_exhausted", decision="unresolved", reason=str(error))
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as error:
        result.update(status="invalid_record", decision="unresolved", reason=str(error))
    return result


__all__ = ["ContenderLimits", "compare_study_contenders"]
