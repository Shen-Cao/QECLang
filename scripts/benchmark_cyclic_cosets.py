"""Compare a tail-biting coset trellis with literal distinct physical boundaries and reverse replay."""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

from cyclic_quotient.coset_controls import controls, rotation
from cyclic_quotient.coset_trial import FAMILY_ORDERS, POLICY, family, measure_source
from cyclic_quotient.physical_oracle import sites
from cyclic_quotient.publications import PRIMARY, PUBLISHED
from qeclang.provenance import runtime_provenance

SCHEMA = "qeclang.cyclic_coset_campaign.v1"


def main():
    runtime, root = runtime_provenance(), Path(__file__).parent
    files = ("benchmark_cyclic_cosets.py", "cyclic_quotient/coset_controls.py", "cyclic_quotient/coset_trial.py",
             "cyclic_quotient/physical_oracle.py", "cyclic_quotient/publications.py", "cyclic_quotient/verification.py",
             "benchmark_binomial_distance.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}
    scripts = hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         sort_keys=True, allow_nan=False), flush=True)

    emit({"kind": "protocol", "limits": asdict(POLICY), "small_orders": [1, 2, 3, 4],
          "short_span_family": FAMILY_ORDERS, "gray_oracle_max_order": 13, "paper": PRIMARY})
    source_counts, class_counts, failures = Counter(), Counter(), []

    def record(row):
        emit(row)
        key = row["case"] if row["kind"] == "source" else row["kind"]
        source_counts[key] += 1
        class_counts[key] += len(row.get("classes", []))
        if row["status"] != "checked":
            failures.append({k: row.get(k) for k in ("case", "a", "b", "order")})

    for order in range(1, 5):
        for a in range(1 << order):
            for b in range(1 << order):
                record(measure_source("small", order, tuple(sites(a)), tuple(sites(b))))
    for order in FAMILY_ORDERS:
        result = measure_source("short_span", order, *family(order))
        record(result)
        if order == 12:
            shifted = measure_source("rotated", order, *family(order, shift_a=5, shift_b=3))
            record(shifted)
            try:
                record(rotation(result, shifted))
            except Exception as exc:
                record({"kind": "control", "case": "rotated_cosets", "status": "error", "reason": str(exc)[:4096]})
    for code, order, k, a, b, distance in PUBLISHED[1:3]:
        record(measure_source("published", order, tuple(sorted((-i) % order for i in a)), b,
                              published={"id": code, "reported_k": k, "reported_distance": distance}))
    try:
        for row in controls():
            record(row)
    except Exception as exc:
        record({"kind": "control", "case": "control_setup", "status": "error", "reason": str(exc)[:4096]})
    stable = scripts == hashes() and runtime == runtime_provenance()
    valid = stable and not failures and source_counts == {
        "small": 340, "short_span": 10, "rotated": 1, "published": 2, "control": 11} and class_counts == {
        "small": 2576, "short_span": 60, "rotated": 6, "published": 12, "control": 0}
    emit({"kind": "summary", "source_counts": source_counts, "class_counts": class_counts,
          "failed": failures, "source_stable": stable, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
