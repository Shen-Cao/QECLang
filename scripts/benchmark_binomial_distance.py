"""Check symbolic scalar two-binomial CSS distances against physical and analytic references."""
import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

import binomial_distance_oracle
import feedback_oracle
from qeclang.analysis.binomial_distance import BinomialLimits, certify_binomial_distance, check_binomial_distance
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import canonical_json, fingerprint, to_dict
from qeclang.experiments.assessment import AssessmentLimits
from qeclang.experiments.checked_score import evaluate_representative, inspect_representative
from qeclang.experiments.study import _candidate
from qeclang.provenance import runtime_provenance
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix

SCHEMA = "qeclang.binomial_distance_campaign.v1"
PAPER = "https://arxiv.org/html/2507.21237v1#S4"
LIMITS = BinomialLimits(max_integer_bits=4096, max_steps=100_000)
GENERIC = AssessmentLimits(max_axis=38, max_exclusion_steps=20_000, exclusion_through=3)
FAMILY_PARAMETERS = (3, 17, 1024, 2**32 + 1, 2**127 + 1, 2**511 + 1)
EUCLID_INDICES = (17, 89, 1536)
COMPOSITES = ((12, (1, 5), (0, 9)), (12, (1, 5), (3, 9)), (18, (2, 8), (5, 14)),
              (16, (1, 9), (3, 11)), (15, (2, 7), (3, 9)), (18, (1, 5), (2, 8)))
CLAIMS = ("n", "k", "rank_x", "rank_z", "d_x", "d_z", "distance")


@contextmanager
def forbid_physical_lowering():
    def forbidden(*args, **kwargs):
        raise AssertionError("symbolic binomial computation attempted physical lowering")
    with ExitStack() as scope:
        for cls, names in ((LiftedProduct, ("lower", "sparse_checks")),
                           (GroupAlgebraMatrix, ("lower", "lower_sparse")),
                           (GroupAlgebraElement, ("lower", "lower_sparse"))):
            for name in names:
                scope.enter_context(patch.object(cls, name, forbidden))
        yield


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def timed(row, key, function, *args, **kwargs):
    start = perf_counter_ns()
    try:
        return function(*args, **kwargs)
    finally:
        row.setdefault("nanoseconds", {})[key] = perf_counter_ns() - start


def fibonacci_pair(index):
    a, b = 0, 1
    for _ in range(index):
        a, b = b, a+b
    return a, b


