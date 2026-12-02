"""Independent physical quotient-coordinate census and published generalized bicycle controls."""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

from cyclic_quotient.controls import controls, large
from cyclic_quotient.physical_oracle import sites
from cyclic_quotient.publications import PRIMARY, PUBLISHED
from cyclic_quotient.verification import LIMITS, finite
from qeclang.provenance import runtime_provenance

SCHEMA = "qeclang.cyclic_quotient_campaign.v1"


def main():
    runtime, root = runtime_provenance(), Path(__file__).parent
    files = ("benchmark_cyclic_quotient.py", "cyclic_quotient/controls.py", "cyclic_quotient/physical_oracle.py",
             "cyclic_quotient/publications.py", "cyclic_quotient/verification.py", "benchmark_binomial_distance.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}
    scripts = hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row}, sort_keys=True,
                         allow_nan=False), flush=True)

    emit({"kind": "protocol", "limits": asdict(LIMITS), "all_seed_orders": [1, 2, 3, 4],
          "asymmetric_masks": ["0x51", "0xb"], "published_source": PRIMARY, "published_cases": PUBLISHED})
    counts, residual_counts, synthesis_counts, failed = Counter(), Counter(), Counter(), []

    def record(row):
        emit(row)
        name = row["case"] if row["kind"] == "source" else row["kind"]
        counts[name] += 1
        if row["kind"] == "source":
            residual_counts[name] += sum(row["residuals"].values())
            synthesis_counts[name] += sum(row["syntheses"].values())
        if row["status"] != "checked":
            failed.append({"case": row["case"], "order": row.get("order"), "a": row.get("a"), "b": row.get("b")})

    for order in range(1, 5):
        for a in range(1 << order):
            for b in range(1 << order):
                record(finite("small", order, tuple(sites(a)), tuple(sites(b))))
    record(finite("asymmetry", 7, tuple(sites(0x51)), tuple(sites(0x0b))))
    for paper in PUBLISHED:
        _, order, _, a, b, _ = paper
        record(finite("published", order, tuple(sorted((-i) % order for i in a)), b, paper=paper))
    record(large())
    try:
        for row in controls():
            record(row)
    except Exception as exc:
        failed.append({"case": "control_setup", "reason": str(exc)[:4096]})
    stable = scripts == hashes() and runtime == runtime_provenance()
    complete = (counts == {"small": 340, "asymmetry": 1, "published": 6, "large": 1, "control": 13}
                and residual_counts == {"small": 139808, "asymmetry": 32768, "published": 48}
                and synthesis_counts["published"] == 48)
    valid = stable and not failed and complete
    emit({"kind": "summary", "counts": counts, "residual_counts": residual_counts, "synthesis_counts": synthesis_counts,
          "failed": failed, "source_stable": stable, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
