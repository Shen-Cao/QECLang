"""Independent proof replay for an indexed population of cyclic code presentations."""
from dataclasses import fields

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.analysis.cyclic_quotient.physical import keys, require
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.workflow.json_input import JSONLimitExceeded, canonical_json, validate_json_data
from .aggregate import admit_cover, aggregate, inspect_assessment, representative, upper_limit
from .model import FACTS, SCHEMA, CoverageLimits, CoverageReaderLimits, report


def _natural(value):
    return type(value) is int and 0 <= value < 2**63


def _header(spec, row, limits):
    expected = ("schema", "spec", "status", "reason", "reader_usage", "limits", "cover", "bound",
                "assessments", "production_steps", *FACTS)
    require(keys(row, expected) and row["schema"] == SCHEMA
            and CyclicDivisorSpec.from_dict(row["spec"]) == spec, "invalid coverage record or domain")
    require(type(row["assessments"]) is list and _natural(row["production_steps"])
            and (row["reason"] is None or type(row["reason"]) is str and row["reason"]),
            "invalid coverage accounting or reason")
    historical = row["reader_usage"]
    require(keys(historical, ("cover", "bound_steps", "workflow")) and _natural(historical["bound_steps"])
            and all(type(historical[name]) is dict and all(type(v) is int and v >= 0
                    for v in historical[name].values()) for name in ("cover", "workflow")),
            "invalid historical verification counters")
    policy = row["limits"]
    require(keys(policy, tuple(f.name for f in fields(CoverageLimits)))
            and _natural(policy["max_total_steps"]) and _natural(policy["max_evaluations"])
            and type(policy["portfolio"]) is dict and _natural(policy["portfolio"].get("max_steps"))
            and row["production_steps"] <= policy["max_total_steps"]
            and len(row["assessments"]) <= policy["max_evaluations"], "inconsistent production ceilings")
    if row["status"] in ("budget_exhausted", "invalid_record"):
        require(all(row[key] is None for key in (*FACTS, "cover", "bound"))
                and row["reason"] and not row["assessments"], "refusal makes a coverage claim")
        return False
    if len(row["assessments"]) > limits.max_evaluations:
        raise WorkLimitExceeded("representative records exceed reader max_evaluations")
    return True


def _review(spec, row, limits, usage):
    cover = row["cover"]
    counts = admit_cover(spec, cover, limits, usage)
    ceiling = upper_limit(spec, row["bound"], limits, usage)
    groups = cover["groups"]
    require(len(row["assessments"]) <= len(groups), "too many assessments for the supplied cover")
    verified = []
    total = 0
    old = row["limits"]["portfolio"]
    for i, entry in enumerate(row["assessments"]):
        group = groups[i]
        allowance = min(row["limits"]["max_total_steps"] - total, old["max_steps"])
        require(keys(entry, ("index", "steps", "allowance", "receipt", "reason"))
                and type(entry["index"]) is int and entry["index"] == group["maps"][0][0]
                and type(entry["allowance"]) is int and entry["allowance"] == allowance > 0
                and _natural(entry["steps"]) and entry["steps"] <= allowance,
                "assessment differs from the representative or historical allowance")
        total += entry["steps"]
        receipt = entry["receipt"]
        if receipt is None:
            require(type(entry["reason"]) is str and entry["reason"], "missing refusal reason")
            continue
        require(type(receipt) is dict and entry["reason"] is None and receipt["steps"] == entry["steps"]
                and canonical_json(receipt["limits"]) == canonical_json({**old, "max_steps": allowance}),
                "retained portfolio differs from historical policy or work")
        review = inspect_assessment(representative(spec, group), receipt, limits, usage)
        verified.append((group, review))
    require(total == row["production_steps"], "assessment work does not reconcile")
    recorded = row["reader_usage"]
    require(recorded["cover"] == usage["cover"] and recorded["bound_steps"] >= usage["bound_steps"]
            and all(recorded["workflow"].get(k, -1) >= v for k, v in usage["workflow"].items()),
            "reported verification work cannot support retained evidence")
    return aggregate(counts, ceiling, verified)


def check_domain_coverage(spec, receipt, *, limits=CoverageReaderLimits()):
    """Reconstruct coverage and every credited interval under a cumulative reader policy."""
    out = report(spec, limits, inspect=True)
    try:
        validate_json_data(receipt, limits=limits.wire)
        if not _header(spec, receipt, limits):
            return {**out, "status": "no_evidence", "reason": "no retained domain coverage"}
        facts = _review(spec, receipt, limits, out["reader_usage"])
        require(all(canonical_json(receipt[key]) == canonical_json(value) for key, value in facts.items()),
                "declared population or maximum differs from the verified cover and scores")
        out.update(facts)
        out.update(status="checked", result_status=facts["status"])
    except (WorkLimitExceeded, JSONLimitExceeded) as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (TypeError, KeyError, ValueError) as exc:
        out.update(reason=str(exc))
    return out
