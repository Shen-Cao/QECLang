"""Synthetic bounded CSS permutation evaluation; emit reproducible JSON Lines."""
import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter_ns

from qeclang.algebra import BinaryMatrix, vstack
from qeclang.analysis.certificate_io import certificate_record, presentation_fingerprint, verify_certificate_record
from qeclang.analysis.certificates import certify_rank
from qeclang.catalog import LookupLimits, ReferenceIndex
from qeclang.catalog.references import build_reference
from qeclang.catalog.permutation import PermutationLimits, find_css_permutation
from qeclang.codes import CSSCode, same_css_presentation
from qeclang.io import to_dict
from qeclang.provenance import runtime_provenance
from qeclang.transforms import permute_qubits
from qeclang.workflow.row_equivalence import row_maps, verify_row_equivalence

SCHEMA = "qeclang.css_permutation_benchmark.v1"
DEFAULT_CASES = ("steane", "shor", "toric_2", "toric_3", "hgp_open_2_3", "bicycle_cyclic_3",
                 "repetition_z_checks_3", "bell_redundant", "free_2", "empty")
DEFAULT_SEEDS = (104729, 130363, 155921)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def rng_for(case_id, seed):
    value = sha256(f"css-representation.v1:{case_id}:{seed}".encode()).digest()
    return Random(int.from_bytes(value[:16], "big"))


def change_generators(matrix, rng):
    rows = list(matrix.rows)
    if len(rows) > 1:
        for _ in range(2 * len(rows)):
            i, j = rng.sample(range(len(rows)), 2)
            rows[i] ^= rows[j]
    rng.shuffle(rows)
    extra = 0
    for row in rows:
        if rng.randrange(2):
            extra ^= row
    return BinaryMatrix(tuple(rows) + (extra, 0), matrix.ncols)


def represent(code, case_id, seed, *, permutation=None):
    rng = rng_for(case_id, seed)
    if permutation is None:
        permutation = list(range(code.n))
        rng.shuffle(permutation)
    shifted = permute_qubits(code, permutation)
    target = CSSCode(change_generators(shifted.hx, rng), change_generators(shifted.hz, rng))
    maps = row_maps(shifted, target, max_bits=1_000_000, max_axis=64)
    verify_row_equivalence(shifted, target, maps)
    return target, {"permutation": permutation, "maps": maps}


def invariant_evidence(code):
    matrices = (code.hx, code.hz, vstack(code.hx, code.hz))
    proofs = [certify_rank(matrix, max_bits=1_000_000) for matrix in matrices]
    records = [certificate_record(matrix, proof) for matrix, proof in zip(matrices, proofs)]
    require(all(verify_certificate_record(matrix, record, max_axis=64, max_bits=1_000_000)
                for matrix, record in zip(matrices, records)), "rank invariant certificate failed")
    rx, rz, joint = (proof.rank for proof in proofs)
    nonzero_x_weights = {row.bit_count() for row in code.hx.rows if row}
    return {"n": code.n, "k": code.n - rx - rz, "rank_x": rx, "rank_z": rz,
            "intersection_dimension": rx + rz - joint,
            "rank_one_x_weight": next(iter(nonzero_x_weights)) if rx == 1 else None,
            "rank_certificates": records}


def negative_pairs(seeds):
    toric = build_reference("toric_2")
    definitions = (
        ("same_n_k", build_reference("css_4_2_2"), build_reference("disjoint_checks_4_2_1"), "rank_one_x_weight"),
        ("sector_asymmetry", build_reference("repetition_x_checks_3"),
         build_reference("repetition_z_checks_3"), "rank_x"),
        ("joint_spaces", toric, CSSCode(toric.hx, toric.hx), "intersection_dimension"),
    )
    for name, source, other, invariant in definitions:
        for seed in seeds:
            target, _ = represent(other, "negative_" + name, seed)
            left, right = invariant_evidence(source), invariant_evidence(target)
            require((left["n"], left["k"]) == (right["n"], right["k"]), "negative parameters differ")
            require(left[invariant] != right[invariant], "negative invariant fails to separate codes")
            yield name, seed, source, target, {"kind": "invariant_separated", "invariant": invariant,
                                              "source": left, "target": right}


