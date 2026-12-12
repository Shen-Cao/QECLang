"""Audit cyclic affine coverage, transported histograms and finite-domain maxima."""
import argparse
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path

from benchmark_binomial_distance import require
from cyclic_domain.oracle import small_specs
from cyclic_quotient.verification import timed
from domain_coverage.oracle import PHYSICAL, a2_rows, finite
from domain_optimum.oracle import contrasting_cases
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.constructions.records import canonical_json
from qeclang.experiments.domain_coverage import (
    CoverageLimits, CoverageReaderLimits, check_domain_coverage, evaluate_domain_coverage,
)
from qeclang.provenance import runtime_provenance


SCHEMA = "qeclang.domain_coverage_campaign.v1"
LIMITS = CoverageLimits()
READER = CoverageReaderLimits(max_evaluations=64)
A2 = CyclicDivisorSpec(63, 0x7c39, 5, 5)
FACTS = ("size", "covered", "complete", "group_count", "evaluated_groups", "exact_members",
         "bounded_members", "zero_members", "unassessed_members", "histogram", "lower_bound",
         "upper_bound", "maximum", "best_index", "best_source")


def _assess(row, spec, limits):
    result = row["result"] = timed(row, "evaluation", evaluate_domain_coverage, spec, limits=limits)
    wire = canonical_json(result)
    row["receipt_bytes"] = len(wire.encode())
    review = row["inspection"] = timed(row, "reader", check_domain_coverage, spec, json.loads(wire), limits=READER)
    require(review["status"] == "checked" and review["result_status"] == result["status"] and
            all(result[k] == review[k] for k in FACTS), "independent coverage verdict differs")
    require(result["production_steps"] == sum(a["steps"] for a in result["assessments"]) <= limits.max_total_steps
            and len(result["assessments"]) <= limits.max_evaluations, "assessment counters differ")
    require(sum(result["histogram"].values()) == result["exact_members"] and
            sum(result[k] for k in ("exact_members", "bounded_members", "zero_members", "unassessed_members"))
            == result["size"], "member categories do not partition the domain")
    return result


def observe(case, inputs=None):
    spec = A2 if inputs is None else CyclicDivisorSpec(*inputs[0])
    row = {"kind": "domain", "case": case, "spec": spec.to_dict(), "status": "error", "nanoseconds": Counter()}
    try:
        result = _assess(row, spec, LIMITS)
        if inputs is None:
            row["physical"] = timed(row, "physical_rows", a2_rows, spec, result)
        else:
            row["oracle"] = timed(row, "physical_oracle", finite, inputs, result)
        row["status"] = "checked"
    except Exception as exc:
        row["reason"] = f"{type(exc).__name__}: {exc}"[:4096]
    return row


def controls():
    varying = CyclicDivisorSpec(6, 3, 2, 4)
    zero = CyclicDivisorSpec(3, 1, 1, 1, False)
    prefix = replace(LIMITS, cover=replace(LIMITS.cover, max_members=1))
    for name, spec, policy in (
        ("partial_positive", varying, prefix), ("partial_zero", zero, prefix),
        ("one_assessment", varying, replace(LIMITS, max_evaluations=1)),
        ("no_assessments", varying, replace(LIMITS, max_evaluations=0)),
    ):
        row = {"kind": "control", "case": name, "spec": spec.to_dict(), "nanoseconds": Counter()}
        result = _assess(row, spec, policy)
        ok = result["unassessed_members"] > 0 and result["maximum"] is None
        ok &= result["complete"] == (policy != prefix)
        if name == "partial_zero":
            ok &= result["zero_members"] == 1 and result["status"] != "no_logicals"
        yield {**row, "status": "checked" if ok else "error"}
    full = evaluate_domain_coverage(varying, limits=LIMITS)
    require(full["status"] == "optimal", "expected a complete order-six comparison")
    bad_action = deepcopy(full)
    bad_action["cover"]["groups"][0]["maps"][1][1] = 0
    wrong_counts = {**full, "histogram": {"2": 13, "3": 29, "4": 8}}
    for name, receipt, policy, expected in (
        ("broken_map", bad_action, READER, "invalid_record"),
        ("changed_histogram", wrong_counts, READER, "invalid_record"),
        ("reader_refusal", full, replace(READER, max_evaluations=0), "budget_exhausted"),
    ):
        review = check_domain_coverage(varying, receipt, limits=policy)
        ok = review["status"] == expected and review["maximum"] is None
        yield {"kind": "control", "case": name, "inspection": review, "status": "checked" if ok else "error"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="orders through three, order-six cases and controls")
    args = parser.parse_args(argv)
    orders = (1, 2, 3) if args.smoke else (1, 2, 3, 4)
    root = Path(__file__).resolve().parent
    files = ("benchmark_domain_coverage.py", "domain_coverage/oracle.py", "domain_optimum/oracle.py",
             "benchmark_binomial_distance.py", "checked_study_oracle.py", "cyclic_domain/oracle.py",
             "divisor_bound/physical.py", "cyclic_quotient/physical_oracle.py", "cyclic_quotient/publications.py",
             "cyclic_quotient/verification.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}

    runtime, scripts = runtime_provenance(), hashes()
    counts, census, failed = Counter(), Counter(), []

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         sort_keys=True, allow_nan=False))
        if row["kind"] not in ("domain", "control"):
            return
        counts["control" if row["kind"] == "control" else row["case"]] += 1
        if row["status"] != "checked":
            failed.append({k: row.get(k) for k in ("case", "spec", "reason")})
        elif row["case"] == "census":
            result = row["result"]
            census[result["status"]] += 1
            census.update({k: result[k] for k in ("size", "covered", "group_count", "evaluated_groups",
                                                  "exact_members", "zero_members", "production_steps")})

    emit({"kind": "protocol", "smoke": args.smoke, "orders": orders, "limits": asdict(LIMITS),
          "reader_limits": asdict(READER), "per_map_limits": asdict(PHYSICAL)})
    for order in orders:
        for inputs in small_specs(order):
            emit(observe("census", inputs))
    for inputs in contrasting_cases():
        emit(observe("mixed" if inputs[0][1] == 1 else "varying", inputs))
    if not args.smoke:
        emit(observe("a2"))
    try:
        for control in controls():
            emit(control)
    except Exception as exc:
        failed.append({"case": "control_setup", "reason": f"{type(exc).__name__}: {exc}"[:4096]})
    stable = runtime_provenance() == runtime and hashes() == scripts
    expected = {"census": 198 if args.smoke else 448, "mixed": 1, "varying": 1, "control": 7}
    if not args.smoke:
        expected["a2"] = 1
    valid = stable and not failed and counts == expected and census["covered"] == (169 if args.smoke else 630)
    emit({"kind": "summary", "source_stable": stable, "valid_campaign": valid,
          "counts": counts, "census": census, "failed": failed})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
