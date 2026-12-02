"""Matched physical-coset oracles, retained upper witnesses and trellis measurements."""
from collections import Counter

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_quotient import physical_oracle as physical
from cyclic_quotient.verification import LIMITS as CHART_LIMITS, setup, timed
from qeclang.analysis.cyclic_quotient.trellis import CosetTrellisLimits, minimize_cyclic_coset
from qeclang.analysis.cyclic_quotient.trellis.check import check_cyclic_coset_minimum

POLICY = CosetTrellisLimits(quotient=CHART_LIMITS, max_span=6, max_states=64, max_metric_entries=128,
                            max_transitions=300_000, max_state_visits=150_000, max_traceback_entries=16_384)
FAMILY_ORDERS = (*range(8, 14), 31, 63, 127, 255)


def family(order, *, shift_a=0, shift_b=0):
    a = tuple(sorted((shift_a-j) % order for j in (0, 1, 2, 3)))
    b = tuple(sorted((shift_b+j) % order for j in (0, 1, 2, 4)))
    return a, b


def gray_minimum(space, coordinates):
    """Generate each distinct physical stabilizer exactly once using an independent binary basis."""
    if space.order > 13:
        raise ValueError("literal coset oracle is limited to order 13")
    basis = [v[0] for v in physical.xor_basis(space.own).values()]
    op = space.canonical_word(coordinates)
    best = (op.bit_count(), op)
    minimizers = 1
    for i in range(1, 1 << len(basis)):
        changed = (i & -i).bit_length()-1
        op ^= basis[changed]
        weight = op.bit_count()
        if weight < best[0]:
            best, minimizers = (weight, op), 1
        elif weight == best[0]:
            best, minimizers = min(best, (weight, op)), minimizers+1
    require(space.decode(best[1]) == (0, coordinates), "physical minimum left the declared logical class")
    return {"minimum": best[0], "witness": hex(best[1]), "distinct_boundaries": 1 << len(basis),
            "minimizers": minimizers}


def check_attainable(space, coords, result):
    rho = int(result["boundary_multiplier"], 16)
    require(rho.bit_length() <= space.rank, "multiplier has a set bit in the forced suffix")
    base = space.canonical_word(coords)
    actual = base ^ physical.combine(space.own, rho)
    require(space.decode(actual) == (0, coords) and actual.bit_count() == result["upper_bound"],
            "claimed upper bound or class disagrees with the physical representative")
    return base, actual


def compare_class(lift, cert, space, sector, coords, policy=POLICY, *, exhaustive):
    row = {"sector": sector, "coordinates": coords, "nanoseconds": Counter(), "status": "error"}
    try:
        with forbid_physical_lowering():
            result = row["producer"] = timed(row, "producer", minimize_cyclic_coset, lift, cert, sector=sector,
                                              coordinates=coords, limits=policy)
            require(result["status"] in ("exact", "bounded"), "coset producer: " + str(result["reason"]))
            check = row["reader"] = timed(row, "reader", check_cyclic_coset_minimum, lift, result, limits=policy)
        base, actual = check_attainable(space, coords, result)
        row.update(canonical_weight=base.bit_count(), attained_word=hex(actual))
        require(check["status"] == "checked" and check["attainable"] and
                result["lower_bound"] == check["lower_bound"] <= check["upper_bound"] == result["upper_bound"] <= base.bit_count(),
                "reader did not verify the reported interval")
        require((check["exact"] is True) == (result["status"] == "exact")
                and check["minimum"] == (actual.bit_count() if check["exact"] else None),
                "reader minimum does not match the released optimality status")
        if exhaustive:
            oracle = row["physical"] = timed(row, "physical_oracle", gray_minimum, space, coords)
            require(result["lower_bound"] <= oracle["minimum"] <= result["upper_bound"],
                    "trellis interval excludes the independent minimum")
        row["status"] = "checked"
    except Exception as exc:
        row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
    return row


def measure_source(name, order, a, b, *, published=None):
    row = {"kind": "source", "case": name, "order": order, "a": a, "b": b, "published": published,
           "nanoseconds": Counter(), "classes": [], "status": "error"}
    try:
        lift, cert, sectors = setup(row, order, a, b, expand=True)
        if name in ("short_span", "rotated"):
            require(all(s.d == 1 for s in sectors.values()), "short-span fixture must have three nonzero classes per sector")
        for sector, space in sectors.items():
            size = 1 << (2*space.d)
            if published is None:
                labels = range(0 if name == "small" else 1, size)
            else:
                labels = (1, 1 << space.d, size-1)
            for label in labels:
                coords = [hex(label % (1 << space.d)), hex(label >> space.d)]
                row["classes"].append(compare_class(lift, cert, space, sector, coords, exhaustive=order<=13))
        require(all(c["status"] == "checked" for c in row["classes"]), "one or more class comparisons failed")
        nonzero = [c for c in row["classes"] if c["coordinates"] != ["0x0", "0x0"]]
        unique = {(c["sector"], tuple(c["coordinates"])) for c in nonzero}
        complete = len(unique) == 2*((1 << row["reader"]["k"])-1)
        upper = min((c["producer"]["upper_bound"] for c in nonzero), default=None)
        low = min((c["producer"]["lower_bound"] for c in nonzero), default=None) if complete else 1
        row["distance"] = {"all_nonzero_covered": complete, "upper": upper, "lower": low,
                           "minimum": upper if complete and upper == low else None}
        row["status"] = "checked"
    except Exception as exc:
        row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
    return row
