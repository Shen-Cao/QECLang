"""Workload-identity and bounded-prefix controls for a compact residual batch."""
from copy import deepcopy
from dataclasses import replace

from binomial.prepared_methods import BATCH
from binomial.prepared_workloads import WORKLOAD_SCHEMA
from binomial.residual_oracle import pauli
from benchmark_binomial_distance import require
from qeclang.analysis.binomial_residual.batch import run_residual_batch
from qeclang.analysis.binomial_residual.batch_check import check_residual_batch


def controls(data):
    lift, proof = data["lift"], data["proof"]
    empty = {"error": pauli(0, 0), "correction": None}
    same = {"error": pauli(1, 1), "correction": pauli(1, 1)}
    other = {"error": pauli(1, 0), "correction": None}
    jobs = [empty, same, other]
    work = {"schema": WORKLOAD_SCHEMA, "jobs": jobs}
    full = run_residual_batch(lift, proof, work, limits=BATCH)
    require(full["status"] == "complete", "control input was not admitted")
    replacement = deepcopy(work)
    replacement["jobs"][0] = {"error": pauli(0, 0), "correction": pauli(0, 0)}
    replaced = run_residual_batch(lift, proof, replacement, limits=BATCH)
    require(full["rows"][0]["weight"] == replaced["rows"][0]["weight"] == 0
            and full["workload_digest"] != replaced["workload_digest"], "null and explicit identity corrections collided")
    reshuffled = {**work, "jobs": [same, empty, other]}
    header_only = {**full, "workload_digest": replaced["workload_digest"]}
    tamper = deepcopy(full)
    tamper["rows"][2]["weight"] += 1
    case_stop = run_residual_batch(lift, proof, work, limits=replace(BATCH, max_cases=1))
    input_stop = run_residual_batch(lift, proof, work, limits=replace(BATCH, analysis=replace(BATCH.analysis, max_input_sites=4)))
    require(case_stop["status"] == input_stop["status"] == "stopped" and case_stop["stop"]["ordinal"] == 1
            and input_stop["stop"]["ordinal"] == 2, "fixed limits did not stop on the planned jobs")
    tail = {**work, "jobs": [empty, same, {**other, "correction": pauli(0, 0)}]}
    tests = (
        ("same_residual_substitution", replacement, full, False, BATCH, "invalid_record"),
        ("distinct_equal_residual_reordered", reshuffled, full, False, BATCH, "invalid_record"),
        ("partially_resealed_header", replacement, header_only, False, BATCH, "invalid_record"),
        ("altered_fact", work, tamper, False, BATCH, "invalid_record"),
        ("strict_stopped", work, case_stop, False, BATCH, "incomplete"),
        ("case_prefix", work, case_stop, True, BATCH, "checked_prefix"),
        ("site_prefix", work, input_stop, True, BATCH, "checked_prefix"),
        ("changed_unprocessed_suffix", tail, case_stop, True, BATCH, "invalid_record"),
        ("independent_reader_quota", work, full, False, replace(BATCH, max_cases=1), "budget_exhausted"),
    )
    for label, expected_work, receipt, allow, policy, expected in tests:
        review = check_residual_batch(lift, expected_work, receipt, limits=policy, allow_prefix=allow)
        valid = review["status"] == expected and (expected != "checked_prefix" or
                review["verified_count"] == receipt["stop"]["ordinal"])
        yield {"kind": "control", "case": label, "status": "checked" if valid else "error",
               "expected": expected, "inspection": review, "producer_status": receipt["status"],
               "stop": receipt["stop"]}
