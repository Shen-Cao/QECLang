"""Factor scalar cyclic lifts and check the generator translation identities."""

from dataclasses import asdict

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.constructions.lifted import LiftedProduct
from qeclang.constructions.records import fingerprint
from .model import ComponentLimits, UnsupportedComponents, integer, validate_wire
from .relation import ComponentRelation, _ADMITTED, child_lift


def _gcd(left, right, work):
    while right:
        work.charge()
        left, right = right, left % right
    return left


def _support_cost(terms):
    """Charge linear visits and a sorting proxy before canonical serialization."""
    return terms * (1 + max(1, terms.bit_length()))


def _source(lift, limits, work):
    if not isinstance(lift, LiftedProduct) or not isinstance(limits, ComponentLimits):
        raise TypeError("expected a LiftedProduct and ComponentLimits")
    if lift.a.shape != (1, 1) or lift.b.shape != (1, 1) or len(lift.a.orders) != 1:
        raise UnsupportedComponents(
            "component inflation requires two scalar seeds over one cyclic factor"
        )
    (order,) = lift.a.orders
    if order.bit_length() + 1 > limits.max_integer_bits:
        raise WorkLimitExceeded("parent physical length exceeds max_integer_bits")
    supports = (lift.a.rows[0][0].terms, lift.b.rows[0][0].terms)
    if sum(map(len, supports)) > limits.max_terms:
        raise WorkLimitExceeded("parent supports exceed max_terms")
    work.charge(1 + sum(_support_cost(len(row)) for row in supports))
    raw = []
    for terms in supports:
        for point in terms:
            if len(point) != 1:
                raise ValueError("expected a single cyclic coordinate")
            integer(point[0], limits.max_integer_bits, "source exponent")
            if point[0] >= order:
                raise ValueError("source exponent exceeds its cyclic order")
        raw.append(tuple(sorted(point[0] for point in terms)))
    return order, raw[0], raw[1], fingerprint(lift)


def _child_fingerprint(order, a, b, work):
    work.charge(1 + _support_cost(len(a)) + _support_cost(len(b)))
    return fingerprint(child_lift(order, a, b))


def _origins(a, b):
    return a[0] if a else 0, b[0] if b else 0


def _produce(lift, limits, work):
    L, a, b, source = _source(lift, limits, work)
    a0, b0 = _origins(a, b)
    copies = L
    for origin, support in ((a0, a), (b0, b)):
        for exponent in support:
            work.charge()
            if copies != 1:
                copies = _gcd(copies, exponent - origin, work)
    work.charge(1 + len(a) + len(b))
    order = L // copies
    left = tuple((i - a0) // copies for i in a)
    right = tuple((i - b0) // copies for i in b)
    child = _child_fingerprint(order, left, right, work)
    return ComponentRelation(
        _ADMITTED, source, child, L, order, copies, a0, b0, left, right, limits.max_map_indices
    )


def _admit(lift, record, limits, work):
    L, a, b, source = _source(lift, limits, work)
    record = validate_wire(record, limits, work)
    T, copies = record["child_order"], record["copies"]
    if source != record["source"] or L != record["parent_order"]:
        raise ValueError("factorization does not bind this parent or its cyclic orders")
    a0, b0 = _origins(a, b)
    if (a0, b0) != (record["origin_a"], record["origin_b"]):
        raise ValueError("factorization uses different seed origins")
    left, right = record["a_support"], record["b_support"]
    common = T
    for original, normalized, origin in ((a, left, a0), (b, right, b0)):
        if len(original) != len(normalized):
            raise ValueError("child support cardinality differs from its parent")
        for exponent, term in zip(original, normalized):
            work.charge()
            if exponent != origin + copies * term:
                raise ValueError("child support does not reproduce the source exponents")
            if common != 1:
                common = _gcd(common, term, work)
    if common != 1:
        raise ValueError("the child seed differences still share a factor with its order")
    child = _child_fingerprint(T, left, right, work)
    if child != record["child"]:
        raise ValueError("child construction fingerprint disagrees with its supports")
    return ComponentRelation(
        _ADMITTED, source, child, L, T, copies, a0, b0, left, right, limits.max_map_indices
    )


class _Shared:
    """Charge each admitted work group against both the local and caller ledgers."""

    def __init__(self, maximum, outer):
        self.local, self.outer = ArithmeticBudget(maximum), outer

    def charge(self, count=1):
        if count > self.local.max_steps - self.local.used:
            raise WorkLimitExceeded("component checks exceed max_steps")
        self.outer.charge(count)
        self.local.charge(count)


def admit_cyclic_components(lift, certificate, *, limits=ComponentLimits(), budget=None):
    """Return a checked mapping; optionally charge an additional shared budget."""
    if not isinstance(limits, ComponentLimits):
        raise TypeError("expected ComponentLimits")
    work = (
        ArithmeticBudget(limits.max_steps) if budget is None else _Shared(limits.max_steps, budget)
    )
    return _admit(lift, certificate, limits, work)


def _report(schema, limits):
    if not isinstance(limits, ComponentLimits):
        raise TypeError("expected ComponentLimits")
    return {
        "schema": schema,
        "source": None,
        "child": None,
        "parent_order": None,
        "child_order": None,
        "copies": None,
        "origin_a": None,
        "origin_b": None,
        "steps": 0,
        "limits": asdict(limits),
        "reason": None,
    }


def _facts(relation):
    return {
        "source": relation.source,
        "child": relation.child_fingerprint,
        "parent_order": relation.parent_order,
        "child_order": relation.child_order,
        "copies": relation.copies,
        "origin_a": relation.origin_a,
        "origin_b": relation.origin_b,
    }


def factor_cyclic_components(lift, *, limits=ComponentLimits()):
    """Produce the maximal common-difference cyclic split, including a one-copy normalization."""
    out = {**_report("qeclang.cyclic_component_factorization.v1", limits), "certificate": None}
    work = ArithmeticBudget(limits.max_steps)
    try:
        relation = _produce(lift, limits, work)
        out.update(status="factored", certificate=relation.certificate(), **_facts(relation))
    except UnsupportedComponents as exc:
        out.update(status="unsupported", reason=str(exc))
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    out["steps"] = work.used
    return out


def check_cyclic_components(lift, certificate, *, limits=ComponentLimits()):
    """Check original/child support equality, both identities and maximality from the child."""
    out = _report("qeclang.cyclic_component_inspection.v1", limits)
    work = ArithmeticBudget(limits.max_steps)
    try:
        relation = _admit(lift, certificate, limits, work)
        out.update(status="checked", **_facts(relation))
    except UnsupportedComponents as exc:
        out.update(status="unsupported", reason=str(exc))
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except ValueError as exc:
        out.update(status="invalid_record", reason=str(exc))
    out["steps"] = work.used
    return out
