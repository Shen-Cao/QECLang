"""Exact bounded common-unit/independent-shift orbits of scalar cyclic seeds.

The action is A'(x)=x^a A(x^u), B'(x)=x^b B(x^u), with gcd(u,L)=1.
It preserves fixed X/Z sectors of the shared lifted product. Canonical keys
classify this construction orbit, not general CSS or Clifford equivalence.
"""
from dataclasses import asdict, dataclass
from math import gcd

from .lifted import LiftedProduct
from .records import digest, fingerprint

SCOPE = "positive_binary_scalar_cyclic_common_unit_independent_shifts"


@dataclass(frozen=True)
class AffineLimits:
    max_order: int = 100_000
    max_terms: int = 10_000
    max_steps: int = 1_000_000
    max_bits: int = 8_000_000

    def __post_init__(self):
        if any(type(value) is not int or value < 0 for value in vars(self).values()):
            raise ValueError("affine limits must be nonnegative integers")


class _Refused(Exception):
    pass


class _Unsupported(Exception):
    pass


class _Work:
    def __init__(self, limits):
        self.limits, self.steps, self.units = limits, 0, 0

    def charge(self, units=1):
        if self.steps + units > self.limits.max_steps:
            raise _Refused("affine arithmetic/comparison work exceeds max_steps")
        self.steps += units


def _admit(lifts, limits):
    if not isinstance(limits, AffineLimits):
        raise TypeError("limits must be AffineLimits")
    terms, width, orders = 0, 1, []
    for lift in lifts:
        if not isinstance(lift, LiftedProduct):
            raise TypeError("cyclic affine analysis requires LiftedProduct inputs")
        if lift.a.shape != (1, 1) or lift.b.shape != (1, 1) or len(lift.a.orders) != 1:
            raise _Unsupported("only scalar 1x1 seeds over one cyclic factor are supported")
        order = lift.a.orders[0]
        if order > limits.max_order:
            raise _Refused("cyclic order exceeds max_order")
        orders.append(order)
        terms += len(lift.a.rows[0][0].terms) + len(lift.b.rows[0][0].terms)
        if terms > limits.max_terms:
            raise _Refused("combined input supports exceed max_terms")
        width = max(width, order.bit_length())
    # Raw/mapped/gap/normal-form/best support buffers plus modular temporaries.
    if (12 * terms + 16) * width > limits.max_bits:
        raise _Refused("affine support workspace exceeds max_bits")
    return tuple(orders)


def _supports(lift, work):
    result = []
    for matrix in (lift.a, lift.b):
        terms = matrix.rows[0][0].terms
        work.charge(len(terms))
        result.append(tuple(term[0] for term in terms))
    return tuple(result)


def _minimal_rotation(values, work):
    """Two-candidate linear cyclic comparison; ties select the least index."""
    size = len(values)
    first, second, offset = 0, 1, 0
    while first < size and second < size and offset < size:
        work.charge()
        left, right = values[(first + offset) % size], values[(second + offset) % size]
        if left == right:
            offset += 1
        elif left > right:
            first += offset + 1
            if first <= second:
                first = second + 1
            offset = 0
        else:
            second += offset + 1
            if second <= first:
                second = first + 1
            offset = 0
    return min(first, second)


def _translation_form(support, unit, order, work):
    size = len(support)
    if not size:
        return (), 0
    work.charge(size)
    values = [(unit * exponent) % order for exponent in support]
    work.charge(size * max(1, size.bit_length()))
    values.sort()
    work.charge(size)
    gaps = [values[i + 1] - values[i] for i in range(size - 1)]
    gaps.append(values[0] + order - values[-1])
    start = _minimal_rotation(gaps, work)
    work.charge(size + 1)
    normalized, position = [0], 0
    for offset in range(size - 1):
        position += gaps[(start + offset) % size]
        normalized.append(position)
    return tuple(normalized), (-values[start]) % order