def _validate_result(source, target, truth, result):
    status = result["status"]
    require(status in ("verified", "inequivalent", "unresolved"), "unexpected matcher status")
    if status == "verified":
        require(result["source"] == presentation_fingerprint(source)
                and result["target"] == presentation_fingerprint(target), "matcher subject binding differs")
        shifted = permute_qubits(source, result["permutation"])
        verify_row_equivalence(shifted, target, result["maps"])
        require(truth, "matcher reported a false positive despite the separating oracle")
    if status == "inequivalent":
        require(not truth, "matcher reported an incorrect negative")
    require(result["complete_in_scope"] == (status != "unresolved"), "completion status is inconsistent")
    if status == "unresolved":
        require(result["permutation"] is None and result["maps"] is None, "refusal carried a false witness")


def validate_result(source, target, truth, result):
    try:
        _validate_result(source, target, truth, result)
        return {"valid": True, "reason": None}
    except Exception as error:
        return {"valid": False, "reason": f"{type(error).__name__}: {error}"[:8192]}


def safe_call(call):
    try:
        value = call()
        if type(value) is not dict:
            return {"status": "malformed_backend_result", "result_type": type(value).__name__}
        return value
    except Exception as error:
        return {"status": "backend_error", "error_type": type(error).__name__, "reason": str(error)[:8192]}


def measure(name, seed, source, target, oracle, limits, repeats, warmups):
    truth = oracle["kind"] == "constructed_equivalent"
    baseline_policy = LookupLimits(max_cases=1, max_axis=64, max_matrix_bits=1_000_000,
                                   max_map_bits=1_000_000, max_map_attempts=1)
    index = ReferenceIndex(((name, source),), limits=baseline_policy)
    calls = {"fixed_site_lookup": lambda: index.lookup(target),
             "unknown_permutation": lambda: find_css_permutation(source, target, limits=limits)}

    def validate_baseline(value):
        require(value["status"] in ("matched", "no_match_in_scope", "unresolved"), "unexpected baseline status")
        if value["status"] == "matched":
            require(truth, "fixed-site baseline reported an incorrect positive")
            require(bool(value["matches"]), "baseline match has no matching entry")
            for match in value["matches"]:
                if match["maps"] is None:
                    require(same_css_presentation(source, target), "baseline presentation differs")
                else:
                    verify_row_equivalence(target, source, match["maps"])

    def validate(mode, value):
        if mode == "unknown_permutation":
            return validate_result(source, target, truth, value)
        try:
            validate_baseline(value)
            return {"valid": True, "reason": None}
        except Exception as error:
            return {"valid": False, "reason": f"{type(error).__name__}: {error}"[:8192]}

    reference = {mode: safe_call(call) for mode, call in calls.items()}
    checks = []
    def record_check(mode, value, phase):
        check = {"mode": mode, "phase": phase, "reported_status": value.get("status"),
                 "stable_against_reference": value == reference[mode], **validate(mode, value)}
        if not check["stable_against_reference"] or not check["valid"]:
            check["result"] = value
        checks.append(check)
    for mode, value in reference.items():
        record_check(mode, value, "reference")
    for _ in range(warmups):
        for mode, call in calls.items():
            record_check(mode, safe_call(call), "warmup")
    observations = {mode: [] for mode in calls}
    rng = rng_for("timing_" + name, seed)
    for _ in range(repeats):
        order = list(calls)
        rng.shuffle(order)
        for mode in order:
            start = perf_counter_ns()
            value = safe_call(calls[mode])
            observations[mode].append(perf_counter_ns() - start)
            record_check(mode, value, "measured")
    return {"kind": "pair", "case": name, "seed": seed, "expected_equivalent": truth,
            "source": to_dict(source), "target": to_dict(target), "ground_truth": oracle,
            "baseline_limits": asdict(baseline_policy), "limits": asdict(limits),
            "baseline": reference["fixed_site_lookup"], "result": reference["unknown_permutation"],
            "checks": checks,
            "nanoseconds": observations, "medians_ns": {mode: median(values) for mode, values in observations.items()}}


def budget_cases(limits):
    source = build_reference("steane")
    target, planted = represent(source, "budget", DEFAULT_SEEDS[0], permutation=[1, 0, 2, 3, 4, 5, 6])
    require(ReferenceIndex((("steane", source),)).lookup(target)["status"] == "no_match_in_scope",
            "budget fixture unexpectedly matches in fixed coordinates")
    for name, policy in (("zero_nodes", replace(limits, max_nodes=0)),
                         ("zero_steps", replace(limits, max_steps=0))):
        result = safe_call(lambda: find_css_permutation(source, target, limits=policy))
        yield {"kind": "forced_budget", "case": name, "source": to_dict(source), "target": to_dict(target),
               "ground_truth": {"kind": "constructed_equivalent", **planted},
               "limits": asdict(policy), "result": result,
               "check": validate_result(source, target, True, result),
               "expected_refusal": result.get("status") == "unresolved"}


