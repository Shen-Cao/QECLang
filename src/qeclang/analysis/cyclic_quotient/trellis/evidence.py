"""Source binding and original-coordinate attainability for a fixed cyclic class."""
from dataclasses import dataclass, fields

from ..chart import admit_chart
from ..model import Chart, CyclicQuotientLimits, SectorChart
from ..physical import canonical_coordinate, expanded_boundary, keys, require, row_offsets
from .geometry import CosetTrellisLimits, SCHEMA, admit_coordinates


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
    chart = admit_chart(lift, receipt["chart_certificate"], limits.quotient, budget)
    sector = receipt["sector"]
    require(sector in ("x", "z"), "invalid physical CSS sector")
    return admit_leaf(chart, receipt, row_offsets(lift)[sector], budget)


def raw_attainment(chart, sector, coordinates, multiplier, upper, taps, budget):
    """Reconstruct a physical upper from original stabilizer rows on an already verified chart."""
    _, entry, coords, reference = admit_coordinates(chart, sector, coordinates, budget)
    rho = canonical_coordinate(multiplier, entry.F, chart.order)
    delta = expanded_boundary(rho, taps, chart.order, budget)
    operator = reference[0] ^ delta[0], reference[1] ^ delta[1]
    weight = operator[0].bit_count()+operator[1].bit_count()
    trivial = int(any(coords))
    require(type(upper) is int and upper == weight and weight >= trivial,
            "upper differs from the chart and physical stabilizer translate")
    return Attainment(chart, entry, sector, coords, reference, taps, rho, operator, weight, trivial)


def admit_leaf(chart, receipt, taps, budget):
    """Verify physical attainment and interval syntax after envelope and source-chart admission."""
    require(receipt["source"] == chart.source, "coset witness binds a different original construction")
    item = raw_attainment(chart, receipt["sector"], receipt["coordinates"], receipt["boundary_multiplier"],
                          receipt["upper_bound"], taps, budget)
    lo, hi = receipt["lower_bound"], item.weight
    require(type(lo) is int and item.trivial_lower <= lo <= hi, "invalid fixed-class lower endpoint")
    require(lo <= sum(block.bit_count() for block in item.reference),
            "claimed lower bound exceeds the attainable canonical representative")
    if receipt["status"] == "exact":
        require(lo == hi and receipt["reason"] is None, "exact claim requires matching bounds and no refusal")
    else:
        require(receipt["status"] == "bounded" and lo == item.trivial_lower and lo < hi
                and type(receipt["reason"]) is str and bool(receipt["reason"]),
                "bounded coset requires the trivial lower, an attainable upper and a stop reason")
    return item