def _canonical(lift, order, work):
    supports = _supports(lift, work)
    if all(len(support) in (0, 1, order) for support in supports):
        work.charge()
        unit, normalized, shifts = 1 % order, [], []
        for support in supports:
            if not support:
                normalized.append(())
                shifts.append(0)
            elif len(support) == 1:
                work.charge(2)
                normalized.append((0,))
                shifts.append((-unit * support[0]) % order)
            else:
                work.charge(order)
                normalized.append(tuple(range(order)))
                shifts.append(0)
        work.units += 1
        return tuple(normalized), {"unit": unit, "shift_a": shifts[0], "shift_b": shifts[1]}, True
    best = action = None
    for unit in range(order):
        # Nonunits are charged too; no unaccounted scan of a large residue range.
        work.charge(max(1, order.bit_length()))
        if gcd(unit, order) != 1:
            continue
        a, shift_a = _translation_form(supports[0], unit, order, work)
        b, shift_b = _translation_form(supports[1], unit, order, work)
        work.charge(len(a) + len(b) + 1)
        candidate = (a, b)
        work.units += 1
        if best is None or candidate < best:
            best, action = candidate, {"unit": unit, "shift_a": shift_a, "shift_b": shift_b}
    if best is None:
        raise ArithmeticError("positive cyclic order has no unit action")
    return best, action, False


def _normal_payload(normal):
    return {"a": list(normal[0]), "b": list(normal[1])}


def _key(order, normal):
    return digest({"schema": "qeclang.cyclic_affine.orbit.v1", "scope": SCOPE,
                   "field": "GF(2)", "order": order, **_normal_payload(normal)})


def _action(action, order, work):
    if (type(action) is not dict or len(action) != 3 or any(type(key) is not str for key in action)
            or set(action) != {"unit", "shift_a", "shift_b"}):
        raise ValueError("affine action requires unit, shift_a, shift_b")
    if any(type(value) is not int or not 0 <= value < order for value in action.values()):
        raise ValueError("affine action values must be canonical integer residues")
    work.charge(max(1, order.bit_length()))
    if gcd(action["unit"], order) != 1:
        raise ValueError("affine multiplier is not a unit of the cyclic group")


def _check_supports(source, target, action, order, work):
    _action(action, order, work)
    old, new = _supports(source, work), _supports(target, work)
    for support, expected, shift in zip(old, new, (action["shift_a"], action["shift_b"])):
        work.charge(len(support) + len(expected) + 1)
        if {(action["unit"] * exponent + shift) % order for exponent in support} != set(expected):
            return False
    return True


def _inverse(unit, order, work):
    coefficient, following, remainder, next_remainder = 0, 1, order, unit
    while next_remainder:
        work.charge()
        quotient = remainder // next_remainder
        coefficient, following = following, coefficient - quotient * following
        remainder, next_remainder = next_remainder, remainder - quotient * next_remainder
    if remainder != 1:
        raise ArithmeticError("canonical action multiplier is not invertible")
    work.charge()
    return coefficient % order


def canonical_cyclic(lift, *, limits=AffineLimits()):
    """Return an exact orbit representative only after the common-unit scan finishes.

    Gaps normalize translations in linear work after sorting each transformed
    support. Shared-unit candidates are compared as actual ordered A/B tuples.
    L=1 uses residue unit0; empty supports use shift0. Equal normal forms retain
    the least unit, and equal gap rotations retain the least transformed anchor.
    If both supports are empty/singleton/full, their translation normal forms
    are unit-independent and a charged least-unit shortcut replaces the scan.
    Limits precede allocation; hashing is bookkeeping outside the step proxy.
    """
    work = _Work(limits)
    result = {"schema": "qeclang.cyclic_affine.canonical.v1", "scope": SCOPE, "source": None,
              "order": None, "canonical_supports": None, "canonical_key": None, "action": None,
              "status": "unresolved", "steps": 0, "units_examined": 0, "reason": None, "limits": asdict(limits)}
    try:
        order, = _admit((lift,), limits)
        result.update(source=fingerprint(lift), order=order)
        normal, action, shortcut = _canonical(lift, order, work)
        result.update(status="canonical", canonical_supports=_normal_payload(normal),
                      canonical_key=_key(order, normal), action=action,
                      reason="unit_independent_supports" if shortcut else None)
    except (_Refused, _Unsupported) as error:
        result.update(status="unsupported" if isinstance(error, _Unsupported) else "unresolved", reason=str(error))
    result.update(steps=work.steps, units_examined=work.units)
    return result


