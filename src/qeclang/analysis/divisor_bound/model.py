"""Admission and claims for distance ceilings on whole cyclic divisor domains."""
from dataclasses import asdict, dataclass, fields

from qeclang.constructions.cyclic_domain import CyclicDivisorSpec, DivisorLimits
from qeclang.constructions.cyclic_domain.model import validate_spec

SCHEMA = "qeclang.cyclic_divisor_bound.v1"
INSPECTION = "qeclang.cyclic_divisor_bound_inspection.v1"
FACTS = ("effective_divisor", "word", "multiplier", "method", "upper_bound", "verdict")


@dataclass(frozen=True, slots=True)
class DivisorBoundLimits:
    """Cap polynomial widths, per-seed term counts, work and extra Gray candidates."""
    max_order: int = 4096
    max_terms: int = 4096
    max_steps: int = 1_000_000
    max_candidates: int = 100_000

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{field.name} must be a nonnegative bounded integer")


def report(spec, limits, *, inspect=False):
    if not isinstance(spec, CyclicDivisorSpec) or not isinstance(limits, DivisorBoundLimits):
        raise TypeError("expected CyclicDivisorSpec and DivisorBoundLimits")
    return dict(schema=INSPECTION if inspect else SCHEMA, scope="positive_dimension_members",
                spec=spec.to_dict(), status="invalid_record", reason=None, target=None, steps=0,
                candidates=0, limits=asdict(limits), **dict.fromkeys(FACTS))


def admit(spec, target, limits, budget):
    if target is not None and (type(target) is not int or not 1 <= target < 2**63):
        raise ValueError("target distance must be a positive bounded integer")
    validate_spec(spec, budget, DivisorLimits(max_order=limits.max_order, max_terms=limits.max_terms))
    divisor = spec.divisor
    # Even weights force x+1. Include it only if coprime to the required divisor.
    if not (spec.weight_a % 2 or spec.weight_b % 2) and divisor.bit_count() % 2:
        divisor ^= divisor << 1
    return divisor


def facts(divisor, word, multiplier, method, target):
    weight = word.bit_count()
    return dict(effective_divisor=hex(divisor), word=hex(word), method=method,
                multiplier=None if multiplier is None else hex(multiplier), upper_bound=weight,
                verdict="ruled_out" if target is not None and weight < target else "unresolved")
