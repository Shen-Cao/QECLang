"""Compare three production policies on exploratory generalized bicycle inputs."""
import argparse
from collections import Counter
from contextlib import nullcontext
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_components.cases import scaled
from cyclic_low_weight.physical import reference
from cyclic_quotient.publications import PRIMARY, PUBLISHED
from cyclic_quotient.verification import timed
from qeclang.constructions.records import canonical_json, fingerprint
from qeclang.experiments.cyclic_portfolio import (
    DEFAULT_INSPECTION, CyclicPortfolioLimits, certify_cyclic_portfolio, check_cyclic_portfolio,
)
from qeclang.experiments.study import _candidate
from qeclang.provenance import runtime_provenance


SCHEMA = "qeclang.cyclic_portfolio_campaign.v1"
AUTOMATED = CyclicPortfolioLimits(max_steps=15_000_000)
SYMBOLIC = replace(AUTOMATED, physical=replace(AUTOMATED.physical, max_axis=0))
PHYSICAL = replace(AUTOMATED, max_probes=0, max_orbit_work=0, max_layer_steps=0)
ARMS = {"symbolic": SYMBOLIC, "physical": PHYSICAL, "automated": AUTOMATED}
FACTS = ("source", "n", "k", "rank_x", "rank_z", "lower_bound", "upper_bound", "distance")
SMOKE = ("A2", "A3", "A4")


def _verify(row, lift, limits):
    result = row["result"] = timed(row, "production_and_execution", certify_cyclic_portfolio, lift, limits=limits)
    require(result["limits"] == asdict(limits) and
            result["steps"] == sum(a["steps"] for a in result["attempts"]) <= limits.max_steps,
            "production attempts do not reconcile with the work allowance")
    wire = canonical_json(result)
    row["receipt_bytes"] = len(wire.encode("utf-8"))
    review = row["inspection"] = timed(row, "independent_reader", check_cyclic_portfolio, lift, json.loads(wire),
                                     limits=DEFAULT_INSPECTION)
    row["inspection_bytes"] = len(canonical_json(review).encode("utf-8"))
    if limits.max_steps == 0:
        require(result["status"] == "budget_exhausted" and result["claim_node"] is None and
                all(result[k] is None for k in FACTS) and review["status"] == "no_evidence",
                "a zero-work refusal released scientific evidence")
        return
    require(result["status"] in ("exact", "bounded", "no_logicals") and review["status"] == "checked" and
            review["result_status"] == result["status"] and review["claim_node"] == result["claim_node"] and
            all(result[k] == review[k] for k in FACTS) and result["source"] == fingerprint(lift),
            "fresh inspection failed to recover the complete finite claim")
    if result["k"]:
        lo, hi = result["lower_bound"], result["upper_bound"]
        require(1 <= lo <= hi <= lift.n and result["distance"] == (lo if lo == hi else None) and
                result["status"] == ("exact" if lo == hi else "bounded"), "invalid finite interval")
    else:
        require(result["status"] == "no_logicals" and all(result[k] is None for k in FACTS[-3:]),
                "zero dimension admitted a finite distance")


def observe(kind, name, arm, spec, limits, *, expected=None, operation=None):
    order, a, b = spec
    row = {"kind": kind, "case": name, "arm": arm, "order": order, "a": a, "b": b,
           "status": "error", "nanoseconds": Counter()}
    try:
        lift = _candidate(a, b, order)
        with forbid_physical_lowering() if limits.physical.max_axis == 0 else nullcontext():
            _verify(row, lift, limits)
        result = row["result"]
        if expected is not None:
            require((result["n"], result["k"], result["distance"]) == (2*order, *expected),
                    "synthetic parameters differ from the expected control")
        if operation is not None:
            require(any(node["op"] == operation for node in result["program"]["nodes"]),
                    "synthetic control did not exercise the intended proof operation")
        row["status"] = "checked"
    except Exception as exc:
        row["reason"] = f"{type(exc).__name__}: {exc}"[:4096]
    return row


