"""Admit compact cyclic distance records and reconstruct an original-site upper witness."""
from dataclasses import fields

from ..chart import admit_chart
from ..model import CyclicQuotientLimits
from ..physical import keys, require, row_offsets
from ..trellis.evidence import raw_attainment
from ..trellis.geometry import CosetTrellisLimits
from .model import CyclicDistanceLimits, SCHEMA


FIELDS = ("schema", "status", "source", "chart_certificate", "n", "k", "lower_bound", "upper_bound",
          "sector", "coverage_complete", "covered_labels", "orbits", "winner", "usage", "limits", "reason")
USAGE = ("candidates", "orbit_steps", "algebra_steps", "transitions", "state_visits",
         "peak_traceback_entries", "record_bytes")


def envelope(receipt):
    require(keys(receipt, FIELDS) and receipt["schema"] == SCHEMA and receipt["sector"] == "z",
            "invalid cyclic distance envelope or sector")
    hints, used = receipt["limits"], receipt["usage"]
    require(keys(hints, tuple(f.name for f in fields(CyclicDistanceLimits)))
            and keys(hints["trellis"], tuple(f.name for f in fields(CosetTrellisLimits)))
            and keys(hints["trellis"]["quotient"], tuple(f.name for f in fields(CyclicQuotientLimits))),
            "invalid historical distance policy")
    trellis = CosetTrellisLimits(**{**hints["trellis"], "quotient": CyclicQuotientLimits(**hints["trellis"]["quotient"])})
    historical = CyclicDistanceLimits(**{**hints, "trellis": trellis})
    require(keys(used, USAGE) and all(type(v) is int and 0 <= v < 2**63 for v in used.values()),
            "invalid historical distance accounting")
    for key in USAGE:
        maximum = trellis.max_traceback_entries if key == "peak_traceback_entries" else getattr(historical, "max_"+key)
        require(used[key] <= maximum, "reported distance work exceeds its associated cap")
    require(type(receipt["orbits"]) is list and type(receipt["coverage_complete"]) is bool
            and type(receipt["covered_labels"]) is int and 0 <= receipt["covered_labels"] <= used["orbit_steps"]
            and len(receipt["orbits"]) <= min(used["candidates"], historical.max_orbits),
            "invalid orbit counts or coverage declaration")
    return historical


def subject(lift, receipt, limits, budget):
    chart = admit_chart(lift, receipt["chart_certificate"], limits.trellis.quotient, budget)
    require(receipt["source"] == chart.source and type(receipt["n"]) is int and receipt["n"] == chart.n
            and type(receipt["k"]) is int and receipt["k"] == chart.k,
            "global distance parameters differ from the exact source chart")
    return chart


def winner_on_chart(lift, chart, receipt, budget):
    w = receipt["winner"]
    require(chart.k > 0 and keys(w, ("coordinates", "boundary_multiplier", "weight")),
            "a finite cyclic distance needs a nonzero quotient winner")
    item = raw_attainment(chart, "z", w["coordinates"], w["boundary_multiplier"], w["weight"],
                          row_offsets(lift)["z"], budget)
    lo, hi = receipt["lower_bound"], receipt["upper_bound"]
    require(any(item.coordinates) and type(lo) is int and type(hi) is int and 1 <= lo <= hi == item.weight,
            "bounds differ from the original nonzero physical upper")
    if receipt["status"] == "exact":
        require(lo == hi and receipt["reason"] is None, "exact code distance requires equal endpoints")
    else:
        require(receipt["status"] == "bounded" and lo < hi and type(receipt["reason"]) is str
                and bool(receipt["reason"]), "invalid bounded distance report")
    return item


def admit_distance_winner(lift, receipt, limits, budget):
    """Admit the shared chart and the physical winner, without verifying a search lower bound."""
    envelope(receipt)
    require(receipt["status"] in ("exact", "bounded"), "no nonzero distance winner retained")
    return winner_on_chart(lift, subject(lift, receipt, limits, budget), receipt, budget)
