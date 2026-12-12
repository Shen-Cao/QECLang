"""Verify one annihilator word by an ordinary polynomial identity."""
from dataclasses import fields

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded, poly_mul
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from ..cyclic_quotient.physical import keys, require
from ..cyclic_quotient.words import decode_word
from .model import FACTS, SCHEMA, DivisorBoundLimits, admit, facts, report


def _header(spec, receipt, target, limits):
    require(keys(receipt, report(spec, limits)) and receipt["schema"] == SCHEMA
            and receipt["scope"] == "positive_dimension_members", "invalid domain bound envelope")
    data = receipt["spec"]
    require(type(data) is dict and data.get("order") == spec.order and CyclicDivisorSpec.from_dict(data) == spec,
            "bound describes a different domain")
    require(keys(receipt["limits"], tuple(f.name for f in fields(DivisorBoundLimits))),
            "invalid historical bound limits")
    old = DivisorBoundLimits(**receipt["limits"])
    require(type(receipt["steps"]) is int and 0 <= receipt["steps"] <= old.max_steps
            and type(receipt["candidates"]) is int and 0 <= receipt["candidates"] <= old.max_candidates,
            "inconsistent historical work")
    require(receipt["reason"] is None or type(receipt["reason"]) is str and receipt["reason"],
            "invalid reason")
    if receipt["status"] != "bounded":
        require(receipt["status"] in ("unavailable", "invalid_record", "budget_exhausted")
                and receipt["reason"] and all(receipt[k] is None for k in FACTS)
                and not receipt["candidates"], "refusal contains distance evidence")
        return False
    if target is not None:
        require(type(target) is int and target == receipt["target"], "different requested target")
    require(spec.order <= old.max_order and max(spec.weight_a, spec.weight_b) <= old.max_terms
            and receipt["steps"] >= spec.order + 1 + receipt["candidates"],
            "reported work cannot admit the domain and candidate count")
    return True


def _word(text, degree):
    try:
        return decode_word(text, degree)
    except WorkLimitExceeded as exc:
        raise ValueError("annihilator word or multiplier exceeds its algebraic width") from exc


def _verify(spec, row, divisor, budget):
    method = row["method"]
    word = _word(row["word"], spec.order - 1)
    if not spec.weight_a or not spec.weight_b:
        require(method == "empty_seed" and word == 1 and row["multiplier"] is None
                and row["candidates"] == 0, "invalid empty-block logical")
        multiplier = None
    else:
        degree = divisor.bit_length() - 1
        require(degree > 0 and word & 1 and row["candidates"].bit_length() < degree,
                "missing nonzero anchored word or inconsistent candidate count")
        multiplier = _word(row["multiplier"], degree - 1)
        require(multiplier & 1 and poly_mul(word, divisor, budget=budget)
                == (multiplier << spec.order) ^ multiplier, "annihilator polynomial identity failed")
        if method == "cofactor":
            require(multiplier == 1, "cofactor multiplier is not one")
        elif method == "period":
            require(word.bit_count() == 2 and not row["candidates"], "invalid period witness")
        elif method == "gray":
            # Invert the reported multiplier's Gray label, without enumerating the scan.
            require(1 < multiplier.bit_length() <= 64, "invalid binary Gray label width")
            gray, position = multiplier >> 1, 0
            while gray:
                budget.charge()
                position ^= gray
                gray >>= 1
            require(position <= row["candidates"], "word falls beyond the reported candidate scan")
        else:
            raise ValueError("unknown divisor-bound method")
    expected = facts(divisor, word, multiplier, method, row["target"])
    require(type(row["upper_bound"]) is int and all(row[k] == v for k, v in expected.items()),
            "bound fields differ from checked word or target")
    return expected


def check_divisor_bound(spec, receipt, *, target=None, limits=DivisorBoundLimits()):
    """Check a conditional upper bound. No classical minimum or search completeness is inferred."""
    out = report(spec, limits, inspect=True)
    budget = ArithmeticBudget(limits.max_steps)
    try:
        if not _header(spec, receipt, target, limits):
            return {**out, "status": "no_evidence", "reason": "no divisor witness supplied"}
        divisor = admit(spec, receipt["target"], limits, budget)
        proof = _verify(spec, receipt, divisor, budget)
        out.update(status="checked", target=receipt["target"], **proof)
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (ValueError, KeyError, TypeError) as exc:
        out.update(reason=str(exc))
    out["steps"] = budget.used
    return out
