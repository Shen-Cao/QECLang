"""Compare minimum stabilizer supports with signed groups and raw cyclic subsets."""
import argparse
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path

from benchmark_binomial_distance import require
from qeclang.analysis.stabilizer_support import (
    certify_support_comparison, certify_support_profile, check_support_comparison, check_support_profile,
)
from qeclang.provenance import runtime_provenance
from stabilizer_support.trials import LIMITS, READER, REFERENCE, SPEC, cases, observe, z_only


SCHEMA = "qeclang.stabilizer_support_campaign.v1"


def controls():
    left, right = z_only(6, 7, 56), z_only(6, 7, 28)
    profile = certify_support_profile(left, limits=LIMITS)
    require(profile["status"] == "certified", "profile control did not complete")
    for field, value in (("supports", [["0x7", 1]]), ("multiplicity", 1), ("intersections", [[1, 1]])):
        check = check_support_profile(left, {**profile, field: value}, limits=READER)
        ok = check["status"] == "invalid_record" and check["minimum_weight"] is None
        yield {"kind": "control", "case": "changed_"+field, "inspection": check, "status": "checked" if ok else "error"}
    comparison = certify_support_comparison(left, right, limits=LIMITS)
    require(comparison["status"] == "inequivalent", "expected a negative comparison control")
    altered = deepcopy(comparison)
    altered["left"]["intersections"] = [[1, 1]]
    altered.update(status="unresolved", reason="matching_invariants")
    check = check_support_comparison(left, right, altered, limits=READER)
    yield {"kind": "control", "case": "forged_match", "inspection": check,
           "status": "checked" if check["status"] == "invalid_record" and check["left"] is None else "error"}
    for resource, cap in (("max_pairs", 1), ("max_words", 5), ("max_table_entries", 1)):
        check = check_support_comparison(left, right, comparison, limits=replace(READER, **{resource: cap}))
        ok = check["status"] == "budget_exhausted" and check["result_status"] is None
        yield {"kind": "control", "case": "reader_"+resource, "inspection": check, "status": "checked" if ok else "error"}
    for resource, cap in (("max_pairs", 1), ("max_words", 5), ("max_supports", 1)):
        refusal = certify_support_comparison(left, right, limits=replace(LIMITS, **{resource: cap}))
        ok = refusal["status"] == "budget_exhausted" and refusal["left"] is refusal["right"] is None
        yield {"kind": "control", "case": "producer_"+resource, "result": refusal, "status": "checked" if ok else "error"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="use only small sources through order three and controls")
    args = parser.parse_args(argv)
    orders = (1, 2, 3) if args.smoke else (1, 2, 3, 4)
    root = Path(__file__).resolve().parent
    files = ("benchmark_stabilizer_support.py", "stabilizer_support/oracle.py", "stabilizer_support/trials.py",
             "cyclic_quotient/physical_oracle.py", "cyclic_quotient/publications.py",
             "cyclic_quotient/verification.py", "benchmark_binomial_distance.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}

    runtime, scripts = runtime_provenance(), hashes()
    counts, census, failed = Counter(), Counter(), []

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         sort_keys=True, allow_nan=False))
        if row["kind"] not in ("source", "control"):
            return
        counts[row["case"] if row["kind"] == "source" else "control"] += 1
        if row["status"] != "checked":
            failed.append({k: row.get(k) for k in ("case", "order", "a", "b", "reason")})
        elif row["case"] == "census":
            profile = row["reference"]
            census.update(signed_elements=(1 << (profile["n"]-profile["k"]))-1,
                          minimum_elements=profile["multiplicity"], distinct_supports=len(profile["supports"]),
                          pairs=sum(v for _, v in profile["intersections"]),
                          pure_words=row["result"]["usage"]["words"])

    emit({"kind": "protocol", "smoke": args.smoke, "orders": orders, "limits": asdict(LIMITS),
          "reader_limits": asdict(READER), "domain": SPEC.to_dict(), "indices": [] if args.smoke else list(REFERENCE)})
    for case in cases(orders):
        emit(observe(*case))
    if not args.smoke:
        emit(observe("a3"))
    try:
        for row in controls():
            emit(row)
    except Exception as exc:
        failed.append({"case": "control_setup", "reason": f"{type(exc).__name__}: {exc}"[:4096]})
    stable = runtime == runtime_provenance() and scripts == hashes()
    expected = {"control": 10, "census": 84 if args.smoke else 340, "free": 1, "bell": 1,
                "five": 1, "steane": 1, "shor": 1, "triples": 1, "inconclusive": 1}
    if not args.smoke:
        expected["a3"] = 1
    valid = stable and counts == expected and not failed
    emit({"kind": "summary", "counts": counts, "census": census, "failed": failed,
          "source_stable": stable, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
