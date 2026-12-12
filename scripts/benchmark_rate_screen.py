"""Check cyclic domain screening by literal finite distances and physical unit substitutions."""
import argparse
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_quotient.verification import timed
from cyclic_rate.oracle import focal
from qeclang.constructions.cyclic_rate import CyclicRateSpec
from qeclang.constructions.records import canonical_json
from qeclang.experiments.rate_screen import RateScreenLimits, check_rate_screen, screen_cyclic_rate
from qeclang.provenance import runtime_provenance
from rate_screen.oracle import count_union, finite
from rate_screen.transport import PHYSICAL, samples


SCHEMA = "qeclang.rate_screen_campaign.v1"
FOCAL = (CyclicRateSpec(24, 4, 4, 6), CyclicRateSpec(63, 5, 5, 28))
LIMITS = RateScreenLimits()
READER = replace(LIMITS, rate=replace(LIMITS.rate, max_order=63, max_supports=600_000),
                 bound=replace(LIMITS.bound, max_candidates=0))
FACTS = ("target", "verdict", "upper_bound", "positive_pairs", "positive_anchored_pairs",
         "remaining_pairs", "remaining_anchored_pairs")


def _screen(row, spec, target, limits):
    result = row["result"] = timed(row, "producer", screen_cyclic_rate, spec, target=target, limits=limits)
    require(result["status"] == "screened", "screen refused: " + str(result["reason"]))
    wire = canonical_json(result)
    row["receipt_bytes"] = len(wire.encode())
    review = row["inspection"] = timed(row, "reader", check_rate_screen, spec, json.loads(wire),
                                      target=target, limits=READER)
    require(review["status"] == "checked" and all(review[k] == result[k] for k in FACTS),
            "independently checked populations or ceilings differ")
    for old, checked in zip(result["groups"], review["groups"], strict=True):
        require(all(old[k] == checked[k] for k in ("representative", "maps", "upper_bound", "verdict")),
                "reader changed the certified domain correspondence")
    return result


def observe(spec, *, large=False, target=3, limits=LIMITS):
    row = {"kind": "focal" if large else "census", "spec": spec.to_dict(), "target": target,
           "status": "error", "nanoseconds": Counter()}
    try:
        with forbid_physical_lowering():
            result = _screen(row, spec, target, limits)
        if large:
            pairs = timed(row, "cyclic_rows", focal, spec)[2]
            counts, ceilings = timed(row, "weighted_union", count_union, spec, result, pairs)
            row["counts"] = counts
            row["samples"] = timed(row, "physical_transport", samples, spec, result)
            groups = result["groups"]
            require((len(ceilings), len(groups), sum(g["verdict"] == "ruled_out" for g in groups))
                    == {24: (2, 2, 1), 63: (38, 9, 2)}[spec.order], "unexpected focal group coverage")
        else:
            row["oracle"] = timed(row, "physical_oracle", finite, spec, result)
        row["status"] = "checked"
    except Exception as exc:
        row["reason"] = f"{type(exc).__name__}: {exc}"[:4096]
    return row


def controls():
    spec = FOCAL[0]
    result = screen_cyclic_rate(spec, target=9, limits=LIMITS)
    require(result["status"] == "screened", "missing overlap control")
    invalid = deepcopy(result)
    invalid["groups"][0]["maps"][0][1] = 0
    unresolved = sum(d["anchored"] for d in result["census"]["domains"] if d["divisor"] == "0xf")
    require(unresolved > result["remaining_anchored_pairs"], "missing overlap with rejected domain")
    for name, proposal, target in (
        ("nonunit", invalid, 9), ("wrong_target", result, 8),
        ("double_counted_overlap", {**result, "remaining_anchored_pairs": unresolved}, 9),
        ("missing_group", {**result, "groups": result["groups"][:-1]}, 9),
    ):
        review = check_rate_screen(spec, proposal, target=target, limits=READER)
        ok = review["status"] == "invalid_record" and review["remaining_pairs"] is None
        yield {"kind": "control", "case": name, "status": "checked" if ok else "error", "inspection": review}
    for key in ("max_action_steps", "max_class_steps"):
        review = check_rate_screen(spec, result, target=9, limits=replace(READER, **{key: 0}))
        ok = review["status"] == "budget_exhausted" and review["remaining_pairs"] is None
        yield {"kind": "control", "case": key, "status": "checked" if ok else "error", "inspection": review}
    policy = replace(LIMITS, bound=replace(LIMITS.bound, max_steps=0))
    fallback = observe(CyclicRateSpec(4, 2, 2), limits=policy)
    if fallback["status"] == "checked" and fallback["result"]["upper_bound"] != 8:
        fallback.update(status="error", reason="a refused bound strengthened the physical-width ceiling")
    yield {**fallback, "kind": "control", "case": "no_bound_budget"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="orders through three, order 24 and controls")
    args = parser.parse_args(argv)
    orders = (1, 2, 3) if args.smoke else (1, 2, 3, 4, 5)
    specs = FOCAL[:1] if args.smoke else FOCAL
    root = Path(__file__).resolve().parent
    files = ("benchmark_rate_screen.py", "rate_screen/oracle.py", "rate_screen/transport.py",
             "benchmark_binomial_distance.py", "cyclic_domain/oracle.py", "cyclic_rate/oracle.py",
             "divisor_bound/physical.py", "cyclic_quotient/verification.py", "cyclic_quotient/physical_oracle.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}

    runtime, scripts = runtime_provenance(), hashes()
    counts, census, failed = Counter(), Counter(), []

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         sort_keys=True, allow_nan=False))
        if row["kind"] in ("protocol", "summary"):
            return
        counts[row["kind"]] += 1
        if row["status"] != "checked":
            failed.append({k: row.get(k) for k in ("case", "spec", "reason")})
        elif row["kind"] == "census":
            census[row["result"]["verdict"]] += 1
            census.update(physical_pairs=row["oracle"]["physical_pairs"], attain_target=row["oracle"]["attain_target"],
                          positive_pairs=row["result"]["positive_pairs"], remaining_pairs=row["result"]["remaining_pairs"])
        elif row["kind"] == "focal":
            counts["samples"] += len(row["samples"])

    emit({"kind": "protocol", "smoke": args.smoke, "orders": orders, "small_target": 3, "focal_target": 9,
          "focal": [s.to_dict() for s in specs], "limits": asdict(LIMITS), "reader_limits": asdict(READER),
          "physical_limits_per_map": asdict(PHYSICAL)})
    for n in orders:
        for a, b in product(range(n+1), repeat=2):
            emit(observe(CyclicRateSpec(n, a, b)))
    for spec in specs:
        emit(observe(spec, target=9, large=True))
    try:
        for row in controls():
            emit(row)
    except Exception as exc:
        failed.append({"case": "control_setup", "reason": f"{type(exc).__name__}: {exc}"[:4096]})
    stable = runtime == runtime_provenance() and scripts == hashes()
    valid = (stable and not failed and counts["census"] == sum((n+1)**2 for n in orders)
             and census["physical_pairs"] == sum(4**n for n in orders) and counts["control"] == 7
             and counts["focal"] == len(specs) and counts["samples"] == (6 if args.smoke else 120))
    emit({"kind": "summary", "source_stable": stable, "valid_campaign": valid, "counts": counts,
          "census": census, "failed": failed})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
