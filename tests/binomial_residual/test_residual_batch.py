from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

import pytest

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.binomial_residual.batch import ResidualBatchLimits, run_residual_batch
from qeclang.analysis.binomial_residual.workload import WORKLOAD_SCHEMA, admit_workload
from qeclang.constructions.records import load

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def workload():
    return json.loads((EXAMPLES / "paulis" / "rectangle_workload.json").read_text())


def test_workload_byte_encoding_handles_large_sites_repeats_and_absent_corrections():
    source = "ab"*32
    pauli = {"schema": "qeclang.sparse_pauli.v1", "x": [256], "z": []}
    identity = {"schema": pauli["schema"], "x": [], "z": []}
    raw = {"schema": WORKLOAD_SCHEMA, "jobs": [{"error": pauli, "correction": correction}
           for correction in (None, identity, None)]}
    data = admit_workload(raw, source=source, n=258, limits=ResidualBatchLimits())
    source_bytes = bytes.fromhex(source)
    hashes = []
    for i, tag in enumerate((0, 1, 0)):
        payload = b"qeclang.binomial_residual_job.v1\x00" + source_bytes + i.to_bytes(8, "big") + bytes([tag])
        payload += (1).to_bytes(8, "big") + bytes([1, 0]) + bytes(8)
        hashes.append(sha256(payload + bytes(16*tag)).digest())
    expected = sha256(WORKLOAD_SCHEMA.encode() + b"\x00" + source_bytes + (3).to_bytes(8, "big") + b"".join(hashes))
    assert data.digest == expected.hexdigest() and [j.digest for j in data.jobs] == [h.hex() for h in hashes]
    assert len(set(hashes)) == 3 and data.declared_sites == 3
    pauli["x"].clear()
    data.jobs[0].inputs()[0]["x"].clear()
    assert data.jobs[0].inputs()[0]["x"] == [256]


def test_batch_rows_stop_and_admission_are_separate():
    lift = load(EXAMPLES / "constructions" / "binomial_rectangle.json")
    cert = certify_binomial_distance(lift)["certificate"]
    raw = workload()
    limits = ResidualBatchLimits()
    full = run_residual_batch(lift, cert, raw)
    assert full["status"] == "complete" and full["stop"] is None
    assert [r["classification"] for r in full["rows"]] == ["stabilizer", "logical", "stabilizer", "detectable"]
    for key in full["usage"]:
        assert full["usage"][key] == full["preparation_usage"][key] + sum(r["usage"][key] for r in full["rows"])
    prefix = run_residual_batch(lift, cert, raw, limits=replace(limits, max_cases=2))
    assert prefix["workload_digest"] == full["workload_digest"] and prefix["rows"] == full["rows"][:2]
    assert prefix["stop"]["ordinal"] == 2 and prefix["stop"]["kind"] == "case_limit"
    short = replace(limits, analysis=replace(limits.analysis, max_coordinate_steps=7))
    limited = run_residual_batch(lift, cert, raw, limits=short)
    assert limited["status"] == "stopped" and len(limited["rows"]) == 1
    assert limited["stop"]["kind"] == "budget_exhausted" and limited["usage"]["coordinate_steps"] == 6
    refused = run_residual_batch(lift, cert, raw, limits=replace(limits, max_cases=0, max_declared_sites=3))
    assert refused["status"] == "budget_exhausted" and not refused["rows"] and refused["workload_digest"] is None
    bad = deepcopy(raw)
    bad["jobs"][-1]["error"]["x"] = [48]
    assert run_residual_batch(lift, cert, bad, limits=replace(limits, max_cases=0))["status"] == "invalid_record"
    zero = run_residual_batch(lift, cert, {**raw, "jobs": []}, limits=replace(limits, max_cases=0))
    assert zero["status"] == "complete" and zero["rows"] == []
    with pytest.raises(WorkLimitExceeded):
        admit_workload(raw, source=cert["source"], n=48, limits=replace(limits, max_declared_jobs=3))
