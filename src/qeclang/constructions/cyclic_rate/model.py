"""Bounded fixed-weight cyclic support populations by logical dimension."""
from dataclasses import asdict, dataclass, fields

from qeclang.algebra.polynomial import WorkLimitExceeded

SPEC = "qeclang.cyclic_rate_spec.v1"
SCHEMA = "qeclang.cyclic_rate_census.v1"
INSPECTION = "qeclang.cyclic_rate_inspection.v1"
FACTS = ("supports_examined", "products", "total_pairs", "anchored_pairs",
         "eligible_pairs", "eligible_anchored_pairs", "seed_a", "seed_b", "classes",
         "histogram", "domains")


@dataclass(frozen=True, slots=True)
class CyclicRateSpec:
    order: int
    weight_a: int
    weight_b: int
    min_k: int = 1

    def __post_init__(self):
        if type(self.order) is not int or not 1 <= self.order < 2**63:
            raise ValueError("expected a positive bounded cyclic order")
        for weight in (self.weight_a, self.weight_b):
            if type(weight) is not int or not 0 <= weight <= self.order:
                raise ValueError("seed weights must lie between zero and the order")
        if type(self.min_k) is not int or not 0 <= self.min_k <= 2*self.order:
            raise ValueError("min_k must be between zero and the physical width")

    def to_dict(self):
        return dict(schema=SPEC, **asdict(self))

    @classmethod
    def from_dict(cls, data):
        if (type(data) is not dict or set(data) != {"schema", "order", "weight_a", "weight_b", "min_k"}
                or data["schema"] != SPEC):
            raise ValueError("invalid cyclic rate specification")
        return cls(data["order"], data["weight_a"], data["weight_b"], data["min_k"])


@dataclass(frozen=True, slots=True)
class RateLimits:
    """Bound single-support enumeration, gcd tables and polynomial work separately."""
    max_order: int = 512
    max_terms: int = 128
    max_supports: int = 1_000_000
    max_groups: int = 4096
    max_products: int = 1_000_000
    max_bits: int = 128_000_000
    max_steps: int = 100_000_000

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{field.name} must be a nonnegative bounded integer")


def _population(order, weight, remaining, budget):
    # Remove the fixed site at zero. The zero word contributes once.
    n, k = order-1, max(0, weight-1)
    total = 1
    for i in range(1, min(k, n-k)+1):
        budget.charge()
        total = total * (n-i+1) // i
        if total > remaining:
            raise WorkLimitExceeded("anchored census exceeds max_supports")
    if total > remaining:
        raise WorkLimitExceeded("anchored census exceeds max_supports")
    return total


def histogram_bits(spec, limits):
    """Reserve polynomial keys and counters for the three distinct-gcd maps."""
    groups = min(limits.max_groups, limits.max_supports)
    pairs = min(limits.max_groups, limits.max_products, groups*groups)
    width = spec.order + 1
    count_bits = 2 * (limits.max_supports.bit_length() + spec.order.bit_length() + 1)
    return 2*width + (2*groups + pairs)*(width + count_bits)


def admit(spec, budget, limits):
    if not isinstance(spec, CyclicRateSpec) or not isinstance(limits, RateLimits):
        raise TypeError("expected CyclicRateSpec and RateLimits")
    if spec.order > limits.max_order or max(spec.weight_a, spec.weight_b) > limits.max_terms:
        raise WorkLimitExceeded("cyclic order or seed weight exceeds limits")
    if histogram_bits(spec, limits) > limits.max_bits or limits.max_groups < 1:
        raise WorkLimitExceeded("cyclic polynomial space exceeds max_bits or max_groups")
    budget.charge(spec.order + 1)
    counts = {}
    for weight in dict.fromkeys((spec.weight_a, spec.weight_b)):
        count = _population(spec.order, weight, limits.max_supports - sum(counts.values()), budget)
        budget.charge(count * (weight + 1))
        counts[weight] = count
    return counts


def check_groups(left, right, budget, limits):
    if max(len(left), len(right)) > limits.max_groups:
        raise WorkLimitExceeded("seed histogram exceeds max_groups")
    pairs = len(left)*len(right)
    if pairs > limits.max_products:
        raise WorkLimitExceeded("seed gcd combinations exceed max_products")
    budget.charge(pairs)


def report(spec, limits, *, inspection=False):
    if not isinstance(spec, CyclicRateSpec) or not isinstance(limits, RateLimits):
        raise TypeError("expected CyclicRateSpec and RateLimits")
    return dict(schema=INSPECTION if inspection else SCHEMA, spec=spec.to_dict(),
                status="invalid_record", reason=None, limits=asdict(limits), steps=0,
                **dict.fromkeys(FACTS))