def specimens():
    for order in range(2, 9):
        for a, b in product(combinations(range(order), 2), repeat=2):
            yield "physical_census", order, a, b, None
    for order, a, b in COMPOSITES:
        yield "composite", order, a, b, None
    for order in (17, 19):
        for i in range(1, (order + 1) // 2):
            yield "feedback_catalog", order, (0, 1), (0, i), None
    for i in (4, 5):
        yield "feedback_control", 13, (0, 1), (0, i), None
    for m in FAMILY_PARAMETERS:
        for family, order, q, d in (("square", m*m, m, m), ("even", 2*m*m, 2*m - 1, 2*m),
                                    ("odd", m*m + (m+1)**2, 2*m+1, 2*m+1)):
            yield "paper_families", order, (0, 1), (0, q), {"family": family, "parameter": m, "k": 2, "d": d}
    m, g = 2**31 + 1, 210
    yield "scaled_square", g*m*m, (0, g), (0, g*m), {"family": "scaled_square", "parameter": m, "k": 2*g, "d": m}
    for index in EUCLID_INDICES:
        p, q = fibonacci_pair(index)
        yield "euclidean_stress", 6*(p+q), (0, 6*p), (0, 6*q), {
            "family": "complementary_fibonacci_steps", "parameter": index, "k": 12, "d": 2}


def reference_values(reference):
    x, z = reference["sectors"]["x"], reference["sectors"]["z"]
    require(x["status"] == z["status"] == "exact", "literal reference could not resolve a sector distance")
    return {"n": reference["n"], "k": reference["k"], "rank_x": x["rank"], "rank_z": z["rank"],
            "d_x": x["upper"], "d_z": z["upper"], "distance": min(x["upper"], z["upper"])}


def observation(group, order, a, b, analytic):
    row = {"kind": "case", "group": group, "order": order, "a": a, "b": b, "status": "error",
           "order_bits": order.bit_length(), "analytic": analytic}
    try:
        lift = _candidate(a, b, order)
        with forbid_physical_lowering():
            p = row["producer"] = timed(row, "producer", certify_binomial_distance, lift, limits=LIMITS)
            require(p["status"] == "exact", "binomial producer: " + str(p["reason"]))
            proof = p["certificate"]
            checked = row["reader"] = timed(row, "reader", check_binomial_distance, lift, proof, limits=LIMITS)
        require(checked["status"] == "checked", "binomial reader: " + str(checked["reason"]))
        require(p["source"] == checked["source"] == proof["source"] == fingerprint(lift),
                "certificate belongs to a different ordered pair of seeds")
        row["certificate_bytes"] = len(canonical_json(proof).encode("ascii"))
        row["max_basis_coordinate_bits"] = max(v.bit_length() for vector in proof["basis"] for v in vector)
        if group in ("physical_census", "composite"):
            reference = row["reference"] = timed(row, "physical_reference", binomial_distance_oracle.literal_binary_css,
                                                 order, a, b)
            expected = reference_values(reference)
        elif group in ("feedback_catalog", "feedback_control"):
            reference = row["reference"] = timed(row, "physical_reference", feedback_oracle.literal_distance, to_dict(lift))
            expected = reference_values({"n": 2*order, **reference})
        else:
            k, d = analytic["k"], analytic["d"]
            expected = {"n": 2*order, "k": k, "rank_x": order-k//2, "rank_z": order-k//2,
                        "d_x": d, "d_z": d, "distance": d}
        require(all(p[key] == checked[key] == proof["claim"][key] == expected[key] for key in CLAIMS),
                "symbolic claim disagrees with its independent reference")
        use_general = group in ("feedback_catalog", "feedback_control")
        large_refusal = group == "paper_families" and analytic["family"] == "square" and analytic["parameter"] == FAMILY_PARAMETERS[-1]
        if use_general or large_refusal:
            with forbid_physical_lowering() if large_refusal else ExitStack():
                score = timed(row, "general_assessment", evaluate_representative, lift, limits=GENERIC)
                reread = timed(row, "general_reader", inspect_representative, lift, score, limits=GENERIC)
            row["general"] = {"status": score["status"], "stage": score["stage"], "reason": score["reason"],
                              "pauli": score["pauli"], "exclusion_steps": score["exclusion_steps"], "reader": reread}
            if large_refusal:
                require(score["status"] == "budget_exhausted" and score["pauli"] is None,
                        "general route did not retain the physical-axis refusal")
            else:
                require(reread["reader_status"] == "checked" and score["k"] == expected["k"]
                        and score["pauli"]["lower_bound"] <= expected["distance"] <= score["pauli"]["upper_bound"],
                        "general bounded score contradicts the physical distance")
        row["status"] = "checked"
    except Exception as exc:
        row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
    return row


def controls():
    lift = _candidate((0, 1), (0, 5), 13)
    with forbid_physical_lowering():
        base = certify_binomial_distance(lift, limits=LIMITS)
    if base["status"] != "exact":
        yield {"kind": "control", "case": "control_source", "status": "error", "result": base}
        return
    proof = base["certificate"]
    singular = deepcopy(proof)
    singular["basis"][0] = [0, 0]
    wrong = deepcopy(proof)
    wrong["claim"]["distance"] += 1
    p, q = fibonacci_pair(EUCLID_INDICES[-1])
    stress = _candidate((0, 6*p), (0, 6*q), 6*(p+q))
    with forbid_physical_lowering():
        stress_proof = certify_binomial_distance(stress, limits=LIMITS)["certificate"]
    cases = (("producer_zero_steps", "budget_exhausted", certify_binomial_distance, (lift,), replace(LIMITS, max_steps=0)),
             ("producer_small_integer", "budget_exhausted", certify_binomial_distance, (lift,), replace(LIMITS, max_integer_bits=4)),
             ("unsupported_monomial", "unsupported", certify_binomial_distance, (_candidate((0,), (0, 5), 13),), LIMITS),
             ("reader_zero_steps", "budget_exhausted", check_binomial_distance, (lift, proof), replace(LIMITS, max_steps=0)),
             ("reader_small_integer", "budget_exhausted", check_binomial_distance, (lift, proof), replace(LIMITS, max_integer_bits=4)),
             ("euclid_producer_100_steps", "budget_exhausted", certify_binomial_distance, (stress,), replace(LIMITS, max_steps=100)),
             ("euclid_reader_100_steps", "budget_exhausted", check_binomial_distance, (stress, stress_proof),
              replace(LIMITS, max_steps=100)),
             ("singular_basis", "invalid_record", check_binomial_distance, (lift, singular), LIMITS),
             ("wrong_distance", "invalid_record", check_binomial_distance, (lift, wrong), LIMITS),
             ("translated_source", "invalid_record", check_binomial_distance, (_candidate((2, 3), (0, 5), 13), proof), LIMITS))
    for label, expected, call, args, limits in cases:
        row = {"kind": "control", "case": label, "expected": expected, "status": "error"}
        try:
            with forbid_physical_lowering():
                result = row["result"] = timed(row, "control", call, *args, limits=limits)
            require(result["status"] == expected and all(result[k] is None for k in CLAIMS),
                    "refusal or invalid control produced an unexpected scientific claim")
            row["status"] = "checked"
        except Exception as exc:
            row["error"] = {"type": type(exc).__name__, "reason": str(exc)[:4096]}
        yield row


def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    runtime = runtime_provenance()
    paths = (Path(__file__), Path(feedback_oracle.__file__), Path(binomial_distance_oracle.__file__))

    def hashes():
        return {p.name: sha256(p.read_bytes()).hexdigest() for p in paths}
    scripts = hashes()

    def emit(row):
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "scripts": scripts, **row},
                         sort_keys=True, allow_nan=False), flush=True)

    emit({"kind": "protocol", "limits": asdict(LIMITS), "general_limits": asdict(GENERIC),
          "family_parameters": FAMILY_PARAMETERS, "family_reference": PAPER,
          "composites": COMPOSITES, "small_orders_inclusive": [2, 8], "euclidean_indices": EUCLID_INDICES})
    counts, failures = Counter(), []
    for group, order, a, b, analytic in specimens():
        row = observation(group, order, a, b, analytic)
        counts[group] += 1
        emit(row)
        if row["status"] != "checked":
            failures.append({"group": group, "order": order, "a": a, "b": b})
    for row in controls():
        counts["controls"] += 1
        emit(row)
        if row["status"] != "checked":
            failures.append({"control": row["case"]})
    expected = {"physical_census": 1596, "composite": 6, "feedback_catalog": 17,
                "feedback_control": 2, "paper_families": 18, "scaled_square": 1, "euclidean_stress": 3, "controls": 10}
    stable = runtime == runtime_provenance() and scripts == hashes()
    valid = stable and not failures and counts == expected
    emit({"kind": "summary", "counts": counts, "expected": expected, "failed_cases": failures,
          "source_stable": stable, "valid_campaign": valid})
    return 0 if valid else 2


if __name__ == "__main__":
    raise SystemExit(main())
