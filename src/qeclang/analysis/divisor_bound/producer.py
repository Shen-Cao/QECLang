"""Construct short nonzero words in the annihilator of the required divisor."""
from qeclang.algebra.binary import set_bits
from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded, poly_divmod
from .model import DivisorBoundLimits, admit, facts, report


def _finished(weight, target):
    return weight <= 2 or (target is not None and weight < target)


def _search(spec, divisor, out, limits, budget):
    target = out["target"]
    if not spec.weight_a or not spec.weight_b:
        out.update(status="bounded", **facts(divisor, 1, None, "empty_seed", target))
        return
    if divisor == 1:
        out.update(status="unavailable", reason="no forced nonconstant common factor")
        return

    modulus = (1 << spec.order) | 1
    base, remainder = poly_divmod(modulus, divisor, budget=budget)
    if remainder:
        raise ArithmeticError("forced common divisor does not divide the cyclic modulus")
    out.update(status="bounded", **facts(divisor, base, 1, "cofactor", target))
    # For D = 1+x^d with d dividing L, distinct shifts of the cofactor
    # by sites 0 through d-1 have disjoint supports. No XOR improves it.
    if _finished(out["upper_bound"], target) or divisor.bit_count() == 2:
        return

    # A weight-two annihilator is equivalent to a proper shift fixing D.
    # Since D has constant coefficient one, only its other sites can be shifts.
    mask = (1 << spec.order) - 1
    for p in set_bits(divisor ^ 1):
        budget.charge()
        rotated = ((divisor << p) & mask) | (divisor >> (spec.order-p))
        if rotated == divisor:
            word = 1 | (1 << p)
            multiplier, remainder = poly_divmod(word, base, budget=budget)
            if remainder:
                raise ArithmeticError("period word outside the annihilator ideal")
            out.update(facts(divisor, word, multiplier, "period", target))
            return

    # Rotate any nonzero word to make its constant coefficient one.
    # The cofactor has constant coefficient one, so only odd multipliers matter.
    degree = divisor.bit_length() - 1
    word = base
    while out["candidates"] < limits.max_candidates:
        index = out["candidates"] + 1
        if index.bit_length() >= degree:
            return
        budget.charge()
        word ^= base << (index & -index).bit_length()
        out["candidates"] = index
        if word.bit_count() < out["upper_bound"]:
            multiplier = 1 | ((index ^ (index >> 1)) << 1)
            out.update(facts(divisor, word, multiplier, "gray", target))
            if _finished(out["upper_bound"], target):
                return
    if (out["candidates"] + 1).bit_length() < degree:
        out["reason"] = "additional words exceed max_candidates"


def certify_divisor_bound(spec, *, target=None, limits=DivisorBoundLimits()):
    """Bound d for every member with k>0, without establishing existence.

    target asks whether d >= target can be excluded. A truncated scan still
    supplies a bound if at least the initial cofactor has been established.
    """
    out = report(spec, limits)
    budget = ArithmeticBudget(limits.max_steps)
    try:
        divisor = admit(spec, target, limits, budget)
        out["target"] = target
        _search(spec, divisor, out, limits, budget)
    except WorkLimitExceeded as exc:
        if out["status"] != "bounded":
            out["status"] = "budget_exhausted"
        out["reason"] = str(exc)
    except ValueError as exc:
        out["reason"] = str(exc)
    out["steps"] = budget.used
    return out
