"""Source binding and original-coordinate attainability for a fixed cyclic class."""
from dataclasses import dataclass, fields

from ..model import Chart, CyclicQuotientLimits, SectorChart
from ..physical import canonical_coordinate, expanded_boundary, keys, require, row_offsets
from .geometry import CosetTrellisLimits, SCHEMA, admit_coset


FIELDS = ("schema", "status", "source", "chart_certificate", "sector", "coordinates",
          "lower_bound", "upper_bound", "boundary_multiplier", "geometry", "reason", "limits", "usage")
_WORK = ("algebra_steps", "transitions", "state_visits", "traceback_entries", "starts_completed")


def validate_envelope(receipt):
    require(keys(receipt, FIELDS) and receipt["schema"] == SCHEMA, "invalid fixed-class minimum receipt")
    hints = receipt["limits"]
    require(keys(hints, tuple(f.name for f in fields(CosetTrellisLimits)))
            and keys(hints["quotient"], tuple(f.name for f in fields(CyclicQuotientLimits))),
            "invalid historical coset limits")
    historical = CosetTrellisLimits(**{**hints, "quotient": CyclicQuotientLimits(**hints["quotient"])})
    used = receipt["usage"]
    require(keys(used, _WORK) and all(type(n) is int and 0 <= n < 2**63 for n in used.values()),
            "invalid historical coset counters")
    require(used["algebra_steps"] <= historical.quotient.max_steps and
            all(used[key] <= getattr(historical, "max_"+key)
                for key in ("transitions", "state_visits", "traceback_entries")),
            "reported coset work exceeds its declared limits")


@dataclass(frozen=True, slots=True)
class Attainment:
    chart: Chart
    entry: SectorChart
    sector: str
    coordinates: tuple[int, int]
    reference: tuple[int, int]
    original_taps: tuple
    rho: int
    operator: tuple[int, int]
    weight: int
    trivial_lower: int


def admit_attainment(lift, receipt, limits, budget):
    """Check only the attainable original-site representative and the interval syntax.

    The supplied canonical multiplier selects actual raw stabilizer rows.
    Reconstructing their XOR establishes the upper endpoint. A positive
    nontrivial search lower bound requires a separate minimum inspection.
    """
    validate_envelope(receipt)
    require(receipt["status"] in ("exact", "bounded"), "receipt contains no attainable fixed-class operator")
    chart, entry, coords, reference = admit_coset(
        lift, receipt["chart_certificate"], receipt["sector"], receipt["coordinates"], limits, budget)
    require(receipt["source"] == chart.source, "coset witness binds a different original construction")
    rho = canonical_coordinate(receipt["boundary_multiplier"], entry.F, chart.order)
    taps = row_offsets(lift)[receipt["sector"]]
    delta = expanded_boundary(rho, taps, chart.order, budget)
    operator = reference[0] ^ delta[0], reference[1] ^ delta[1]
    weight = operator[0].bit_count()+operator[1].bit_count()
    trivial = int(any(coords))
    lo, hi = receipt["lower_bound"], receipt["upper_bound"]
    require(type(lo) is int and type(hi) is int and trivial <= lo <= hi == weight,
            "weight or bounds differ from the chart and physical stabilizer translate")
    require(lo <= sum(block.bit_count() for block in reference),
            "claimed lower bound exceeds the attainable canonical representative")
    if receipt["status"] == "exact":
        require(lo == hi and receipt["reason"] is None, "exact claim requires matching bounds and no refusal")
    else:
        require(lo == trivial and lo < hi and type(receipt["reason"]) is str and bool(receipt["reason"]),
                "bounded coset requires the trivial lower, an attainable upper and a stop reason")
    return Attainment(chart, entry, receipt["sector"], coords, reference, taps, rho, operator, weight, trivial)
