"""Match cyclic divisor domains to literal supports, native ranks and published lifts."""
import argparse
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

from benchmark_binomial_distance import require
from cyclic_domain.oracle import small_specs
from cyclic_domain.trials import LIMITS, READER, observe, policies
from cyclic_quotient.publications import PUBLISHED
from qeclang.constructions.cyclic_domain import (
    CyclicDivisorSpec, build_cyclic_domain, certify_cyclic_choice, check_cyclic_choice,
)
from qeclang.provenance import runtime_provenance


SCHEMA = "qeclang.cyclic_domain_campaign.v1"
# Per order: specifications, empty domains, admitted pairs, endpoint certificates.
EXPECTED = ((16, 6, 10, 10), (54, 26, 35, 33), (128, 78, 124, 75), (250, 154, 461, 148),
            (288, 188, 1660, 175), (882, 616, 7321, 458))


def controls():
    spec = CyclicDivisorSpec(6, 3, 2, 2)
    domain = build_cyclic_domain(spec, limits=LIMITS)
    proof = certify_cyclic_choice(domain, 1)
    require(proof["status"] == "certified", "control choice setup failed")
    foreign = certify_cyclic_choice(domain, 2)
    for name, changes in (
        ("wrong_index", {"index": 2}), ("wrong_population", {"size": proof["size"]+1}),
        ("overstated_floor", {"dimension_floor": 4}),
        ("swapped_chart", {"chart_certificate": foreign["chart_certificate"]}),
    ):
        review = check_cyclic_choice(spec, {**proof, **changes}, limits=READER)
        ok = review["status"] == "invalid_record" and review["k"] is None
        yield {"kind": "control", "case": name, "inspection": review, "status": "checked" if ok else "error"}
    for key in ("max_half_tuples", "max_steps", "max_chart_steps"):
        review = check_cyclic_choice(spec, proof, limits=replace(READER, **{key: 0}))
        ok = review["status"] == "budget_exhausted" and review["k"] is None
        yield {"kind": "control", "case": key, "inspection": review, "status": "checked" if ok else "error"}
    refused = build_cyclic_domain(spec, limits=replace(LIMITS, max_chart_steps=0))
    result = certify_cyclic_choice(refused, 1)
    review = check_cyclic_choice(spec, result, limits=READER)
    ok = result["status"] == "budget_exhausted" and review["status"] == "no_evidence" and review["k"] is None
    yield {"kind": "control", "case": "unissued_chart", "receipt": result, "inspection": review,
           "status": "checked" if ok else "error"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="orders one to three, A3, A4 and refusal controls")
    args = parser.parse_args(argv)
    orders = (1, 2, 3) if args.smoke else (1, 2, 3, 4, 5, 6)
    papers = PUBLISHED[2:4] if args.smoke else PUBLISHED
    root = Path(__file__).resolve().parent
    files = ("benchmark_cyclic_domain.py", "cyclic_domain/oracle.py", "cyclic_domain/trials.py",
             "cyclic_quotient/physical_oracle.py", "cyclic_quotient/publications.py",
             "cyclic_quotient/verification.py", "benchmark_binomial_distance.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}

    scripts, runtime = hashes(), runtime_provenance()
    failed, counts = [], Counter()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         sort_keys=True, allow_nan=False))
        if row["kind"] not in ("protocol", "summary"):
            counts[row["kind"]] += 1
            if row["status"] != "checked":
                failed.append({k: row.get(k) for k in ("case", "kind", "spec", "reason")})

    emit({"kind": "protocol", "smoke": args.smoke, "orders": orders, "publications": [p[0] for p in papers],
          "native_max_sites": 1024, "native_max_bits": 1_400_000, "published_single_support_cap": 15_000_000,
          "census_certificate_indices": "first_and_last_distinct", **policies()})
    census = {}
    for order in orders:
        specs = empty = pairs = certificates = 0
        for inputs in small_specs(order):
            row = observe("census", *inputs)
            emit(row)
            specs += 1
            empty += int(row.get("size") == 0)
            pairs += sum(row["native_dimensions"].values())
            certificates += len(row["choices"])
        census[order] = (specs, empty, pairs, certificates)
        if census[order] != EXPECTED[order-1]:
            failed.append({"kind": "census_coverage", "order": order})
    for paper in papers:
        emit(observe("published", paper))
    if not args.smoke:
        emit(observe("repeated_root"))
    try:
        for row in controls():
            emit(row)
    except Exception as exc:
        failed.append({"kind": "control_setup", "reason": f"{type(exc).__name__}: {exc}"[:4096]})
    stable = runtime_provenance() == runtime and scripts == hashes()
    valid = (stable and not failed and counts["control"] == 8 and counts["published"] == len(papers)
             and counts["repeated_root"] == int(not args.smoke))
    emit({"kind": "summary", "valid_campaign": valid, "source_stable": stable, "counts": counts,
          "census": census, "census_fields": ["domains", "empty", "native_pairs", "receipts"], "failed": failed})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
