"""Independent physical witness, translation coverage, and fixed-class minimum inspection."""
from dataclasses import asdict

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from ..model import UnsupportedChart
from ..physical import refusal, require
from ..words import star
from .evidence import USAGE, envelope, subject, winner_on_chart
from .model import CyclicDistanceLimits
from .orbit_check import canonical_orbit, measure_record, verify_leaf


def _stage(limits, usage, function, *args):
    cap = min(limits.trellis.quotient.max_steps, limits.max_algebra_steps-usage["algebra_steps"])
    algebra = ArithmeticBudget(cap)
    try:
        return function(*args, algebra)
    finally:
        usage["algebra_steps"] += algebra.used


def _duality(chart, budget):
    # Invert the cyclic site index and swap VV with CC. This takes a closed
    # Z word to a closed X word and Z boundary rows to X boundaries, preserving
    # physical weight. The two coordinate charts can have different labels.
    x, z = chart.sectors["x"], chart.sectors["z"]
    require(star(z.t, chart.order, budget) == x.s and star(z.s, chart.order, budget) == x.t,
            "physical block swap and inversion do not exchange the two CSS sectors")


def _no_logicals(receipt):
    require(receipt["status"] == "no_logicals" and receipt["coverage_complete"] and not receipt["orbits"]
            and receipt["covered_labels"] == 0 and receipt["lower_bound"] is None and
            receipt["upper_bound"] is None and receipt["winner"] is None and receipt["reason"] is None,
            "zero logical dimension cannot carry finite distance or orbit evidence")
    require(all(receipt["usage"][key] == 0 for key in USAGE if key != "algebra_steps"),
            "zero-dimensional assessment reports orbit work")


def _historical_floor(leaf_totals, costs):
    for key in ("algebra_steps", "transitions", "state_visits"):
        leaf_totals[key] += costs[key]
    leaf_totals["peak_traceback_entries"] = max(leaf_totals["peak_traceback_entries"], costs["traceback_entries"])


def _coverage(chart, receipt, item, chart_cost, limits, out):
    usage = out["usage"]
    reported = receipt["usage"]
    orbits = receipt["orbits"]
    if len(orbits) > limits.max_orbits:
        raise WorkLimitExceeded("retained distance orbits exceed reader max_orbits")
    minimum_upper = chart.sectors["z"].t_prime.bit_count() + chart.sectors["z"].s_prime.bit_count()
    minimum_lower = None
    previous = None
    historical = dict(algebra_steps=chart_cost, transitions=0, state_visits=0, peak_traceback_entries=0)
    for row in orbits:
        size = measure_record(row, limits.max_record_bytes-usage["record_bytes"])
        usage["record_bytes"] += size
        previous = canonical_orbit(chart, row, previous, limits, usage)
        lo, hi = verify_leaf(chart, row, item.original_taps, limits, usage)
        _historical_floor(historical, row["coset"]["usage"])
        minimum_lower = lo if minimum_lower is None else min(minimum_lower, lo)
        minimum_upper = min(minimum_upper, hi)
        out["covered_labels"] += row["period"]
        out["verified_orbits"] += 1
    require(all(value <= reported[key] for key, value in historical.items()),
            "retained orbit work exceeds the reported cumulative cost or traceback peak")
    require(usage["record_bytes"] == reported["record_bytes"], "canonical retained orbit bytes disagree")
    require(out["covered_labels"] == receipt["covered_labels"], "reported nonzero-class coverage differs")
    # Distinct least elements imply disjoint orbits. Test their period sum
    # against 2^k-1 without allocating a table indexed by logical labels.
    successor = out["covered_labels"]+1
    complete = successor.bit_length()-1 == chart.k and successor.bit_count() == 1
    require(complete or successor.bit_length() <= chart.k, "verified orbit size exceeds the logical space")
    require(receipt["coverage_complete"] == complete, "claimed completeness differs from the disjoint period sum")
    lower = minimum_lower if complete else 1
    require(receipt["lower_bound"] == lower and lower <= item.weight <= minimum_upper,
            "global interval differs from the verified class coverage or attainable upper bounds")
    return complete, lower