def summary(rows):
    positive = [row for row in rows if row["kind"] == "pair" and row["expected_equivalent"]]
    negative = [row for row in rows if row["kind"] == "pair" and not row["expected_equivalent"]]
    def accepted(row, mode, status):
        return any(check["phase"] == "reference" and check["mode"] == mode
                   and check["reported_status"] == status and check["valid"] for check in row["checks"])
    def reported(row, mode, status):
        return any(check["mode"] == mode and check["reported_status"] == status for check in row["checks"])
    all_checks = [check for row in positive + negative for check in row["checks"]]
    return {"kind": "summary", "positive_pairs": len(positive), "negative_pairs": len(negative),
            "fixed_site_positive_matches": sum(accepted(row, "fixed_site_lookup", "matched") for row in positive),
            "permutation_positive_matches": sum(accepted(row, "unknown_permutation", "verified") for row in positive),
            "positive_unresolved": sum(row["result"].get("status") == "unresolved" for row in positive),
            "negative_rejections": sum(accepted(row, "unknown_permutation", "inequivalent") for row in negative),
            "negative_unresolved": sum(row["result"].get("status") == "unresolved" for row in negative),
            "forced_budget_unresolved": sum(row["kind"] == "forced_budget" and row["result"].get("status") == "unresolved" for row in rows),
            "false_positives": sum(reported(row, "unknown_permutation", "verified") for row in negative),
            "incorrect_negatives": sum(reported(row, "unknown_permutation", "inequivalent") for row in positive),
            "baseline_false_positives": sum(reported(row, "fixed_site_lookup", "matched") for row in negative),
            "failed_observations": sum(not check["valid"] for check in all_checks),
            "unstable_observations": sum(not check["stable_against_reference"] for check in all_checks),
            "failed_budget_checks": sum(row["kind"] == "forced_budget" and
                                        (not row["check"]["valid"] or not row["expected_refusal"]) for row in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", nargs="+", choices=DEFAULT_CASES, default=list(DEFAULT_CASES))
    parser.add_argument("--seeds", nargs="+", type=int, default=list(DEFAULT_SEEDS))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--warmups", type=int, default=1)
    parser.add_argument("--max-nodes", type=int, default=10_000)
    parser.add_argument("--max-steps", type=int, default=1_000_000)
    args = parser.parse_args()
    if (not 1 <= args.repeats <= 20 or not 0 <= args.warmups <= 5 or len(args.seeds) > 10
            or len(set(args.seeds)) != len(args.seeds) or len(set(args.cases)) != len(args.cases)
            or any(abs(seed).bit_length() > 64 for seed in args.seeds)
            or not 0 <= args.max_nodes <= 100_000 or not 0 <= args.max_steps <= 10_000_000):
        parser.error("require bounded distinct seeds/cases, repeats1..20, warmups0..5, nodes0..100000, steps0..10000000")
    limits = PermutationLimits(max_nodes=args.max_nodes, max_steps=args.max_steps)
    runtime = runtime_provenance()
    script_hash = sha256(Path(__file__).read_bytes()).hexdigest()
    rows = []
    for case in args.cases:
        source = build_reference(case)
        for seed in args.seeds:
            target, planted = represent(source, case, seed)
            rows.append(measure(case, seed, source, target, {"kind": "constructed_equivalent", **planted},
                                limits, args.repeats, args.warmups))
    for name, seed, source, target, oracle in negative_pairs(args.seeds):
        rows.append(measure(name, seed, source, target, oracle, limits, args.repeats, args.warmups))
    rows.extend(budget_cases(limits))
    final = summary(rows)
    final["source_stable"] = runtime_provenance() == runtime and sha256(Path(__file__).read_bytes()).hexdigest() == script_hash
    final["valid_campaign"] = final["source_stable"] and not any(final[key] for key in
        ("false_positives", "incorrect_negatives", "baseline_false_positives", "failed_observations",
         "unstable_observations", "failed_budget_checks"))
    for row in rows + [final]:
        print(json.dumps({"schema": SCHEMA, "runtime": runtime, "script_sha256": script_hash,
                          "configuration": vars(args), **row}, sort_keys=True, allow_nan=False))
    return 0 if final["valid_campaign"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
