"""Bounded threshold refinement of checked finite CSS distances on one representative."""
from copy import deepcopy
from dataclasses import asdict

from qeclang.analysis.certificate_io import verify_certificate_record
from qeclang.analysis.low_weight import certify_low_weight, low_weight_id
from qeclang.analysis.syndrome_branch import branch_record_id, certify_syndrome_branch
from qeclang.constructions.records import canonical_json, digest
from qeclang.io import from_dict
from qeclang.workflow import execute
from qeclang.workflow.json_input import JSONLimitExceeded, validate_json_data
from qeclang.workflow.low_weight_payload import BRANCH_SCHEMA, exclusion_payload
from .assessment import AssessmentLimits, _program
from .checked_score import inspect_representative
from .refinement_evidence import check_workflow, native_premises, predicate, threshold_value


SCHEMA = "qeclang.score_refinement.v1"


def _starting_score(lift, score, limits, max_units):
    return inspect_representative(lift, score, limits=limits, max_lift_comparison_units=max_units,
                                  include_workflow_inspection=True)


def _objective(old, result):
    return [old[0], result["pauli"]["lower_bound"], *old[2:]]


def _produce(code, sector, through, limits, remaining):
    options = dict(max_steps=remaining, max_axis=limits.max_axis,
                   max_bits=limits.max_exclusion_bits, max_indices=limits.max_exclusion_indices)
    branch = limits.exclusion_method == "syndrome_branch"
    if branch:
        return certify_syndrome_branch(code, sector, through, permutations=[], **options)
    return certify_low_weight(code, sector, through=through, **options)


def _check_response(proof, source, sector, through, limits):
    branch = limits.exclusion_method == "syndrome_branch"
    exclusion_payload(proof)
    if (proof["source"] != source or proof["sector"] != sector or proof["through"] != through
            or (proof["schema"] == BRANCH_SCHEMA) != branch or proof.get("permutations")
            or proof["record_id"] != (branch_record_id(proof) if branch else low_weight_id(proof))):
        raise ValueError("exclusion response differs from its source, sector, depth, method or identity")


def _attempt(code, source, sector, threshold, entry, bounds, limits, out):
    lo, hi = bounds["lower_bound"], bounds["upper_bound"]
    through = min(threshold, hi - 1, limits.exclusion_through)
    remaining = limits.max_exclusion_steps - out["exclusion_steps"]
    row = dict(sector=sector, status=None, through=through, step_allowance=remaining,
               steps=0, record_id=None, reason=None)
    out["attempts"].append(row)
    if through < lo:
        row["status"] = "already_excluded" if lo > threshold else "depth_limit"
        return False, False
    if remaining == 0:
        row["status"] = "budget_exhausted"
        return False, False
    row["status"] = "invalid_evidence"
    try:
        proof = _produce(code, sector, through, limits, remaining)
    except (ValueError, TypeError, KeyError) as error:
        row.update(steps=remaining, reason="producer gave no counter; charged its remaining allowance")
        out["exclusion_steps"] += remaining
        raise ValueError(row["reason"]) from error
    reported = proof.get("steps") if type(proof) is dict else None
    if type(reported) is not int or not 0 <= reported <= remaining:
        row.update(steps=remaining, reason="invalid producer counter; charged its remaining allowance")
        out["exclusion_steps"] += remaining
        raise ValueError(row["reason"])
    row["steps"] = reported
    out["exclusion_steps"] += reported
    _check_response(proof, source, sector, through, limits)
    row.update(status=proof["status"], record_id=proof["record_id"], reason=proof["reason"])
    if proof["status"] == "budget_exhausted":
        return False, False
    if proof["status"] == "excluded":
        entry["selected_exclusion"] = proof
        return True, False
    witness = proof["witness"]
    if (not verify_certificate_record(code, witness, max_axis=code.n, max_bits=2*code.n)
            or witness["kind"] != "css_logical" or witness["claim"]["sector"] != sector
            or not lo <= witness["claim"]["distance_upper_bound"] <= through):
        raise ValueError("found upper witness fails its exact syndrome, dual parity, or existing lower bound")
    entry["upper_witness"] = witness
    return True, True


