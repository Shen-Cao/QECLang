"""Check search and standalone maximum-distance proofs on finite cyclic domains."""
import argparse
from collections import Counter
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path

from benchmark_binomial_distance import require
from cyclic_domain.oracle import small_specs
from domain_optimum.oracle import contrasting_cases, published
from domain_optimum.trials import LIMITS, ONE_REGION, READER, observe, small
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.experiments.domain_optimum import check_domain_optimum, check_domain_search, optimize_cyclic_domain
from qeclang.provenance import runtime_provenance


SCHEMA = "qeclang.domain_optimum_campaign.v1"


def controls():
    spec = CyclicDivisorSpec(4, 3, 2, 2)
    result = optimize_cyclic_domain(spec, index=0, limits=LIMITS)
    require(result["status"] == "bounded", "expected a strict gap on the order-four control")
    for key, value in (("maximum", 2), ("upper_bound", 2), ("index", 1), ("size", 1)):
        review = check_domain_search(spec, {**result, key: value}, limits=READER)
        ok = review["status"] == "invalid_record" and review["maximum"] is None
        yield {"kind": "control", "case": "altered_"+key, "inspection": review, "status": "checked" if ok else "error"}
    for stage in ("domain", "bound"):
        policy = replace(READER, **{stage: replace(getattr(READER, stage), max_steps=0)})
        review = check_domain_optimum(spec, result["proof"], limits=policy)
        ok = review["status"] == "budget_exhausted" and review["maximum"] is None
        yield {"kind": "control", "case": stage+"_refusal", "inspection": review, "status": "checked" if ok else "error"}


def cases(smoke):
    for order in range(1, 4 if smoke else 5):
        for inputs in small_specs(order):
            yield small("census", inputs)
    for inputs in contrasting_cases():
        yield small("mixed" if inputs[0][1] == 1 else "varying", inputs)
    if not smoke:
        # The automatic policy receives no construction, published index or trial feedback.
        yield observe("a3_automatic", CyclicDivisorSpec(24, 9, 4, 4))
        spec, ref = published("A3")
        yield observe("a3_indexed", spec, reference=ref, index=ref["index"])
        spec, ref = published("A2")
        yield observe("a2_indexed", spec, reference=ref, index=ref["index"])
        yield observe("a2_one_region", spec, reference=ref, index=ref["index"], limits=ONE_REGION)
        yield observe("repeated_root", CyclicDivisorSpec(512, (1 << 256) | 1, 4, 4), index=0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="small orders through three and the order-six controls")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parent
    files = ("benchmark_domain_optimum.py", "domain_optimum/oracle.py", "domain_optimum/trials.py",
             "cyclic_domain/oracle.py", "divisor_bound/physical.py", "cyclic_quotient/physical_oracle.py",
             "cyclic_quotient/publications.py", "cyclic_quotient/verification.py", "benchmark_binomial_distance.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}

    runtime, scripts = runtime_provenance(), hashes()
    counts, failed = Counter(), []
    census = {"population": Counter(), "maximum": Counter(), "status": Counter(), "members": 0}

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         sort_keys=True, allow_nan=False))
        if row["kind"] not in ("domain", "control"):
            return
        counts["control" if row["kind"] == "control" else row["case"]] += 1
        if row["status"] != "checked":
            failed.append({k: row.get(k) for k in ("case", "spec", "reason")})
        elif row["case"] == "census":
            exact = row["oracle"]
            census["population"][exact["population"]] += 1
            census["status"][row["result"]["status"]] += 1
            census["members"] += exact["size"]
            if exact["maximum"] is not None:
                census["maximum"][str(exact["maximum"])] += 1

    emit({"kind": "protocol", "smoke": args.smoke, "search": asdict(LIMITS),
          "a2_one_region": asdict(ONE_REGION), "reader": asdict(READER),
          "census_max_order": 3 if args.smoke else 4, "indexed_cases": {} if args.smoke else
          {"a3_indexed": 29973, "a2_indexed": 34, "a2_one_region": 34, "repeated_root": 0}})
    try:
        for row in cases(args.smoke):
            emit(row)
        for row in controls():
            emit(row)
    except Exception as exc:
        failed.append({"case": "setup", "reason": f"{type(exc).__name__}: {exc}"[:4096]})
    expected = {"census": 198 if args.smoke else 448, "mixed": 1, "varying": 1, "control": 6}
    if not args.smoke:
        expected.update(a3_automatic=1, a3_indexed=1, a2_indexed=1, a2_one_region=1, repeated_root=1)
    stable = runtime == runtime_provenance() and scripts == hashes()
    valid = stable and not failed and counts == expected and census["members"] == (169 if args.smoke else 630)
    emit({"kind": "summary", "source_stable": stable, "valid_campaign": valid,
          "failed": failed, "counts": counts, "census": census})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
