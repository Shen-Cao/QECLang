"""Check domain distance ceilings against ordered physical codes and explicit logical witnesses."""
import argparse
from collections import Counter
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path

from benchmark_binomial_distance import require
from cyclic_domain.oracle import small_specs
from cyclic_quotient.publications import PUBLISHED
from divisor_bound.trials import CHART, LIMITS, READER, TARGET, observe
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
from qeclang.analysis.divisor_bound import certify_divisor_bound, check_divisor_bound, materialize_divisor_bound
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.experiments.study import _candidate
from qeclang.provenance import runtime_provenance


SCHEMA = "qeclang.divisor_bound_campaign.v1"


def controls():
    spec = CyclicDivisorSpec(4, 3, 2, 2)
    original = certify_divisor_bound(spec, target=TARGET, limits=LIMITS)
    require(original["upper_bound"] == TARGET, "expected equality at the threshold")
    for key, replacement in (("word", "0x0"), ("upper_bound", 1), ("multiplier", "0x0"), ("verdict", "ruled_out")):
        review = check_divisor_bound(spec, {**original, key: replacement}, target=TARGET, limits=READER)
        ok = review["status"] == "invalid_record" and review["upper_bound"] is None
        yield {"kind": "control", "case": "forged_"+key, "inspection": review, "status": "checked" if ok else "error"}
    for key in ("max_steps", "max_order"):
        review = check_divisor_bound(spec, original, target=TARGET, limits=replace(READER, **{key: 0}))
        ok = review["status"] == "budget_exhausted" and review["upper_bound"] is None
        yield {"kind": "control", "case": key, "inspection": review, "status": "checked" if ok else "error"}
    for name, source, domain in (
        ("unanchored", _candidate((2, 3), (0, 1), 4), spec),
        ("zero_dimension", _candidate((0,), (), 5), CyclicDivisorSpec(5, 1, 1, 0)),
    ):
        chart = certify_cyclic_quotient(source, limits=CHART)
        proof = certify_divisor_bound(domain, target=TARGET, limits=LIMITS)
        require(proof["status"] == "bounded" and chart["status"] == "certified", "missing control input")
        witness = materialize_divisor_bound(domain, proof, source, chart["certificate"], limits=CHART)
        ok = witness["status"] == "invalid_record" and witness["operator"] is witness["dual"] is None
        yield {"kind": "control", "case": name, "witness": witness, "status": "checked" if ok else "error"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="orders through four, published A3 and A4, and controls")
    args = parser.parse_args(argv)
    orders = (1, 2, 3, 4) if args.smoke else (1, 2, 3, 4, 5, 6)
    papers = PUBLISHED[2:4] if args.smoke else PUBLISHED
    root = Path(__file__).resolve().parent
    files = ("benchmark_divisor_bound.py", "divisor_bound/physical.py", "divisor_bound/trials.py",
             "cyclic_domain/oracle.py", "cyclic_quotient/physical_oracle.py", "cyclic_quotient/publications.py",
             "cyclic_quotient/verification.py", "benchmark_binomial_distance.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}

    runtime, scripts = runtime_provenance(), hashes()
    counts, failed = Counter(), []
    census = {key: Counter() for key in ("counts", "placements", "distances", "domains")}

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         sort_keys=True, allow_nan=False))
        if row["kind"] in ("protocol", "summary"):
            return
        counts[row["kind"]] += 1
        if row["status"] != "checked":
            failed.append({k: row.get(k) for k in ("kind", "spec", "case", "reason")})
        elif row["kind"] == "census":
            for key in ("counts", "placements", "distances"):
                census[key].update(row[key])
            domains = census["domains"]
            domains[row["result"]["status"]] += 1
            if not row["counts"]["members"]:
                domains["empty"] += 1
            elif row["counts"]["members"] == row["counts"]["no_logicals"]:
                domains["only_zero_dimension"] += 1
            elif row["result"]["verdict"] == "ruled_out":
                domains["nonvacuous_rejections"] += 1

    emit({"kind": "protocol", "smoke": args.smoke, "census_orders": orders, "target": TARGET,
          "publications": [p[0] for p in papers], "limits": asdict(LIMITS), "reader_limits": asdict(READER),
          "quotient_limits": asdict(CHART), "native_max_sites": 1024, "native_max_bits": 1_400_000})
    for order in orders:
        for inputs in small_specs(order):
            emit(observe("census", *inputs))
    for paper in papers:
        emit(observe("published", paper))
    if not args.smoke:
        emit(observe("repeated_root"))
    try:
        for row in controls():
            emit(row)
    except Exception as exc:
        failed.append({"kind": "control_setup", "reason": f"{type(exc).__name__}: {exc}"[:4096]})
    stable = runtime_provenance() == runtime and hashes() == scripts
    cases, pairs = (448, 630) if args.smoke else (1618, 9611)
    t = census["counts"]
    valid = (stable and not failed and counts["control"] == 8 and counts["published"] == len(papers)
             and counts["repeated_root"] == int(not args.smoke) and counts["census"] == cases and t["members"] == pairs
             and sum(census["distances"].values()) == pairs-t["no_logicals"] == t["materialized"]+t["without_bound"]
             and t["materialized"] == sum(census["placements"].values()) == t["tight"]+t["loose"])
    emit({"kind": "summary", "valid_campaign": valid, "source_stable": stable,
          "counts": counts, "census": census, "failed": failed})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