def refine_representative(lift, previous_score, *, threshold, limits=AssessmentLimits(),
                          max_lift_comparison_units=1_000_000):
    """Decide whether d exceeds threshold using fresh or already checked finite premises.

    Requests at most one exclusion in each unresolved sector, in X then Z order.
    A parity-checked witness at or below threshold resolves the query immediately.
    An exclusion is accepted only in a completed, independently inspected distance
    workflow. The fixed depth and producer quotas apply to new requests. Workflow
    inspection charges accumulate across the baseline and newly joined proofs.
    A missing or malformed producer counter charges the remaining allowance.
    The accepted program/run always support the returned sector and Pauli intervals.
    """
    threshold_value(threshold)
    if not isinstance(limits, AssessmentLimits):
        raise TypeError("limits must be AssessmentLimits")
    start = _starting_score(lift, previous_score, limits, max_lift_comparison_units)
    out = {"schema": SCHEMA, "threshold": threshold, "status": start["reader_status"],
           "representative": None, "source": None, "baseline_score_digest": None,
           "baseline": None, "result": None, "objective": None, "predicate": None,
           "historical_exclusion_steps": start["historical_exclusion_steps"], "exclusion_steps": 0,
           "attempts": [], "reader_usage": deepcopy(start["reader_usage"]),
           "evidence_origin": None, "refinement_status": "baseline_unavailable", "reason": start["reason"],
           "program": None, "run": None, "inspection": None, "limits": asdict(limits)}
    if start["reader_status"] != "checked":
        return out
    out.update(representative=previous_score["representative"], source=previous_score["source"],
               baseline_score_digest=digest(previous_score))
    if start["status"] != "scored":
        out.update(status="ineligible", reason="the baseline has no ranked full-distance interval")
        return out
    review = start["workflow_inspection"]
    try:
        premises, baseline = native_premises(previous_score, review)
    except ValueError as error:
        out.update(status="invalid_record", reason=str(error))
        return out
    out.update(status="checked", reason=None, baseline=baseline, result=deepcopy(baseline),
               objective=start["objective"], predicate=predicate(baseline, threshold),
               evidence_origin="baseline", refinement_status="not_needed", inspection=review,
               program=deepcopy(previous_score["program"]), run=deepcopy(previous_score["run"]))
    if out["predicate"] != "unresolved":
        return out
    code = from_dict(previous_score["code"], max_qubits=limits.max_axis, max_checks=limits.max_axis,
                     max_bits=limits.max_matrix_bits)
    changed = False
    try:
        for sector in ("x", "z"):
            update, decisive_witness = _attempt(code, out["source"], sector, threshold, premises[sector],
                                                baseline[sector], limits, out)
            changed |= update
            if decisive_witness:
                break
        if not changed:
            out["refinement_status"] = "no_change"
            return out
        program = _program(code, premises)
        run = execute(program, limits=limits.execution)
        if run["status"] != "completed":
            out.update(refinement_status="execution_refused", reason=run["trace"][-1]["reason"])
            return out
        result, inspection = check_workflow(program, run, previous_score, baseline, limits.inspection,
                                            out["reader_usage"])
        out.update(result=result, predicate=predicate(result, threshold), evidence_origin="refinement",
                   objective=_objective(start["objective"], result), refinement_status="strengthened",
                   program=program.to_dict(), run=run, inspection=inspection)
    except JSONLimitExceeded as error:
        out.update(refinement_status="inspection_refused", reason=str(error))
    except (ValueError, TypeError, KeyError) as error:
        out.update(refinement_status="invalid_evidence", reason=str(error))
    return out