def check_cyclic_action(source, target, action, *, limits=AffineLimits()):
    """Directly check supplied support action; never discover or canonicalize it."""
    work = _Work(limits)
    result = {"schema": "qeclang.cyclic_affine.action_check.v1", "scope": SCOPE, "source": None,
              "target": None, "order": None, "action": None, "status": "invalid_action",
              "steps": 0, "reason": None, "limits": asdict(limits)}
    try:
        left, right = _admit((source, target), limits)
        result.update(source=fingerprint(source), target=fingerprint(target))
        if left != right:
            raise ValueError("affine action requires the same cyclic order")
        result["order"] = left
        if not _check_supports(source, target, action, left, work):
            raise ValueError("affine action does not reproduce both target supports")
        result.update(status="verified", action=dict(action))
    except (_Refused, _Unsupported) as error:
        result.update(status="unsupported" if isinstance(error, _Unsupported) else "unresolved", reason=str(error))
    except ValueError as error:
        result["reason"] = str(error)
    result["steps"] = work.steps
    return result


def compare_cyclic(source, target, *, limits=AffineLimits()):
    """Compare complete orbit tuples and directly verify any discovered action.

    One arithmetic budget is shared across both normal forms and final checking.
    Refusal withholds all canonical keys/forms and positive action evidence.
    Different orders or sector-specific support sizes separate the orbits
    without a unit scan.
    """
    work = _Work(limits)
    result = {"schema": "qeclang.cyclic_affine.comparison.v1", "scope": SCOPE, "source": None,
              "target": None, "order": None, "action": None, "source_canonical": None,
              "target_canonical": None, "source_key": None, "target_key": None, "status": "unresolved",
              "steps": 0, "source_steps": 0, "target_steps": 0, "reason": None, "limits": asdict(limits)}
    try:
        left, right = _admit((source, target), limits)
        result.update(source=fingerprint(source), target=fingerprint(target))
        if left != right:
            result.update(status="different_orbits", reason="cyclic_order_mismatch")
        elif any(len(old.rows[0][0].terms) != len(new.rows[0][0].terms)
                 for old, new in ((source.a, target.a), (source.b, target.b))):
            result.update(order=left, status="different_orbits", reason="support_size_mismatch")
        else:
            result["order"] = left
            start = work.steps
            try:
                sn, sa, _ = _canonical(source, left, work)
            finally:
                result["source_steps"] = work.steps - start
            start = work.steps
            try:
                tn, ta, _ = _canonical(target, right, work)
            finally:
                result["target_steps"] = work.steps - start
            work.charge(sum(map(len, sn)) + sum(map(len, tn)) + 1)
            action = None
            if sn == tn:
                inverse = _inverse(ta["unit"], left, work)
                work.charge(3)
                action = {"unit": inverse * sa["unit"] % left,
                          "shift_a": inverse * (sa["shift_a"] - ta["shift_a"]) % left,
                          "shift_b": inverse * (sa["shift_b"] - ta["shift_b"]) % left}
                if not _check_supports(source, target, action, left, work):
                    raise ArithmeticError("canonical equality did not yield the checked affine action")
            result.update(status="matched" if sn == tn else "different_orbits", action=action,
                          source_canonical=_normal_payload(sn), target_canonical=_normal_payload(tn),
                          source_key=_key(left, sn), target_key=_key(right, tn))
    except (_Refused, _Unsupported) as error:
        result.update(status="unsupported" if isinstance(error, _Unsupported) else "unresolved", reason=str(error))
    result["steps"] = work.steps
    return result


__all__ = ["AffineLimits", "SCOPE", "canonical_cyclic", "compare_cyclic", "check_cyclic_action"]
