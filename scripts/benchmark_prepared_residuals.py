"""Matched timing, proof sizes, replay and independent inspection of prepared residual workloads."""
import argparse
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

from binomial.prepared_controls import controls
from binomial.prepared_methods import BATCH, measure
from binomial.prepared_workloads import SIZES, WORKLOAD_SCHEMA, all_workloads
from benchmark_binomial_distance import forbid_physical_lowering, require
from qeclang.constructions.records import canonical_json, to_dict
from qeclang.provenance import runtime_provenance

SCHEMA = "qeclang.prepared_residual_campaign.v1"
MODES = ("one_shot", "prepared", "batch")
REPEATS = 3


def save(directory, name, value):
    (directory / (name + ".json")).write_text(canonical_json(value) + "\n", encoding="ascii")


def condition(data, size, export):
    workload = {"schema": WORKLOAD_SCHEMA, "jobs": data["jobs"][:size]}
    expected = data["expected"][:size]
    row = {"kind": "condition", "case": data["name"], "size": size, "metadata": data["metadata"], "status": "error",
           "workload_sha256": sha256(canonical_json(workload).encode("ascii")).hexdigest(),
           "classifications": Counter(r["classification"] for r in expected), "observations": []}
    try:
        reference, timings = {}, {m: [] for m in MODES}
        for repeat in range(REPEATS):
            order = MODES[repeat:] + MODES[:repeat]
            for mode in order:
                result, receipt = measure(mode, data, workload, expected)
                timing = result.pop("nanoseconds")
                if mode not in reference:
                    reference[mode] = result
                require(result == reference[mode], "repeated method changed its scientific data or ledger")
                timings[mode].append(timing)
                row["observations"].append({"repeat": repeat, "mode": mode, "nanoseconds": timing})
                if export is not None and mode == "batch" and size == max(SIZES) and repeat == 0:
                    directory = export / data["name"]
                    directory.mkdir()
                    for label, value in (("manifest", to_dict(data["lift"])), ("distance", data["proof"]),
                                         ("workload", workload), ("receipt", receipt)):
                        save(directory, label, value)
        require(len({reference[m]["fact_digest"] for m in MODES}) == 1, "methods returned different facts")
        row.update(status="checked", methods=reference, medians_ns={
            mode: {phase: median(t[phase] for t in times) for phase in times[0]} for mode, times in timings.items()})
    except Exception as exc:
        row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts-dir", type=Path, help="fresh directory for full-size workload and replay files")
    args = parser.parse_args(argv)
    if args.artifacts_dir is not None:
        args.artifacts_dir.mkdir(parents=True, exist_ok=False)
    runtime, root = runtime_provenance(), Path(__file__).parent
    files = ("benchmark_prepared_residuals.py", "binomial/prepared_workloads.py", "binomial/prepared_methods.py",
             "binomial/prepared_controls.py", "binomial/residual_oracle.py", "binomial/residual_protocol.py",
             "benchmark_binomial_distance.py", "benchmark_abelian_binomials.py", "product_logical_oracle.py",
             "abelian_binomial_oracle.py")

    def hashes():
        return {f: sha256((root/f).read_bytes()).hexdigest() for f in files}
    scripts = hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row}, sort_keys=True,
                         allow_nan=False), flush=True)

    emit({"kind": "protocol", "sizes": SIZES, "modes": MODES, "repeats": REPEATS, "batch_limits": asdict(BATCH)})
    failed, conditions, checks = [], 0, 0
    for data in all_workloads():
        for size in SIZES:
            with forbid_physical_lowering():
                row = condition(data, size, args.artifacts_dir)
            emit(row)
            conditions += 1
            if row["status"] != "checked":
                failed.append([data["name"], size])
        if data["name"] == "rectangle_empty":
            for row in controls(data):
                emit(row)
                checks += 1
                if row["status"] != "checked":
                    failed.append(row["case"])
    stable = runtime == runtime_provenance() and scripts == hashes()
    valid = stable and not failed and conditions == 15 and checks == 9
    emit({"kind": "summary", "conditions": conditions, "controls": checks, "failed": failed,
          "source_stable": stable, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
