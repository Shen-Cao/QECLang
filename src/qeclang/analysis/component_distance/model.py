"""Receipt fields and finite direct-sum parameter transport."""
from dataclasses import asdict, dataclass, field

from qeclang.constructions.cyclic_components import ComponentLimits
from ..binomial_distance import BinomialLimits
from ..cyclic_quotient.distance import CyclicDistanceLimits

SCHEMA = "qeclang.component_distance.v1"
CHILD_SCHEMA = "qeclang.component_child_evidence.v1"
INSPECTION_SCHEMA = "qeclang.component_distance_inspection.v1"
PARAMETERS = ("n", "k", "rank_x", "rank_z", "lower_bound", "upper_bound", "distance")


@dataclass(frozen=True, slots=True)
class ComponentDistanceLimits:
    """Separate policies for the sparse parent relation and the child solvers."""
    factor: ComponentLimits = field(default_factory=ComponentLimits)
    binomial: BinomialLimits = field(default_factory=BinomialLimits)
    orbit: CyclicDistanceLimits = field(default_factory=CyclicDistanceLimits)

    def __post_init__(self):
        if (not isinstance(self.factor, ComponentLimits) or not isinstance(self.binomial, BinomialLimits)
                or not isinstance(self.orbit, CyclicDistanceLimits)):
            raise TypeError("expected component, binomial and orbit policies")


def child_usage():
    return dict(binomial_steps=0, chart_steps=0, orbit=None)


def report(schema, limits):
    if not isinstance(limits, ComponentDistanceLimits):
        raise TypeError("expected ComponentDistanceLimits")
    usage = dict(factor_production_steps=0, factor_verification_steps=0, **child_usage(), verification=child_usage())
    return dict(schema=schema, status="invalid_record", reason=None, limits=asdict(limits), usage=usage,
                source=None, child=None, parent_order=None, child_order=None, copies=None, backend=None, evidence=None,
                **dict.fromkeys(PARAMETERS), d_x=None, d_z=None, child_claim=None, factor_certificate=None,
                child_evidence=None)


def bind_factor(out, relation):
    out.update(source=relation.source, child=relation.child_fingerprint, copies=relation.copies,
               parent_order=relation.parent_order, child_order=relation.child_order, n=2*relation.parent_order,
               evidence="factor_only", factor_certificate=relation.certificate())


def claim(order, rank_x, rank_z, lower=None, upper=None):
    n = 2*order
    k = n-rank_x-rank_z
    if k and not (1 <= lower <= upper <= n):
        raise ValueError("inconsistent finite component distance interval")
    if not k and (lower is not None or upper is not None):
        raise ValueError("zero logical dimension cannot carry a finite distance")
    return dict(n=n, rank_x=rank_x, rank_z=rank_z, k=k, lower_bound=lower, upper_bound=upper,
                distance=lower if lower == upper else None)


def bind_claim(out, relation, child):
    out.update(child_claim=child, k=relation.copies*child["k"], rank_x=relation.copies*child["rank_x"],
               rank_z=relation.copies*child["rank_z"], lower_bound=child["lower_bound"], upper_bound=child["upper_bound"],
               distance=child["distance"], d_x=child["distance"], d_z=child["distance"])
    if not child["k"]:
        out.update(status="no_logicals", evidence="no_logicals", reason=None)
    elif child["distance"] is not None:
        out.update(status="exact", evidence="finite_interval", reason=None)
    else:
        out.update(status="bounded", evidence="finite_interval", reason="component distance bounds have not met")


def same(a, b):
    """Compare the fixed, small claim envelope with exact scalar types."""
    if type(a) is not type(b):
        return False
    if type(b) is dict:
        return len(a) == len(b) and all(k in a and same(a[k], v) for k, v in b.items())
    return a == b
