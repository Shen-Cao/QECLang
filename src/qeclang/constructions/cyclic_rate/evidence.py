"""Produce a cyclic dimension distribution and check it without factorization."""
from dataclasses import fields
from math import comb

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from .model import FACTS, SCHEMA, CyclicRateSpec, RateLimits, admit, report
from .population import summarize
from .recount import recount
from .residues import factor_counts


def _same(actual, expected):
    if type(actual) is not type(expected):
        return False
    if type(expected) is dict:
        return len(actual) == len(expected) and all(
            k in actual and _same(actual[k], v) for k, v in expected.items())
    if type(expected) is list:
        return len(actual) == len(expected) and all(_same(a, b) for a, b in zip(actual, expected))
    return actual == expected


def _header(spec, receipt, limits):
    if (type(receipt) is not dict or receipt.keys() != report(spec, limits).keys()
            or receipt["schema"] != SCHEMA or CyclicRateSpec.from_dict(receipt["spec"]) != spec):
        raise ValueError("rate census is bound to a different schema or construction family")
    raw = receipt["limits"]
    if type(raw) is not dict or raw.keys() != {f.name for f in fields(RateLimits)}:
        raise ValueError("incorrect historical census limit fields")
    historical = RateLimits(**raw)
    if type(receipt["steps"]) is not int or not 0 <= receipt["steps"] <= historical.max_steps:
        raise ValueError("census work outside the declared allowance")
    if receipt["status"] in ("budget_exhausted", "invalid_record"):
        if (type(receipt["reason"]) is not str or not receipt["reason"]
                or any(receipt[k] is not None for k in FACTS)):
            raise ValueError("unverified census makes population claims")
        return None
    if receipt["status"] != "certified" or receipt["reason"] is not None:
        raise ValueError("invalid rate census status")
    return historical


def certify_cyclic_rate(spec, *, limits=RateLimits()):
    """Count the exact k spectrum of all ordered supports, including zero-dimensional codes."""
    row = report(spec, limits)
    budget = ArithmeticBudget(limits.max_steps)
    try:
        counts = factor_counts(spec, budget, limits)
        row.update(status="certified", **summarize(spec, *counts, budget))
    except WorkLimitExceeded as exc:
        row.update(status="budget_exhausted", reason=str(exc))
    row["steps"] = budget.used
    return row


def check_cyclic_rate(spec, receipt, *, limits=RateLimits()):
    """Recount direct gcds with the full modulus and check every claimed population."""
    out = report(spec, limits, inspection=True)
    budget = ArithmeticBudget(limits.max_steps)
    try:
        historical = _header(spec, receipt, limits)
        if historical is None:
            return {**out, "status": "no_evidence", "reason": "no complete dimension census retained"}
        counts = recount(spec, budget, limits)
        facts = summarize(spec, *counts, budget)
        if any(not _same(receipt[k], v) for k, v in facts.items()):
            raise ValueError("rate census differs from independent polynomial enumeration")
        if (facts["total_pairs"] != comb(spec.order, spec.weight_a)*comb(spec.order, spec.weight_b)
                or sum(r["total"] for r in facts["histogram"]) != facts["total_pairs"]):
            raise ValueError("unanchored counts differ from the direct binomial population")
        try:
            minimum = ArithmeticBudget(receipt["steps"])
            admit(spec, minimum, historical)
            minimum.charge(facts["products"])
        except WorkLimitExceeded as exc:
            raise ValueError("historical census budget cannot cover the requested supports") from exc
        if (max(map(len, counts)) > historical.max_groups
                or facts["products"] > historical.max_products):
            raise ValueError("reported gcd table exceeds historical limits")
        out.update(status="checked", **facts)
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (KeyError, TypeError, ValueError) as exc:
        out.update(reason=str(exc))
    out["steps"] = budget.used
    return out
