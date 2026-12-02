"""Match admissible orbit reports to partitions induced by literal physical cyclic shifts."""
from collections import Counter
from dataclasses import replace

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_quotient.coset_trial import POLICY as CLASS_LIMITS, gray_minimum
from cyclic_quotient import distance_oracle as oracle
from cyclic_quotient.verification import setup, timed
from qeclang.analysis.cyclic_quotient.distance import CyclicDistanceLimits, certify_cyclic_distance
from qeclang.analysis.cyclic_quotient.distance.check import check_cyclic_distance

LIMITS = CyclicDistanceLimits(trellis=CLASS_LIMITS, max_candidates=4096, max_orbit_steps=32768, max_orbits=128,
                             max_algebra_steps=10_000_000, max_transitions=1_500_000, max_state_visits=3_000_000,
                             max_record_bytes=4_000_000)
CAPPED = replace(LIMITS, max_candidates=32, max_orbit_steps=512, max_orbits=4)
# Previously inspected X- and Z-class weights in increasing packed-label order (M21).
SHORT_SPAN_MINIMA = {
    8: ((4, 5, 5), (4, 5, 5)), 9: ((4, 5, 5), (4, 5, 5)), 10: ((4, 5, 5), (4, 5, 5)),
    11: ((6, 5, 5), (6, 5, 5)), 12: ((6, 5, 5), (6, 5, 5)), 13: ((6, 7, 5), (6, 5, 7)),
    31: ((14, 13, 5), (14, 5, 13)), 63: ((26, 27, 5), (26, 5, 27)),
    127: ((52, 51, 5), (52, 5, 51)), 255: ((102, 103, 5), (102, 5, 103)),
}


def inspect_registry(report, space, full):
    seen, minima = set(), []
    for row in report["orbits"]:
        n = oracle.label(row["coordinates"], space.d)
        orbit = full[n] if full is not None else oracle.physical_orbit(space, n)
        require(n == min(orbit) and row["period"] == len(orbit) and seen.isdisjoint(orbit),
                "orbit registry contradicts the physical shift action")
        seen.update(orbit)
        minima.append(n)
    require(minima == sorted(minima) and len(seen) == report["covered_labels"],
            "unordered representatives or incorrect covered-class count")
    if report["coverage_complete"]:
        require(len(seen) == (1 << (2*space.d))-1, "incomplete physical nonzero-class partition")
    return seen


def trial(name, order, a, b, *, compare=False, capped=False):
    row = {"kind": "source", "case": name, "order": order, "a": a, "b": b, "nanoseconds": Counter(), "status": "error"}
    policy = CAPPED if capped else LIMITS
    try:
        lift, cert, spaces = setup(row, order, a, b, expand=True)
        with forbid_physical_lowering():
            result = row["distance"] = timed(row, "orbit_production", certify_cyclic_distance, lift, cert, limits=policy)
            require(result["status"] in ("exact", "bounded", "no_logicals"), "producer: " + str(result["reason"]))
            checked = row["inspection"] = timed(row, "orbit_inspection", check_cyclic_distance, lift, result, limits=policy)
        require(checked["status"] == "checked", "distance inspection: " + str(checked["reason"]))
        require(checked["lower_bound"] == result["lower_bound"] and checked["upper_bound"] == result["upper_bound"]
                and checked["coverage_complete"] == result["coverage_complete"]
                and checked["covered_labels"] == result["covered_labels"], "reader did not reproduce the public distance scope")
        z = spaces["z"]
        row["winner_physical_word"] = oracle.check_winner(result, z)
        mapping = timed(row, "physical_sector_isometry", oracle.sector_duality, spaces)
        full = None if capped else timed(row, "physical_z_partition", oracle.partition, z)
        row["physical_orbits"] = full
        seen = inspect_registry(result, z, full)
        if order <= 7:
            physical = row["physical_distances"] = {
                s: timed(row, "physical_"+s, oracle.physical_distances, space, s) for s, space in spaces.items()}
            for src_label, dst_label in enumerate(mapping, 1):
                require(physical["x"]["weights"][src_label] == physical["z"]["weights"][dst_label],
                        "sector isometry did not transport the independent physical class minimum")
            require(checked["distance"] == physical["x"]["distance"] == physical["z"]["distance"],
                    "reported whole distance differs from bounded native and finite physical distances")
            for leaf in result["orbits"]:
                n = oracle.label(leaf["coordinates"], z.d)
                values = {physical["z"]["weights"][e] for e in full[n]}
                require(len(values) == 1 and leaf["coset"]["lower_bound"] <= min(values) <= leaf["coset"]["upper_bound"],
                        "retained coset bound excludes physical enumeration")
        if compare:
            individual = row["individual"] = timed(row, "individual_produce_and_check", oracle.individual_classes,
                                                     lift, cert, z, policy)
            require(len(seen) == len(individual["labels"]), "ordinary comparison missed nonzero physical classes")
            leaves = {e: o["coset"] for o in result["orbits"] for e in full[oracle.label(o["coordinates"], z.d)]}
            for r in individual["labels"]:
                leaf = leaves[r["label"]]
                require((r["lower"], r["upper"]) == (leaf["lower_bound"], leaf["upper_bound"]),
                        "separate class check and orbit representative give different endpoints")
            if name == "no_compression" and order <= 13:
                direct = [timed(row, "gray_boundaries", gray_minimum, z, r["coordinates"]) for r in individual["labels"]]
                require([v["minimum"] for v in direct] == [r["minimum"] for r in individual["labels"]],
                        "distance disagrees with independent physical boundary enumeration")
                row["gray_candidates"] = sum(v["distinct_boundaries"] for v in direct)
            row["x_minima_via_physical_isometry"] = [individual["labels"][e-1]["minimum"] for e in mapping]
            if name == "no_compression":
                actual = tuple(row["x_minima_via_physical_isometry"]), tuple(r["minimum"] for r in individual["labels"])
                require(actual == SHORT_SPAN_MINIMA[order], "orbit analysis disagrees with the earlier six class minima")
        row["status"] = "checked"
    except Exception as exc:
        row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
    return row