def _metadata(receipt, start):
    label = receipt["refinement_status"]
    origin = receipt["evidence_origin"]
    if (label not in ("not_needed", "strengthened", "no_change", "execution_refused",
                      "inspection_refused", "invalid_evidence")
            or (origin == "refinement") != (label == "strengthened")
            or receipt["historical_exclusion_steps"] != start["historical_exclusion_steps"]
            or type(receipt["historical_exclusion_steps"]) is not int):
        raise ValueError("invalid refinement or historical baseline metadata")
    attempts = receipt["attempts"]
    ceiling = receipt["limits"]["max_exclusion_steps"]
    if (type(attempts) is not list or len(attempts) > 2 or type(ceiling) is not int or ceiling < 0
            or type(receipt["exclusion_steps"]) is not int):
        raise ValueError("invalid refinement attempt ledger")
    spent = 0
    for sector, row in zip(("x", "z"), attempts):
        if (type(row) is not dict or row.get("sector") != sector or type(row.get("steps")) is not int
                or type(row.get("through")) is not int or row["through"] < 0
                or type(row.get("step_allowance")) is not int or row["step_allowance"] != ceiling - spent
                or not 0 <= row["steps"] <= row["step_allowance"]
                or row.get("status") not in ("already_excluded", "depth_limit", "budget_exhausted",
                                             "found", "excluded", "invalid_evidence")):
            raise ValueError("refinement attempt violates its declared order or work allowance")
        spent += row["steps"]
    if receipt["exclusion_steps"] != spent:
        raise ValueError("refinement aggregate spend differs from its attempt ledger")


def inspect_refinement(lift, previous_score, refinement, *, limits=AssessmentLimits(),
                       max_lift_comparison_units=1_000_000):
    """Recheck a finite threshold receipt without running its producers.

    The reader binds the original score, physical presentation, complete program,
    accepted endpoint and predicate. Attempt diagnostics, runtime and past work
    are historical. No comparison can be released for an unscored starting code.
    """
    usage = {"rank_records_verified": 0, "lift_comparison_units": 0, "exclusion_verify_steps": 0}
    out = dict(reader_status="invalid_record", baseline=None, result=None, predicate=None,
               objective=None, reader_usage=usage, reason=None)
    try:
        validate_json_data(refinement, limits=limits.inspection.record)
        if (type(refinement) is not dict or refinement.get("schema") != SCHEMA
                or refinement.get("status") != "checked"):
            raise ValueError("receipt must claim a finite checked refinement")
        threshold = threshold_value(refinement["threshold"])
        start = _starting_score(lift, previous_score, limits, max_lift_comparison_units)
        usage.update(start["reader_usage"])
        if start["reader_status"] == "budget_exhausted":
            raise JSONLimitExceeded(start["reason"])
        if start["reader_status"] != "checked" or start["status"] != "scored":
            raise ValueError("a checked finite baseline is required")
        _metadata(refinement, start)
        if (refinement["baseline_score_digest"] != digest(previous_score)
                or refinement["representative"] != previous_score["representative"]
                or refinement["source"] != previous_score["source"]):
            raise ValueError("refinement belongs to a different score or physical presentation")
        _, baseline = native_premises(previous_score, start["workflow_inspection"])
        if refinement["evidence_origin"] == "baseline":
            if any(canonical_json(refinement[key]) != canonical_json(previous_score[key])
                   for key in ("program", "run")):
                raise ValueError("baseline-origin receipt replaced its original workflow")
            result = baseline
        elif refinement["evidence_origin"] == "refinement":
            result, _ = check_workflow(refinement["program"], refinement["run"], previous_score,
                                       baseline, limits.inspection, usage)
            if result == baseline:
                raise ValueError("claimed refinement did not strengthen any checked endpoint")
        else:
            raise ValueError("unknown refinement evidence origin")
        facts = dict(baseline=baseline, result=result, predicate=predicate(result, threshold),
                     objective=_objective(start["objective"], result))
        if canonical_json(facts) != canonical_json({key: refinement[key] for key in facts}):
            raise ValueError("stored threshold conclusion differs from its checked evidence")
        out.update(**facts, reader_status="checked")
    except JSONLimitExceeded as error:
        out.update(reader_status="budget_exhausted", reason=str(error))
    except (KeyError, TypeError, ValueError) as error:
        out.update(reason=str(error))
    return out


__all__ = ["refine_representative", "inspect_refinement"]
