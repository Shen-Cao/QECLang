"""Read and bind a pair of representative scores without replaying a study trajectory."""
from contextlib import nullcontext
from dataclasses import replace

from qeclang.constructions.records import canonical_json, to_dict
from qeclang.workflow.json_input import JSONLimitExceeded
from . import checked_study_storage as storage
from .checked_score import check_historical_policy, inspect_representative
from .checked_study import config_from_dict
from .checked_study_audit import _identify
from .refinement_evidence import remaining_inspection
from .study import _candidate


def read_pair(path, incumbent, challenger, limits, result, *, connection=None):
    used = result["usage"]
    if any(type(i) is not int or not 0 <= i < 2**63 for i in (incumbent, challenger)):
        raise ValueError("both trial indices must be nonnegative SQLite integers")
    with (storage.snapshot(path) if connection is None else nullcontext(connection)) as db:
        meta = storage.metadata(db, max_bytes=limits.max_input_bytes)
        used["selected_bytes"], = db.execute(
            "SELECT length(CAST(payload AS BLOB)) FROM checked_metadata WHERE id=1").fetchone()
        config = config_from_dict(meta["config"])
        if (type(meta["provenance"]) is not dict or
                meta["provenance"].get("proposal_algorithm") != "cyclic-scalar-fixed-support.v1" or
                meta["provenance"].get("evaluation_algorithm") != "checked-representative.v1"):
            raise ValueError("unsupported checked study algorithms")
        result["study"] = meta
        rows = {}
        for trial in (incumbent, challenger):
            if trial not in rows:
                row = storage.stored_trial(db, trial, max_bytes=limits.max_input_bytes-used["selected_bytes"])
                used["selected_bytes"] += row["selected_bytes"]
                rows[trial] = row
    return config, rows


def bind_subject(config, row, limits, usage):
    """Reconstruct the raw supports and independently repeat the declared identity test."""
    if usage["proposal_sites"] + config.lift > limits.max_proposal_sites:
        raise JSONLimitExceeded("selected raw proposals exceed max_proposal_sites")
    usage["proposal_sites"] += config.lift
    proposal = row["proposal"]
    if type(proposal) is not dict:
        raise ValueError("invalid selected proposal")
    for key in ("a_support", "b_support"):
        support = proposal.get(key)
        if (type(support) is not list or len(support) != config.terms or
                any(type(i) is not int or not 0 <= i < config.lift for i in support) or
                support != sorted(set(support))):
            raise ValueError("raw support does not match the saved study domain")
    raw = _candidate(proposal["a_support"], proposal["b_support"], config.lift)
    rep, identity = _identify(raw, config, row["identity"], limits, usage)
    manifest = to_dict(rep) if rep is not None else None
    if (row["raw_fingerprint"] != identity["source"] or row["representative_fingerprint"] != identity["representative"]
            or canonical_json(manifest) != canonical_json(row["representative"])):
        raise ValueError("selected raw proposal or representative differs from its identity evidence")
    if not 0 <= row["trial"] < config.max_trials:
        raise ValueError("selected trial exceeds historical trial limit")
    first = row["first_trial"]
    if first is None:
        status = "identity_refused" if rep is None else "evaluation_limit"
    else:
        if rep is None or not 0 <= first <= row["trial"]:
            raise ValueError("missing representative or invalid score linkage")
        status = "evaluated" if first == row["trial"] else "cached"
    if status != row["trial_status"]:
        raise ValueError("selected trial status differs from its score linkage")
    keys = ("trial", "raw_fingerprint", "representative_fingerprint", "first_trial",
            "proposal", "identity", "representative", "score", "trial_status", "effective_exclusion_steps")
    return rep, {**{key: row[key] for key in keys}, "baseline": None, "final": None,
                 "baseline_status": None, "evidence_origin": None}


def reader_policy(limits, usage):
    policy = limits.assessment
    return replace(policy, inspection=remaining_inspection(policy.inspection, usage))


def charge_reader(usage, counters):
    for key in ("lift_comparison_units", "exclusion_verify_steps", "rank_records_verified"):
        usage[key] += counters[key]
    for key, amount in counters.get("workflow", {}).items():
        usage["workflow"][key] = usage["workflow"].get(key, 0) + amount


def checked_baseline(rep, subject, config, limits, usage):
    score = subject["score"]
    if score is None:
        return subject["trial_status"], None
    allowance = subject["effective_exclusion_steps"]
    if (type(allowance) is not int or not 0 <= allowance <= min(config.max_total_exclusion_steps,
                                                                config.assessment.max_exclusion_steps) or
            type(score["exclusion_steps"]) is not int or not 0 <= score["exclusion_steps"] <= allowance):
        raise ValueError("selected score exceeds its reported historical allowance")
    if score["status"] == "storage_limit":
        expected = {"status": "storage_limit", "stage": "storage", "k": None, "pauli": None,
                    "reason": "retained proof exceeds storage allowance", "objective": None,
                    "representative": subject["representative_fingerprint"], "exclusion_steps": score["exclusion_steps"]}
        if canonical_json(expected) != canonical_json(score):
            raise ValueError("malformed stored proof refusal")
        return "storage_limit", None
    review = inspect_representative(rep, score, limits=reader_policy(limits, usage),
                                    max_lift_comparison_units=limits.max_lift_comparison_units-usage["lift_comparison_units"])
    charge_reader(usage, review["reader_usage"])
    if review["reader_status"] == "budget_exhausted":
        raise JSONLimitExceeded(review["reason"])
    if review["reader_status"] != "checked":
        raise ValueError(review["reason"])
    check_historical_policy(rep, score, limits=replace(config.assessment, max_exclusion_steps=allowance),
                            max_lift_comparison_units=config.max_lift_comparison_units,
                            reader_usage=review["reader_usage"])
    return review["status"], review["pauli"]
