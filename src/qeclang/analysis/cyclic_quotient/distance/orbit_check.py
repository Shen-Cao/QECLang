"""First-return coverage of supplied shift orbits, without enumerating the full quotient."""
from dataclasses import replace

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from ..physical import coordinate_pair, keys, require
from ..trellis.check import verify_attained_interval
from ..trellis.evidence import FIELDS, admit_leaf, validate_envelope


def measure_record(row, room):
    # This is data-only admission. Check untrusted strings, nesting and
    # integers before any whole-record serialization or arithmetic on them.
    from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, measure_json_data
    try:
        return measure_json_data(row, limits=JSONLimits(max_bytes=room, max_payload_items=room+1,
                                                        max_string_length=room, max_integer_bits=128))
    except JSONLimitExceeded as error:
        raise WorkLimitExceeded(f"distance reader orbit-record admission: {error}") from error


def canonical_orbit(chart, row, previous, limits, usage):
    require(keys(row, ("coordinates", "period", "coset")), "invalid shift-orbit record fields")
    if usage["candidates"] >= limits.max_candidates:
        raise WorkLimitExceeded("distance reader reached max_candidates for supplied representatives")
    usage["candidates"] += 1
    entry = chart.sectors["z"]
    x, y = coordinate_pair(row["coordinates"], entry, chart.order)
    # The physical scan's packed integer order compares the upper half y first.
    minimum = (y, x)
    require(any(minimum) and (previous is None or previous < minimum),
            "orbit minima must be nonzero, distinct and increasing")
    period = row["period"]
    require(type(period) is int and 1 <= period <= chart.order and chart.order % period == 0,
            "invalid shift period for this cyclic group")
    degree = entry.g.bit_length()-1
    for index in range(1, period+1):
        if usage["orbit_steps"] >= limits.max_orbit_steps:
            raise WorkLimitExceeded("distance reader reached max_orbit_steps")
        usage["orbit_steps"] += 1
        x *= 2
        y *= 2
        if x.bit_length() > degree:
            x ^= entry.g
        if y.bit_length() > degree:
            y ^= entry.g
        translated = (y, x)
        require(translated >= minimum and (translated == minimum) == (index == period),
                "translation disagrees with the canonical minimum or the first-return period")
    return minimum


def verify_leaf(chart, row, taps, limits, usage):
    compact = row["coset"]
    require(keys(compact, tuple(key for key in FIELDS if key != "chart_certificate")),
            "invalid compact coset evidence fields")
    require(compact["sector"] == "z" and compact["coordinates"] == row["coordinates"]
            and compact["status"] in ("exact", "bounded"), "coset result differs from its bound nonzero Z class")
    # The chart is already admitted; only independently verifiable search
    # obligations are dispatched for this leaf.
    validate_envelope({**compact, "chart_certificate": None})
    cap = limits.trellis
    algebra = ArithmeticBudget(min(cap.quotient.max_steps, limits.max_algebra_steps-usage["algebra_steps"]))
    effective = replace(cap, max_transitions=min(cap.max_transitions, limits.max_transitions-usage["transitions"]),
                        max_state_visits=min(cap.max_state_visits, limits.max_state_visits-usage["state_visits"]))
    local = dict(transitions=0, state_visits=0, starts_completed=0)
    try:
        item = admit_leaf(chart, compact, taps, algebra)
        verify_attained_interval(item, compact, effective, algebra, local)
    finally:
        usage["algebra_steps"] += algebra.used
        for key in local:
            usage[key] += local[key]
    return compact["lower_bound"], item.weight