def published(paper):
    name, order, _, first, second, reported = paper
    a = tuple(sorted(-i % order for i in first))
    spec = order, a, second
    observations = [observe("source", name, arm, spec, limits) for arm, limits in ARMS.items()]
    yield from observations
    row = {"kind": "comparison", "case": name, "reported_interval": reported, "status": "error",
           "nanoseconds": Counter()}
    try:
        # Cross-check original physical rows outside the measured portfolio calls.
        ref = row["physical"] = timed(row, "physical_through_three", reference, *spec, published=(first, second))
        require(all(o["status"] == "checked" for o in observations), "an arm failed independent inspection")
        intervals = row["intervals"] = {}
        for observation in observations:
            result = observation["result"]
            require((result["n"], result["k"]) == (ref["n"], ref["k"]) and
                    all(result["rank_"+s] == ref[s]["rank"] for s in ("x", "z")),
                    "rank differs from the published first-column construction")
            lo, hi = intervals[observation["arm"]] = [result["lower_bound"], result["upper_bound"]]
            for s in ("x", "z"):
                d = ref[s]["minimum_through_three"]
                require((lo <= d <= hi) if d else hi >= 4, "physical low-weight comparison contradicted a claim")
        require(max(lo for lo, _ in intervals.values()) <= min(hi for _, hi in intervals.values()),
                "independently verified intervals disagree")
        row["status"] = "checked"
    except Exception as exc:
        row["reason"] = f"{type(exc).__name__}: {exc}"[:4096]
    yield row


def controls():
    orbit = scaled(15, (0, 13, 14), (0, 1, 3, 4), 4, 1, 2)
    orbit_only = replace(SYMBOLIC, max_probes=0, max_layer_steps=0)
    yield observe("control", "shifted_orbits", "orbit_only", orbit, orbit_only,
                  expected=(16, 3), operation="lift.import_cyclic_distance")
    limited = replace(orbit_only, execution=replace(orbit_only.execution, max_cyclic_transitions=0))
    prefix = observe("control", "orbit_refusal", "prefix", orbit, limited, expected=(16, None))
    if prefix["status"] == "checked" and (prefix["inspection"]["inspection_status"] != "checked_prefix" or
                                          prefix["result"]["lower_bound"] != 1 or prefix["result"]["upper_bound"] != 3):
        prefix.update(status="error", reason="transition refusal did not preserve just the chart interval")
    yield prefix
    binomial = scaled(13, (0, 1), (0, 5), 6, 3, 1)
    yield observe("control", "shifted_binomial", "symbolic", binomial, SYMBOLIC,
                  expected=(12, 5), operation="lift.import_binomial_distance")
    yield observe("control", "no_logicals", "automated", (5, (0,), (0, 2)), AUTOMATED, expected=(0, None))
    yield observe("control", "zero_work", "refusal", orbit, replace(AUTOMATED, max_steps=0))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="compare only A2, A3 and A4, plus synthetic controls")
    args = parser.parse_args(argv)
    cohort = [p for p in PUBLISHED if not args.smoke or p[0] in SMOKE]
    root = Path(__file__).resolve().parent
    files = ("benchmark_cyclic_portfolio.py", "benchmark_binomial_distance.py", "cyclic_components/cases.py",
             "cyclic_low_weight/physical.py", "cyclic_quotient/physical_oracle.py", "cyclic_quotient/verification.py",
             "cyclic_quotient/publications.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}

    runtime, scripts = runtime_provenance(), hashes()
    counts, failed = Counter(), []

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         allow_nan=False, sort_keys=True), flush=True)
        if row["kind"] in ("source", "comparison", "control"):
            counts[row["kind"]] += 1
            if row["status"] != "checked":
                failed.append({k: row.get(k) for k in ("case", "arm", "reason")})

    emit({"kind": "protocol", "smoke": args.smoke, "cohort": "exploratory_published", "source": PRIMARY,
          "published": cohort, "pilot_selected_region_seed": AUTOMATED.physical.seed,
          "physical_includes_chart_baseline": True, "arms": {k: asdict(v) for k, v in ARMS.items()},
          "independent_reader": asdict(DEFAULT_INSPECTION)})
    for paper in cohort:
        for row in published(paper):
            emit(row)
    for row in controls():
        emit(row)
    stable = runtime == runtime_provenance() and scripts == hashes()
    n = 3 if args.smoke else 6
    valid = stable and not failed and counts == {"source": 3*n, "comparison": n, "control": 5}
    emit({"kind": "summary", "counts": counts, "failed": failed, "source_stable": stable, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
