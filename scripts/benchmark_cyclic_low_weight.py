"""Compare symbolic exclusions through weight three against literal physical checks."""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

from benchmark_binomial_distance import forbid_physical_lowering, require
from cyclic_low_weight.controls import LIMITS, PAIR, TRIPLE, controls
from cyclic_low_weight.physical import MAX_ORDER, WHOLE_SPAN_ORDER, check_evidence, reference
from cyclic_quotient.physical_oracle import sites
from cyclic_quotient.publications import PRIMARY, PUBLISHED
from cyclic_quotient.verification import timed
from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
from qeclang.analysis.cyclic_quotient.low_weight import certify_cyclic_low_weight, check_cyclic_low_weight
from qeclang.constructions.records import canonical_json, fingerprint
from qeclang.experiments.study import _candidate
from qeclang.provenance import runtime_provenance


SCHEMA = "qeclang.cyclic_low_weight_campaign.v1"
ORDERS = tuple(range(1, 7))
CLAIMS = ("n", "k", "rank_x", "rank_z", "lower_bound", "upper_bound", "distance", "excluded_through")


def specimens():
    for order in ORDERS:
        masks = [tuple(sites(i)) for i in range(1 << order)]
        for a in masks:
            for b in masks:
                yield "census", (order, a, b), None
    yield "triple_stabilizer", TRIPLE, None
    yield "different_sector_divisors", (7, (0, 4, 6), (0, 2, 3, 4)), None
    yield "repeated_root", (128, (0, 16), (0, 1, 3, 16, 17, 19)), None
    for publication in PUBLISHED:
        _, order, _, first, second, _ = publication
        yield "published", (order, tuple(sorted((-i) % order for i in first)), second), publication


def validate(ref, result):
    require(result["through"] == 3 and (result["n"], result["k"]) == (ref["n"], ref["k"]) and
            all(result["rank_"+s] == ref[s]["rank"] for s in ("x", "z")), "physical ranks differ")
    lo, hi = result["lower_bound"], result["upper_bound"]
    if not ref["k"]:
        require(result["status"] == "no_logicals" and lo is hi is result["distance"] is None,
                "zero logical dimension released finite bounds")
        return
    for s in ("x", "z"):
        expected = ref[s]["minimum_through_three"] or 4
        require(lo == expected and result["excluded_through"] == lo-1, "physical exclusion depth differs")
        require(lo <= hi <= ref["n"] and (lo == 4 or hi == lo), "missed a low-weight physical logical")
    require(result["distance"] == (lo if lo == hi else None) and
            result["status"] == ("exact" if lo == hi else "bounded"), "inconsistent finite upper and lower")


def observe(group, spec, publication=None):
    order, a, b = spec
    row = {"kind": "source", "case": group, "order": order, "a": a, "b": b,
           "status": "error", "nanoseconds": Counter()}
    try:
        lift = _candidate(a, b, order)
        columns = None
        if publication:
            name, _, k, left, right, interval = publication
            row["literature"] = {"source": PRIMARY, "id": name, "reported_k": k,
                                 "reported_distance_interval": interval, "a_first_column": left, "b_first_column": right}
            columns = left, right
        ref = row["physical"] = timed(row, "physical_oracle", reference, order, a, b, published=columns)
        if publication:
            require(ref["k"] == k, "physical dimension differs from published parameters")
        if spec == PAIR:
            require(ref["z"]["stabilizer"][1] == 3 and ref["z"]["minimum_through_three"] == 3,
                    "expected three weight-two stabilizers before a weight-three logical")
        if spec == TRIPLE:
            require(ref["z"]["stabilizer"][2] == 4 and ref["z"]["minimum_through_three"] is None,
                    "expected four weight-three stabilizers and no low logicals")
        with forbid_physical_lowering():
            chart = timed(row, "chart", certify_cyclic_quotient, lift, limits=LIMITS.quotient)
            require(chart["status"] == "certified", "chart refused: " + str(chart["reason"]))
            row["chart_steps"] = chart["steps"]
            result = row["result"] = timed(row, "producer", certify_cyclic_low_weight, lift, chart["certificate"],
                                           through=3, limits=LIMITS)
            wire = canonical_json(result)
            row["receipt_bytes"] = len(wire.encode("utf-8"))
            review = row["inspection"] = timed(row, "reader", check_cyclic_low_weight, lift, json.loads(wire),
                                               limits=LIMITS)
        require(review["status"] == "checked" and result["source"] == review["source"] == fingerprint(lift)
                and all(result[k] == review[k] for k in CLAIMS), "reader refused or changed a claim")
        validate(ref, result)
        row["physical_upper_sites"] = timed(row, "physical_evidence", check_evidence, order, a, b, result)
        row["status"] = "checked"
    except Exception as exc:
        row["reason"] = f"{type(exc).__name__}: {exc}"[:4096]
    return row


def main():
    root = Path(__file__).resolve().parent
    files = ("benchmark_cyclic_low_weight.py", "cyclic_low_weight/controls.py", "cyclic_low_weight/physical.py",
             "cyclic_quotient/physical_oracle.py", "cyclic_quotient/verification.py", "cyclic_quotient/publications.py",
             "benchmark_binomial_distance.py")

    def hashes():
        return {name: sha256((root/name).read_bytes()).hexdigest() for name in files}

    runtime, scripts = runtime_provenance(), hashes()
    counts, failures = Counter(), []

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row}, sort_keys=True,
                         allow_nan=False))
        if row["kind"] in ("source", "control"):
            counts[row["case"] if row["kind"] == "source" else "control"] += 1
            if row["status"] != "checked":
                failures.append({k: row.get(k) for k in ("case", "order", "a", "b", "reason")})

    emit({"kind": "protocol", "limits": asdict(LIMITS), "through": 3, "census_orders": ORDERS,
          "max_physical_order": MAX_ORDER, "max_explicit_span_order": WHOLE_SPAN_ORDER})
    for group, spec, publication in specimens():
        emit(observe(group, spec, publication))
    try:
        for control in controls():
            emit(control)
    except Exception as exc:
        emit({"kind": "control", "case": "control_setup", "status": "error", "reason": str(exc)[:4096]})
    stable = runtime == runtime_provenance() and scripts == hashes()
    valid = stable and not failures and counts == {
        "census": 5460, "triple_stabilizer": 1, "different_sector_divisors": 1, "repeated_root": 1,
        "published": 6, "control": 12}
    emit({"kind": "summary", "counts": counts, "failed": failures, "source_stable": stable, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