def check_cyclic_distance(lift, receipt, *, limits=CyclicDistanceLimits()):
    """Verify a full Pauli distance interval without using the producer's orbit search.

    Each retained nonzero Z label must be its orbit's least element with the
    exact first-return period. The reader verifies every leaf on the shared
    chart. Partial coverage supplies the universal lower bound one. Weight
    one can therefore be exact even when other orbits are absent.

    Reader algebra, representative visits, orbit shifts, retained bytes and
    backward DP work accumulate under caller caps. Historical spending on
    skipped candidates or discarded work is outside the scientific verdict.
    A late resource refusal can still establish an original-site upper witness.
    """
    if not isinstance(limits, CyclicDistanceLimits):
        raise TypeError("expected CyclicDistanceLimits")
    usage = {**dict.fromkeys(USAGE, 0), "starts_completed": 0}
    out = dict(schema="qeclang.cyclic_code_distance_inspection.v1", status="invalid_record", reason=None,
               source=None, n=None, k=None, attainable=False, exact=False, no_logicals=False,
               distance=None, d_x=None, d_z=None, lower_bound=None, upper_bound=None, winner=None,
               coverage_complete=False, covered_labels=0, verified_orbits=0, usage=usage, limits=asdict(limits))
    item = None
    try:
        historical = envelope(receipt)
        if receipt["status"] in ("budget_exhausted", "invalid_record", "unsupported"):
            refusal(receipt, ("chart_certificate", "n", "k", "winner", "lower_bound", "upper_bound"))
            require(not receipt["orbits"] and not receipt["coverage_complete"] and receipt["covered_labels"] == 0,
                    "unadmitted construction contains orbit claims")
            return {**out, "status": "no_evidence", "reason": "no finite distance or dimension evidence retained"}
        chart = _stage(limits, usage, subject, lift, receipt, limits)
        chart_cost = usage["algebra_steps"]
        require(chart_cost <= min(receipt["usage"]["algebra_steps"], historical.trellis.quotient.max_steps)
                and chart.order <= historical.trellis.quotient.max_order
                and sum(len(m.rows[0][0].terms) for m in (lift.a, lift.b)) <= historical.trellis.quotient.max_terms,
                "the reported policy or ledger could not admit the chart")
        if chart.k == 0:
            _no_logicals(receipt)
            return {**out, "status": "checked", "source": chart.source, "n": chart.n, "k": 0,
                    "no_logicals": True, "coverage_complete": True}
        item = _stage(limits, usage, winner_on_chart, lift, chart, receipt)
        _stage(limits, usage, _duality, chart)
        complete, lower = _coverage(chart, receipt, item, chart_cost, limits, out)
        exact = lower == item.weight
        require(exact == (receipt["status"] == "exact"), "stated exactness is not proved by the interval")
        distance = item.weight if exact else None
        out.update(status="checked", source=chart.source, n=chart.n, k=chart.k, attainable=True,
                   exact=exact, coverage_complete=complete, lower_bound=lower, upper_bound=item.weight,
                   distance=distance, d_x=distance, d_z=distance,
                   winner=dict(coordinates=[hex(v) for v in item.coordinates],
                               boundary_multiplier=hex(item.rho), weight=item.weight))
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
        if item is not None:
            out.update(source=item.chart.source, n=item.chart.n, k=item.chart.k, attainable=True,
                       lower_bound=1, upper_bound=item.weight, winner=dict(coordinates=[hex(v) for v in item.coordinates],
                                                                          boundary_multiplier=hex(item.rho), weight=item.weight))
    except UnsupportedChart as exc:
        out.update(status="unsupported", reason=str(exc))
    except (KeyError, TypeError, ValueError) as exc:
        out.update(reason=str(exc))
    return out


__all__ = ["check_cyclic_distance"]
