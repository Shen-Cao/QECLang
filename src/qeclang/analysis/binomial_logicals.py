"""Sparse physical representatives on the primal and dual grids of a binomial lift."""
from copy import deepcopy
from dataclasses import asdict, dataclass

from qeclang.algebra.polynomial import WorkLimitExceeded
from .binomial_distance import BinomialLimits, _Work, check_binomial_distance
from .binomial_geometry import manhattan, optimal_conjugate, shortest_winding
from .binomial_product_paths import product_geometry, product_walk

SCHEMA = "qeclang.binomial_logical_certificate.v1"
PRODUCT_SCHEMA = "qeclang.abelian_binomial_logical_certificate.v1"


@dataclass(frozen=True)
class BinomialLogicalLimits:
    """Joint limits for one primary and its opposite-sector conjugate.

    Arithmetic uses the distance-reader steps and three fixed groups for source
    coordinates, shortest winding selection, and conjugate minimization.
    max_path_steps counts edge visits and max_support_indices counts output
    labels. A product of r factors charges r coordinate units per physical edge.
    Product setup also charges the source-coordinate scan, prefix congruence
    updates, Euclidean divisions and one mixed-radix group per factor. The
    single-factor walk uses no product coordinate units. Each path is
    preflighted at its exact minimum weight. Sorting,
    hashing, Python object overhead and integer bit cost are outside these counts.
    """
    max_integer_bits: int = 4096
    max_steps: int = 100_000
    max_path_steps: int = 100_000
    max_support_indices: int = 100_000
    max_factors: int = 16
    max_coordinate_steps: int = 1_000_000

    def __post_init__(self):
        BinomialLimits(max_integer_bits=self.max_integer_bits, max_steps=self.max_steps, max_factors=self.max_factors)
        for name in ("max_path_steps", "max_support_indices", "max_coordinate_steps"):
            if type(getattr(self, name)) is not int or not 0 <= getattr(self, name) < 2**63:
                raise ValueError(f"{name} must be a nonnegative bounded integer")


def _walk(order, axes, component, winding):
    """Walk horizontal then vertical; axes give step, positive edge offset, and block start."""
    r, sites = component, set()
    for amount, (step, offset, block) in zip(winding, axes):
        if amount < 0:
            offset -= step
            step = -step
        for _ in range(abs(amount)):
            site = block + (r+offset) % order
            if site in sites:
                raise ArithmeticError("a minimum physical path repeated an edge")
            sites.add(site)
            r = (r+step) % order
    if r != component:
        raise ArithmeticError("a certified period did not close its physical path")
    return sorted(sites)


def _refusal(needed, limits, arity):
    if needed > limits.max_path_steps:
        return "physical walk exceeds max_path_steps"
    if needed > limits.max_support_indices:
        return "physical support exceeds max_support_indices"
    if arity > 1 and needed > limits.max_coordinate_steps // arity:
        return "product-group walk exceeds max_coordinate_steps"
    return None


def _cyclic_geometry(lift, component):
    a0, a1 = sorted(t[0] for t in lift.a.rows[0][0].terms)
    b0, b1 = sorted(t[0] for t in lift.b.rows[0][0].terms)
    p, q = a1-a0, b1-b0
    order, = lift.a.orders
    primal = ((p, a1, 0), (q, -b0, order))
    dual = ((p, p-b0, order), (q, q+a1, 0))
    return component, primal, dual


def certify_binomial_logical(lift, distance_certificate, *, sector, component=0, limits=BinomialLogicalLimits()):
    """Return a minimum X or Z support and, when admitted, a minimum conjugate.

    Global site indices use the original VV then CC ordering. The component
    ID indexes lexicographically ordered coset anchors. Dual walks use the
    lower-left vertex to coordinate their face, so both walks lie on the
    same torus. An operator-only record retains the conjugate winding and
    minimum weight while omitting its physical site list.
    """
    if not isinstance(limits, BinomialLogicalLimits):
        raise TypeError("expected BinomialLogicalLimits")
    if sector not in ("x", "z") or type(component) is not int or component < 0:
        raise ValueError("expected sector x or z and a nonnegative integer component")
    arithmetic = BinomialLimits(max_integer_bits=limits.max_integer_bits, max_steps=limits.max_steps,
                                max_factors=limits.max_factors)
    review = check_binomial_distance(lift, distance_certificate, limits=arithmetic)
    out = {"schema": "qeclang.binomial_logical_producer.v1", "status": review["status"],
           "source": review["source"], "certificate": None, "reason": review["reason"],
           "steps": review["steps"], "path_steps": 0, "support_indices": 0, "coordinate_steps": 0,
           "limits": asdict(limits)}
    if review["status"] != "checked":
        return out
    if component >= review["k"]//2:
        raise ValueError("component must be smaller than the number of connected tori")
    # Admit all three constant-size arithmetic groups before either physical walk.
    if limits.max_steps - out["steps"] < 3:
        out.update(status="budget_exhausted", reason="physical logical preparation exceeds max_steps")
        return out
    orders = lift.a.orders
    arity = len(orders)
    basis = distance_certificate["basis"]
    w = shortest_winding(basis)
    t = optimal_conjugate(basis, w)
    distance, conjugate_weight = manhattan(w), manhattan(t)
    out["steps"] += 3
    if distance != review["distance"]:
        raise ArithmeticError("selected winding disagrees with the certified distance")
    refusal = _refusal(distance, limits, arity)
    if refusal:
        out.update(status="budget_exhausted", reason=refusal)
        return out
    pair_refusal = _refusal(distance+conjugate_weight, limits, arity)
    if arity == 1:
        schema, walk, group = SCHEMA, _walk, orders[0]
        anchor, primal, dual = _cyclic_geometry(lift, component)
    else:
        schema, walk, group = PRODUCT_SCHEMA, product_walk, orders
        work = _Work(arithmetic)
        work.steps = out["steps"]
        try:
            anchor, primal, dual = product_geometry(lift, component, review, work)
        except WorkLimitExceeded as error:
            out.update(status="budget_exhausted", reason=str(error), steps=work.steps)
            return out
        out["steps"] = work.steps
    primary_axes, conjugate_axes = (primal, dual) if sector == "z" else (dual, primal)
    primary = walk(group, primary_axes, anchor, w)
    companion = None if pair_refusal else walk(group, conjugate_axes, anchor, t)
    certificate = {"schema": schema, "source": review["source"], "distance_certificate": deepcopy(distance_certificate),
                   "sector": sector, "component": component, "winding": list(w), "conjugate_winding": list(t),
                   "distance": distance, "conjugate_weight": conjugate_weight, "operator": primary, "dual": companion}
    emitted = len(primary) + (len(companion) if companion is not None else 0)
    if arity > 1:
        certificate["operator_offset"] = [0, 0]
        out["coordinate_steps"] = arity*emitted
    out.update(status="operator_only" if pair_refusal else "paired", reason=pair_refusal, certificate=certificate,
               path_steps=emitted, support_indices=emitted)
    return out


__all__ = ["BinomialLogicalLimits", "certify_binomial_logical"]
