"""Validate anchored and unrestricted dimension counts without enumerating large pair spaces."""
import argparse
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

from benchmark_binomial_distance import require
from cyclic_rate.trials import DIVISOR, LIMITS, READER, observe
from qeclang.constructions.cyclic_rate import CyclicRateSpec, certify_cyclic_rate, check_cyclic_rate
from qeclang.provenance import runtime_provenance


SCHEMA = "qeclang.cyclic_rate_campaign.v1"
FOCAL = (CyclicRateSpec(24, 4, 4, 6), CyclicRateSpec(63, 5, 5, 28))


def controls():
    spec = FOCAL[0]
    proof = certify_cyclic_rate(spec, limits=LIMITS)
    require(proof["status"] == "certified", "reference population refused")
    overlap = sum(d["anchored"] for d in proof["domains"])
    require(overlap > proof["eligible_anchored_pairs"], "expected overlapping minimal divisor domains")
    altered = deepcopy(proof)
    altered["classes"][0]["k"] += 2
    for case, changed in (
        ("added_overlaps", {**proof, "eligible_anchored_pairs": overlap}),
        ("missing_domain", {**proof, "domains": proof["domains"][:-1]}),
        ("wrong_dimension", altered),
        ("changed_threshold", {**proof, "spec": replace(spec, min_k=7).to_dict()}),
    ):
        check = check_cyclic_rate(spec, changed, limits=READER)
        ok = check["status"] == "invalid_record" and check["eligible_pairs"] is None
        yield {"kind": "control", "case": case, "status": "checked" if ok else "error", "inspection": check}
    for field in ("max_steps", "max_supports", "max_groups", "max_products", "max_bits"):
        reader = replace(READER, **{field: 0})
        check = check_cyclic_rate(spec, proof, limits=reader)
        ok = check["status"] == "budget_exhausted" and check["eligible_pairs"] is None
        yield {"kind": "control", "case": field, "status": "checked" if ok else "error", "inspection": check}
    stopped = certify_cyclic_rate(spec, limits=replace(LIMITS, max_supports=proof["supports_examined"]-1))
    check = check_cyclic_rate(spec, stopped, limits=READER)
    ok = stopped["status"] == "budget_exhausted" and stopped["classes"] is None and check["status"] == "no_evidence"
    yield {"kind": "control", "case": "unissued_population", "status": "checked" if ok else "error",
           "result": stopped, "inspection": check}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="native orders one to three, order 24 and controls")
    args = parser.parse_args(argv)
    orders = (1, 2, 3) if args.smoke else (1, 2, 3, 4, 5, 6)
    focal = FOCAL[:1] if args.smoke else FOCAL
    root = Path(__file__).resolve().parent
    files = ("benchmark_cyclic_rate.py", "cyclic_rate/oracle.py", "cyclic_rate/trials.py",
             "cyclic_domain/oracle.py", "cyclic_quotient/physical_oracle.py", "cyclic_quotient/verification.py",
             "benchmark_binomial_distance.py")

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
            result = row["result"]
            census.update({k: result[k] for k in ("total_pairs", "anchored_pairs", "eligible_pairs",
                                                  "eligible_anchored_pairs", "supports_examined", "products")})
        elif row["kind"] == "focal":
            counts["domain_checks"] += len(row["domain_checks"])

    emit({"kind": "protocol", "smoke": args.smoke, "native_orders": orders, "native_min_k": 1,
          "focal": [s.to_dict() for s in focal], "producer": asdict(LIMITS), "independent_reader": asdict(READER),
          "divisor_policy": asdict(DIVISOR)})
    for order in orders:
        for a, b in product(range(order+1), repeat=2):
            emit(observe(CyclicRateSpec(order, a, b)))
    for spec in focal:
        emit(observe(spec, large=True))
    try:
        for row in controls():
            emit(row)
    except Exception as error:
        failed.append({"case": "control_setup", "reason": f"{type(error).__name__}: {error}"[:4096]})
    stable = runtime == runtime_provenance() and scripts == hashes()
    valid = (stable and not failed and counts["control"] == 10 and counts["focal"] == len(focal)
             and counts["census"] == sum((n+1)**2 for n in orders) and census["total_pairs"] == sum(4**n for n in orders)
             and census["anchored_pairs"] == sum((1+2**(n-1))**2 for n in orders))
    emit({"kind": "summary", "source_stable": stable, "valid_campaign": valid, "counts": counts,
          "census": census, "failed": failed})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
