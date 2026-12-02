"""Bind a retained live comparison to its SQL subjects and check its finite conclusions."""
from dataclasses import fields, is_dataclass, replace

from qeclang.constructions.records import canonical_json
from qeclang.workflow.json_input import JSONLimitExceeded
from .checked_study_audit import _require
from .contender_policy import check_contender_policy
from .decision_inspection import inspect_contender_decision
from .refinement_decision import ContenderLimits, SCHEMA
from .refinement_subjects import bind_subject, charge_reader, checked_baseline, reader_policy


def _intersection(historical, reader):
    options = {}
    for f in fields(historical):
        old, cap = getattr(historical, f.name), getattr(reader, f.name)
        if is_dataclass(old):
            options[f.name] = _intersection(old, cap)
        elif f.name.startswith("max_"):
            options[f.name] = min(old, cap)
    return replace(historical, **options)


def _remaining(limits, used, event):
    return ContenderLimits(
        max_input_bytes=event["receipt_bytes"],
        max_calls=limits.max_refinement_calls-used["refinement_calls"],
        max_proposal_sites=limits.max_proposal_sites-used["proposal_sites"],
        max_lift_comparison_units=limits.max_lift_comparison_units-used["lift_comparison_units"],
        affine=replace(limits.affine, max_steps=limits.affine.max_steps-used["affine_steps"]),
        assessment=reader_policy(limits, used))


def _charge(used, counters):
    used["proposal_sites"] += counters["proposal_sites"]
    used["affine_steps"] += counters["affine_steps"]
    charge_reader(used, counters)


def _preflight(rows, config, historical, reader):
    """Avoid mistaking a refusal under a smaller replay cap for a historical stop.

    Previous independent replay of these exact scores gives an upper bound
    on the work of admitting both again, including each native proof workflow.
    """
    def need(amount, old_cap, reader_cap):
        if min(amount, old_cap) > reader_cap:
            raise JSONLimitExceeded("insufficient cumulative replay budget for the historical comparison baselines")
    need(len(rows)*config.lift, historical.max_proposal_sites, reader.max_proposal_sites)
    need(sum(r["identity"]["canonical_steps"] + r["identity"]["verification_steps"] for _, r in rows),
         historical.affine.max_steps, reader.affine.max_steps)
    need(sum(r["_baseline_units"]["lift"] for _, r in rows),
         historical.max_lift_comparison_units, reader.max_lift_comparison_units)
    old, fresh = historical.assessment.inspection, reader.assessment.inspection
    keys = set().union(*(r["_baseline_units"]["workflow"] for _, r in rows))
    for key in keys:
        amount = sum(r["_baseline_units"]["workflow"].get(key, 0) for _, r in rows)
        if key in ("artifact_bytes", "validation_work"):
            field = "max_bytes" if key == "artifact_bytes" else "max_validation_work"
            need(amount, getattr(old.artifacts, field), getattr(fresh.artifacts, field))
        else:
            need(amount, getattr(old, "max_"+key), getattr(fresh, "max_"+key))


def _baseline_gate(receipt, rows, meta, config, historical, reader, used):
    selected, size = 0, len(canonical_json(meta))
    for extent in (size, *(row["selected_bytes"] for _, row in rows)):
        if selected + extent > historical.max_input_bytes:
            break
        selected += extent
    complete = selected == size + sum(row["selected_bytes"] for _, row in rows)
    expected_meta = meta if selected >= size else None
    _require(receipt["usage"]["selected_bytes"] == selected and
             canonical_json(receipt["study"]) == canonical_json(expected_meta),
             "comparison did not select the bound study metadata and SQL bytes")
    counters = dict(proposal_sites=0, affine_steps=0, rank_records_verified=0, exclusion_verify_steps=0,
                    lift_comparison_units=0, workflow={})
    subjects = {}
    refused = not complete
    if complete:
        _preflight(rows, config, historical, reader)
        effective = _intersection(historical, reader)
        try:
            for arm, row in rows:
                rep, subject = bind_subject(config, row, effective, counters)
                subjects[arm] = subject
                status, interval = checked_baseline(rep, subject, config, effective, counters)
                _require(status == "scored" and interval is not None, "live tie requires two finite baseline scores")
                subject.update(baseline_status=status, baseline=interval, final=interval, evidence_origin="baseline")
        except JSONLimitExceeded:
            refused = True
        finally:
            _charge(used, counters)
    _require(type(receipt["subjects"]) is dict and receipt["subjects"].keys() == subjects.keys(),
             "comparison subjects differ from the admitted live pair")
    for arm, expected in subjects.items():
        actual = receipt["subjects"][arm]
        _require(type(actual) is dict and actual.keys() == expected.keys(), "invalid live subject fields")
        for key in expected:
            if refused or key not in ("final", "evidence_origin"):
                _require(canonical_json(actual[key]) == canonical_json(expected[key]),
                         f"live {arm} differs from its SQL subject or baseline ({key})")
    _require((receipt["status"] == "budget_exhausted") == refused,
             "historical comparison reader decision differs from replayed admission")
    # The comparison visits each fresh representative exactly once before
    # refinement. Only the calls can add proof-reader charges after that.
    computed = {**counters, "workflow": counters["workflow"].copy()}
    for attempt in receipt["attempts"]:
        charge_reader(computed, attempt["refinement"]["reader_usage"])
    for key, value in computed.items():
        _require(canonical_json(value) == canonical_json(receipt["usage"][key]),
                 f"comparison {key} differs from its bound baselines and call charges")
    return refused


def audit_receipt(event, incumbent, challenger, meta, config, effective, limits, used):
    receipt = event["receipt"]
    _require(type(receipt) is dict and receipt.get("schema") == SCHEMA
             and receipt.get("scope") == "two_checked_representative_full_pauli_distances"
             and receipt.get("status") == event["comparison_status"] and
             receipt.get("decision") == event["decision"] and receipt["usage"]["exclusion_steps"] == event["steps"],
             "feedback event does not match its comparison receipt")
    runtime = {k: meta["provenance"].get(k) for k in ("source_sha256", "python_version",
                                                       "python_implementation", "package_version")}
    _require(canonical_json(receipt["reader"]) == canonical_json(runtime),
             "comparison runtime declaration differs from the live study")
    reader = _remaining(limits, used, event)
    _require(type(receipt.get("attempts")) is list and len(receipt["attempts"]) <= 2,
             "invalid live contender call count")
    calls = len(receipt["attempts"])
    if calls > reader.max_calls:
        raise JSONLimitExceeded("feedback comparison exceeds the cumulative refinement call limit")
    used["refinement_calls"] += calls
    check_contender_policy(receipt, effective)
    rows = (("incumbent", incumbent), ("challenger", challenger))
    refused = _baseline_gate(receipt, rows, meta, config, effective, reader, used)
    if refused:
        return None
    reader = replace(_remaining(limits, used, event), max_calls=calls)
    reviewed = inspect_contender_decision(receipt, limits=reader)
    _charge(used, reviewed["reader_usage"])
    if reviewed["reader_status"] == "budget_exhausted":
        raise JSONLimitExceeded(reviewed["reason"])
    _require(reviewed["reader_status"] == "checked", reviewed["reason"] or "comparison proof did not check")
    return reviewed["decision"]
