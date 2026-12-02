"""Physical and shift-orbit audits of compact full cyclic CSS distance receipts."""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

from cyclic_quotient.coset_trial import FAMILY_ORDERS, family
from cyclic_quotient.distance_controls import controls
from cyclic_quotient.distance_trial import CAPPED, LIMITS, trial
from cyclic_quotient.physical_oracle import sites
from cyclic_quotient.publications import PUBLISHED
from qeclang.provenance import runtime_provenance

SCHEMA = "qeclang.cyclic_distance_campaign.v1"
COMPRESSED = (6, 12, 30, 63, 126)


def main():
    runtime, root = runtime_provenance(), Path(__file__).parent
    files = ("benchmark_cyclic_distance.py", "cyclic_quotient/distance_controls.py", "cyclic_quotient/distance_trial.py",
             "cyclic_quotient/distance_oracle.py", "cyclic_quotient/coset_trial.py", "cyclic_quotient/physical_oracle.py",
             "cyclic_quotient/publications.py", "cyclic_quotient/verification.py", "benchmark_binomial_distance.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}
    scripts = hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row}, sort_keys=True,
                         allow_nan=False), flush=True)

    emit({"kind": "protocol", "ordinary_limits": asdict(LIMITS), "limited_coverage": asdict(CAPPED),
          "small_orders": [1, 2, 3, 4], "uncompressed_family": FAMILY_ORDERS, "compressed_family": COMPRESSED})
    counts, failed = Counter(), []

    def record(row):
        emit(row)
        counts[row["case"] if row["kind"] == "source" else row["kind"]] += 1
        if row["status"] != "checked":
            failed.append({k: row.get(k) for k in ("case", "order", "a", "b")})

    for order in range(1, 5):
        for a in range(1 << order):
            for b in range(1 << order):
                record(trial("census", order, tuple(sites(a)), tuple(sites(b))))
    for order in FAMILY_ORDERS:
        record(trial("no_compression", order, *family(order), compare=True))
    for order in COMPRESSED:
        record(trial("period_three", order, (0, order-2, order-1), (0, 1, 3, 4), compare=True))
    record(trial("mixed_periods", 6, (0, 4), (0, 1, 2, 3), compare=True))
    record(trial("nonreciprocal", 7, (0, 4, 6), (0, 2, 3, 4), compare=True))
    _, order, _, a, b, _ = PUBLISHED[1]
    record(trial("published_a2", order, tuple(sorted((-i) % order for i in a)), b, capped=True))
    record(trial("repeated_root", 128, (0, 16), (0, 1, 3, 16, 17, 19), capped=True))
    try:
        for row in controls():
            record(row)
    except Exception as exc:
        record({"kind": "control", "case": "control_setup", "status": "error", "reason": str(exc)[:4096]})
    stable = runtime == runtime_provenance() and scripts == hashes()
    valid = stable and not failed and counts == {
        "census": 340, "no_compression": 10, "period_three": 5, "mixed_periods": 1, "nonreciprocal": 1,
        "published_a2": 1, "repeated_root": 1, "control": 14}
    emit({"kind": "summary", "counts": counts, "failed": failed, "source_stable": stable, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
