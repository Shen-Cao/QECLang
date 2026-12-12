"""Definitions for screening fixed-weight cyclic populations by a distance target."""
from dataclasses import asdict, dataclass, field

from qeclang.algebra.polynomial import poly_mod
from qeclang.analysis.divisor_bound import DivisorBoundLimits
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.constructions.cyclic_rate import CyclicRateSpec, RateLimits
from qeclang.workflow.json_input import JSONLimits

SCHEMA = "qeclang.cyclic_rate_screen.v1"
INSPECTION = "qeclang.cyclic_rate_screen_inspection.v1"
FACTS = ("verdict", "upper_bound", "positive_anchored_pairs", "positive_pairs",
         "remaining_anchored_pairs", "remaining_pairs")


@dataclass(frozen=True, slots=True)
class RateScreenLimits:
    """Separate census, action, common-word and class intersection budgets."""
    rate: RateLimits = field(default_factory=RateLimits)
    bound: DivisorBoundLimits = field(default_factory=lambda: DivisorBoundLimits(max_steps=2_000_000))
    max_action_steps: int = 10_000_000
    max_class_steps: int = 5_000_000
    wire: JSONLimits = field(default_factory=lambda: JSONLimits(
        max_bytes=32_000_000, max_payload_items=8_000_000, max_integer_bits=4096))

    def __post_init__(self):
        if (not isinstance(self.rate, RateLimits) or not isinstance(self.bound, DivisorBoundLimits)
                or not isinstance(self.wire, JSONLimits)):
            raise TypeError("invalid rate screen policies")
        for value in (self.max_action_steps, self.max_class_steps):
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError("rate screen steps must be bounded nonnegative integers")


def report(spec, limits, *, inspect=False):
    if not isinstance(spec, CyclicRateSpec) or not isinstance(limits, RateScreenLimits):
        raise TypeError("expected CyclicRateSpec and RateScreenLimits")
    usage = dict(census_steps=0, action_steps=0, bound_steps=0, candidates=0, class_steps=0)
    out = dict(schema=INSPECTION if inspect else SCHEMA, spec=spec.to_dict(), status="invalid_record",
               reason=None, target=None, groups=[], usage=usage, limits=asdict(limits), **dict.fromkeys(FACTS))
    if not inspect:
        out.update(census=None, census_origin=None)
    return out


def validate_target(target):
    if type(target) is not int or not 1 <= target < 2**63:
        raise ValueError("target distance must be a positive bounded integer")


def representative(spec, domains, maps):
    mask = int(domains[maps[0][0]]["divisor"], 16)
    return CyclicDivisorSpec(spec.order, mask, spec.weight_a, spec.weight_b)


def group_fields(domain, maps, upper, target):
    return dict(representative=domain.to_dict(), maps=maps, upper_bound=upper,
                verdict="ruled_out" if upper < target else "unresolved")


def class_ceilings(spec, census, groups, budget):
    """Apply every relevant ceiling to an exact gcd class, counting that class once."""
    constraints = [(int(census["domains"][i]["divisor"], 16), group["upper_bound"])
                   for group in groups for i, _, _ in group["maps"]]
    for row in census["classes"]:
        budget.charge()
        if not row["k"] or row["k"] < spec.min_k:
            continue
        g = int(row["gcd"], 16)
        best = None
        for d, upper in constraints:
            budget.charge()
            if (best is None or upper < best) and not poly_mod(g, d, budget=budget):
                best = upper
        if best is None:
            raise ValueError("a positive eligible class has no covering domain")
        yield row, best


def summarize(spec, census, groups, target, budget):
    positive = anchored = remaining = remaining_anchored = 0
    maximum = None
    for row, upper in class_ceilings(spec, census, groups, budget):
        positive += row["total"]
        anchored += row["anchored"]
        maximum = upper if maximum is None else max(upper, maximum)
        if upper >= target:
            remaining += row["total"]
            remaining_anchored += row["anchored"]
    verdict = "empty" if not positive else "unresolved" if remaining else "ruled_out"
    return dict(verdict=verdict, upper_bound=maximum, positive_anchored_pairs=anchored,
                positive_pairs=positive, remaining_anchored_pairs=remaining_anchored, remaining_pairs=remaining)
