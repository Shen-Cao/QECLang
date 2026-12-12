"""Compose checked unit-orbit coverage and measure the rate-constrained cyclic maximum."""
import argparse
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

from benchmark_binomial_distance import require
from cyclic_quotient.verification import timed
from qeclang.constructions.cyclic_rate import CyclicRateSpec
from qeclang.experiments.rate_optimum import RateOptimumLimits, certify_rate_optimum, check_rate_optimum
from qeclang.provenance import runtime_provenance
from rate_optimum.images import verify_images
from rate_optimum.stages import COVERAGE, SCREEN, evaluate, save, screen, selected_member, totals


SCHEMA = "qeclang.rate_optimum_campaign.v1"
LIMITS = RateOptimumLimits()
SMOKE = CyclicRateSpec(6, 2, 4, 2)
FOCAL = CyclicRateSpec(63, 5, 5, 28)


def _compose(directory, spec, initial, evidence, target):
    row = {"kind": "optimum", "nanoseconds": Counter()}
    proof = timed(row, "composition", certify_rate_optimum, spec, initial, list(evidence.values()), limits=LIMITS)
    row["artifact"], saved = save(directory / "optimum.json", proof)
    review = timed(row, "inspection", check_rate_optimum, spec, saved, target=target, limits=LIMITS)
    require(review["status"] == "checked" and review["result_status"] == "optimal" and
            review["verdict"] == "attained", "joined optimum did not pass independent inspection")
    fields = ("maximum", "best_group", "best_source", "best_index", "remaining_pairs", "remaining_anchored_pairs",
              "groups", "reader_usage", "dimension_bounds", "attaining_anchored_pairs", "attaining_pairs")
    row.update({k: review[k] for k in fields})
    construction, parameters = selected_member(evidence, review)
    row["selected"], _ = save(directory / "selected.json", construction)
    row.update(status="checked", selected_parameters=parameters)
    return row, saved


def _controls(spec, initial, evidence, proof, target):
    row = {"kind": "controls", "nanoseconds": Counter(), "omitted_group": proof["best_group"]}
    subset = [item for i, item in evidence.items() if i != proof["best_group"]]
    partial = timed(row, "partial", certify_rate_optimum, spec, initial, subset, limits=LIMITS)
    check = timed(row, "partial_reader", check_rate_optimum, spec, partial, target=target, limits=LIMITS)
    require(check["status"] == "checked" and check["verdict"] == "unresolved" and check["maximum"] is None,
            "incomplete evidence claimed a target decision")
    row["partial"] = {k: check[k] for k in ("result_status", "verdict", "lower_bound", "upper_bound", "maximum")}
    first, *others = proof["evidence"]
    altered = {**proof, "evidence": [{**first, "maximum": 0}, *others]}
    refused = timed(row, "forged_reader", check_rate_optimum, spec, altered, target=target, limits=LIMITS)
    require(refused["status"] == "invalid_record" and refused["maximum"] is None,
            "altered coverage acquired a maximum")
    return {**row, "altered_evidence": refused["status"], "status": "checked"}


def campaign(directory, smoke, emit):
    spec, target = (SMOKE, 4) if smoke else (FOCAL, 9)
    artifact, _ = save(directory / "spec.json", spec.to_dict())
    emit({"kind": "protocol", "smoke": smoke, "spec": spec.to_dict(), "target": target, "artifact": artifact,
          "screen_limits": asdict(SCREEN), "coverage_limits": asdict(COVERAGE), "join_limits": asdict(LIMITS)})
    first, initial = screen(directory, spec, target)
    emit(first)
    evidence, rows = {}, []
    for number, group in enumerate(first["groups"]):
        if group["verdict"] != "unresolved":
            continue
        row, evidence[number] = evaluate(directory, number, group)
        rows.append(row)
        emit(row)
    require(len(evidence) == (1 if smoke else 7), "unexpected number of unresolved screen groups")
    optimum, proof = _compose(directory, spec, initial, evidence, target)
    emit(optimum)
    observation = {"kind": "images", "nanoseconds": Counter()}
    images = timed(observation, "reconstruction", verify_images, spec, initial, evidence)
    greatest = max(map(int, images["surviving_anchored_histogram"]))
    require(greatest == optimum["maximum"] >= target, "direct image accounting differs from the joined maximum")
    require(optimum["attaining_anchored_pairs"] == images["surviving_anchored_histogram"][str(greatest)]
            and optimum["attaining_pairs"] == images["surviving_total_histogram"][str(greatest)],
            "direct image accounting differs from the disjoint proof count")
    emit({**observation, "status": "checked", **images})
    emit(_controls(spec, initial, evidence, proof, target))
    return {"covered_unit_groups": len(evidence), "work_totals": totals(rows), "maximum": greatest,
            "attaining_anchored_pairs": images["surviving_anchored_histogram"][str(greatest)],
            "attaining_pairs": images["surviving_total_histogram"][str(greatest)]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path, help="fresh directory for standalone proof JSON")
    parser.add_argument("--smoke", action="store_true", help="use the order-six unequal-weight control")
    args = parser.parse_args(argv)
    try:
        args.output_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        parser.error("--output-dir must be a fresh directory")
    root = Path(__file__).resolve().parent
    files = ("benchmark_rate_optimum.py", "rate_optimum/images.py", "rate_optimum/stages.py",
             "benchmark_binomial_distance.py", "rate_screen/oracle.py", "cyclic_domain/oracle.py",
             "cyclic_rate/oracle.py", "cyclic_quotient/verification.py", "cyclic_quotient/physical_oracle.py",
             "divisor_bound/physical.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}

    runtime, scripts = runtime_provenance(), hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         sort_keys=True, allow_nan=False), flush=True)

    try:
        summary = campaign(args.output_dir, args.smoke, emit)
    except Exception as exc:
        summary = {"failure": f"{type(exc).__name__}: {exc}"[:4096]}
    stable = runtime == runtime_provenance() and scripts == hashes()
    valid = stable and "failure" not in summary
    emit({"kind": "summary", "source_stable": stable, "valid_campaign": valid, **summary})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
