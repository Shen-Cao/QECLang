"""Budgets and result semantics of structural cyclic exclusions."""
from dataclasses import asdict, dataclass, field

from ..model import CyclicQuotientLimits

SCHEMA = "qeclang.cyclic_low_weight.v1"
INSPECTION = "qeclang.cyclic_low_weight_inspection.v1"
PARAMETERS = ("n", "k", "rank_x", "rank_z")
DISTANCE = ("lower_bound", "upper_bound", "distance")


@dataclass(frozen=True, slots=True)
class CyclicLowWeightLimits:
    """Chart admission, sparse support work and retained membership obligations.

    max_steps counts structural operations and polynomial work after chart
    validation. max_obligations bounds the cumulative number of distinct
    representatives in the layers under consideration. Each has <=3 sites.
    The quotient policy bounds the chart, including polynomial widths. Its
    sparse Pauli I/O caps do not govern the proof's small support tuples.
    """
    quotient: CyclicQuotientLimits = field(default_factory=CyclicQuotientLimits)
    max_steps: int = 2_000_000
    max_obligations: int = 50_000

    def __post_init__(self):
        if not isinstance(self.quotient, CyclicQuotientLimits):
            raise TypeError("expected CyclicQuotientLimits")
        for name in ("max_steps", "max_obligations"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{name} must be a nonnegative bounded integer")


def report(limits, *, inspection=False):
    if not isinstance(limits, CyclicLowWeightLimits):
        raise TypeError("expected CyclicLowWeightLimits")
    result = dict(schema=INSPECTION if inspection else SCHEMA, status="invalid_record",
                  source=None, through=None, excluded_through=None, steps=0, chart_steps=0,
                  limits=asdict(limits), reason=None, **dict.fromkeys((*PARAMETERS, *DISTANCE)))
    if not inspection:
        result.update(chart_certificate=None, proof=None)
    return result


def bind_chart(out, chart, through):
    out.update(source=chart.source, through=through, excluded_through=0, **chart.claim())
    if chart.k:
        entry = chart.sectors["z"]
        upper = entry.t_prime.bit_count() + entry.s_prime.bit_count()
        out.update(lower_bound=1, upper_bound=upper, distance=1 if upper == 1 else None)


def exclude(out, weight):
    if weight >= out["upper_bound"]:
        raise ValueError("exclusion contradicts an attainable logical weight")
    out.update(excluded_through=weight, lower_bound=weight + 1,
               distance=weight + 1 if weight + 1 == out["upper_bound"] else None)


def verdict(out):
    if not out["k"]:
        return "no_logicals"
    return "bounded" if out["distance"] is None else "exact"
