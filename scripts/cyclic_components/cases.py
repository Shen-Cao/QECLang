"""Predeclared cohorts and direct-backend comparisons for repeated cyclic summands."""
from dataclasses import replace

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_quotient.distance_trial import LIMITS as ORBIT_LIMITS, CAPPED
from cyclic_quotient.physical_oracle import sites
from cyclic_quotient.verification import timed
from qeclang.analysis.component_distance import ComponentDistanceLimits
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
from qeclang.analysis.cyclic_quotient.distance import certify_cyclic_distance
from qeclang.analysis.cyclic_quotient.distance.check import check_cyclic_distance


LIMITS = replace(ComponentDistanceLimits(), orbit=ORBIT_LIMITS)
LIMITED = replace(LIMITS, orbit=CAPPED)


def scaled(order, a, b, copies, shift_a, shift_b):
    length = order*copies
    return (length, tuple(sorted((shift_a+copies*x) % length for x in a)),
            tuple(sorted((shift_b+copies*x) % length for x in b)))


def specimens():
    for order in range(1, 6):
        for a in range(1 << order):
            for b in range(1 << order):
                yield "census", (order, tuple(sites(a)), tuple(sites(b))), None
    for copies in (1, 2, 4, 8, 16):
        source = scaled(15, (0, 13, 14), (0, 1, 3, 4), copies, 1, 2)
        yield "orbit15", source, (4*copies, 3)
    yield "binomial", scaled(13, (0, 1), (0, 5), 6, 3, 1), (12, 5)
    a2 = (63, (0, 41, 47, 49, 62), (0, 3, 13, 20, 42))
    for copies in (1, 4):
        yield "a2", scaled(*a2, copies, 0, 0), (28*copies, None)
    copies = 2**1024
    yield "large_orbit", scaled(15, (0, 13, 14), (0, 1, 3, 4), copies, 43, 97), (4*copies, 3)
    side, copies = 2**127+1, 2**255+1
    yield "large_binomial", scaled(side**2, (0, 1), (0, side), copies, 5, 13), (2*copies, side)


def direct_orbits(row, lift, policy):
    """Apply the identical polynomial-chart and orbit ceilings directly to the parent."""
    with forbid_physical_lowering():
        chart = timed(row, "direct_chart", certify_cyclic_quotient, lift, limits=policy.trellis.quotient)
        record = {"chart_status": chart["status"], "chart_steps": chart["steps"], "reason": chart["reason"]}
        if chart["status"] != "certified":
            return record
        distance = timed(row, "direct_orbits", certify_cyclic_distance, lift, chart["certificate"], limits=policy)
        verified = timed(row, "direct_orbit_reader", check_cyclic_distance, lift, distance, limits=policy)
        require(verified["status"] == "checked", "direct parent orbit evidence failed verification")
    return {**record, **{k: distance[k] for k in ("status", "k", "covered_labels", "coverage_complete",
                                                   "lower_bound", "upper_bound", "usage")}}
