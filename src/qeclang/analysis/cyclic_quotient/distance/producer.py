"""Full CSS distance bounds from first-return orbits of nonzero cyclic quotient classes."""
from dataclasses import asdict, replace

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.constructions.records import canonical_json
from ..chart import admit_chart
from ..model import UnsupportedChart
from ..trellis.geometry import plan_layout
from ..trellis.producer import minimize_admitted_coset
from .model import SCHEMA, CyclicDistanceLimits


def _complete(count, dimension):
    successor = count+1
    return successor.bit_length()-1 == dimension and successor.bit_count() == 1


class _Cover:
    def __init__(self, chart, limits, result):
        self.chart = chart
        self.limits = limits
        self.result = result
        self.used = result["usage"]
        self.divisor = chart.sectors["z"].g
        self.degree = self.divisor.bit_length()-1
        self.mask = (1 << self.degree)-1
        self.layout = None

    def _plan(self, entry, base, chart, budget):
        if self.layout is None:
            self.layout = plan_layout(entry, base, chart, budget)
            return self.layout
        return self.layout.with_references(base, budget)

    def _period(self, a, b):
        """Return first return time at an orbit minimum, zero on seeing a smaller label."""
        initial = a | (b << self.degree)
        for period in range(1, self.chart.order+1):
            if self.used["orbit_steps"] == self.limits.max_orbit_steps:
                raise WorkLimitExceeded("cyclic orbit traversal exceeds max_orbit_steps")
            self.used["orbit_steps"] += 1
            a <<= 1
            b <<= 1
            if a.bit_length() > self.degree:
                a ^= self.divisor
            if b.bit_length() > self.degree:
                b ^= self.divisor
            label = a | (b << self.degree)
            if label == initial:
                return period
            if label < initial:
                return 0
        raise ArithmeticError("cyclic shift failed to close within the source order")

    def _leaf(self, a, b, period):
        policy = self.limits.trellis
        remaining = self.limits.max_algebra_steps-self.used["algebra_steps"]
        quotient = replace(policy.quotient, max_steps=min(remaining, policy.quotient.max_steps))
        transitions = min(self.limits.max_transitions-self.used["transitions"], policy.max_transitions)
        visits = min(self.limits.max_state_visits-self.used["state_visits"], policy.max_state_visits)
        effective = replace(policy, quotient=quotient, max_transitions=transitions, max_state_visits=visits)
        coords = [hex(a),hex(b)]
        leaf = minimize_admitted_coset(self.chart, sector="z", coordinates=coords, limits=effective, planner=self._plan)
        costs = leaf["usage"]
        for key in ("algebra_steps","transitions","state_visits"):
            self.used[key] += costs[key]
        self.used["peak_traceback_entries"] = max(self.used["peak_traceback_entries"], costs["traceback_entries"])
        if leaf["status"] == "budget_exhausted":
            raise WorkLimitExceeded(leaf["reason"])
        if leaf["status"] not in ("exact", "bounded"):
            raise ArithmeticError("coset minimizer rejected an admitted nonzero quotient class")
        # This compact physical witness can be checked without retaining the
        # orbit's lower-bound evidence. A discarded leaf earns no coverage.
        if leaf["upper_bound"] < self.result["upper_bound"]:
            self.result["upper_bound"] = leaf["upper_bound"]
            self.result["winner"] = {"coordinates":list(coords), "boundary_multiplier":leaf["boundary_multiplier"],
                                     "weight":leaf["upper_bound"]}
        row = {"coordinates":coords, "period":period, "coset":leaf}
        size = len(canonical_json(row))
        if size > self.limits.max_record_bytes-self.used["record_bytes"]:
            raise WorkLimitExceeded("retaining orbit evidence exceeds max_record_bytes")
        self.result["orbits"].append(row)
        self.result["covered_labels"] += period
        self.used["record_bytes"] += size

    def run(self):
        label = 1
        while not self.result["coverage_complete"] and self.result["upper_bound"] > 1:
            if self.used["candidates"] >= self.limits.max_candidates:
                raise WorkLimitExceeded("candidate scans reached max_candidates")
            if len(self.result["orbits"]) >= self.limits.max_orbits:
                raise WorkLimitExceeded("orbit records reached max_orbits")
            if self.used["record_bytes"] >= self.limits.max_record_bytes:
                raise WorkLimitExceeded("retained orbit evidence reached max_record_bytes")
            if self.used["algebra_steps"] >= self.limits.max_algebra_steps:
                raise WorkLimitExceeded("cumulative orbit work reached max_algebra_steps")
            if label.bit_length() > self.chart.k:
                raise ArithmeticError("class scan ended before covering the full quotient")
            self.used["candidates"] += 1
            a, b = label & self.mask, label >> self.degree
            period = self._period(a, b)
            if period:
                self._leaf(a, b, period)
                self.result["coverage_complete"] = _complete(self.result["covered_labels"], self.chart.k)
            label += 1


def certify_cyclic_distance(lift, chart_certificate, *, limits=CyclicDistanceLimits()):
    """Bound full Pauli distance with checked class minima and finite shift-orbit coverage.

    Cyclic shifts permute the original physical sites, inducing simultaneous
    multiplication by x on both within-sector quotient coordinates. Block swap
    and cyclic inversion exchange CSS sectors isometrically. Only Z-sector class
    minima are needed, and the lowest packed label represents each orbit.
    """
    if not isinstance(limits, CyclicDistanceLimits):
        raise TypeError("expected CyclicDistanceLimits")
    used = dict(candidates=0, orbit_steps=0, algebra_steps=0, transitions=0,
                state_visits=0, peak_traceback_entries=0, record_bytes=0)
    out = {"schema":SCHEMA, "status":"invalid_record", "source":None, "chart_certificate":None,
           "n":None, "k":None, "lower_bound":None, "upper_bound":None, "sector":"z", "coverage_complete":False,
           "covered_labels":0, "orbits":[], "winner":None, "usage":used, "limits":asdict(limits), "reason":None}
    budget = ArithmeticBudget(min(limits.max_algebra_steps, limits.trellis.quotient.max_steps))
    try:
        chart = admit_chart(lift, chart_certificate, limits.trellis.quotient, budget)
    except UnsupportedChart as exc:
        out.update(status="unsupported", reason=str(exc))
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except ValueError as exc:
        out["reason"] = str(exc)
    used["algebra_steps"] = budget.used
    if out["reason"] is not None:
        return out
    out.update(chart_certificate=chart.certificate(), n=chart.n, k=chart.k, source=chart.source)
    if chart.k == 0:
        out.update(status="no_logicals", coverage_complete=True)
        return out
    # The immediate Q=1 representative is the second column of U.
    entry = chart.sectors["z"]
    upper = entry.t_prime.bit_count()+entry.s_prime.bit_count()
    out.update(lower_bound=1, upper_bound=upper, winner={"coordinates":["0x0","0x1"],
               "boundary_multiplier":"0x0", "weight":upper})
    if upper == 1:
        out["status"] = "exact"
        return out
    try:
        _Cover(chart, limits, out).run()
    except WorkLimitExceeded as exc:
        out["reason"] = str(exc)
    if out["coverage_complete"]:
        out["lower_bound"] = min(row["coset"]["lower_bound"] for row in out["orbits"])
    if out["lower_bound"] == out["upper_bound"]:
        out.update(status="exact", reason=None)
    else:
        out.update(status="bounded", reason=out["reason"] or "covered class intervals leave different endpoints")
    return out
