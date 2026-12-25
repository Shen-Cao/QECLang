"""Run the documented examples in fresh output directories."""

import json
import os
import selectors
import subprocess
import sys
import time
from importlib.util import find_spec
from pathlib import Path

import pytest

from qeclang.constructions.family import CyclicLiftFamily
from qeclang.workflow import Program

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"
CLI = ("-m", "qeclang.cli")


@pytest.fixture
def run(tmp_path):
    deadline = time.monotonic() + 90

    def invoke(*args):
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
        with (
            subprocess.Popen(
                [sys.executable, *args], cwd=tmp_path, env=env, stdout=-1, stderr=-1
            ) as child,
            selectors.DefaultSelector() as streams,
        ):
            out, err = bytearray(), bytearray()
            streams.register(child.stdout, selectors.EVENT_READ, out)
            streams.register(child.stderr, selectors.EVENT_READ, err)
            try:
                while streams.get_map():
                    ready = streams.select(deadline - time.monotonic())
                    assert ready and time.monotonic() < deadline, args
                    for key, _ in ready:
                        block = os.read(key.fd, 65536)
                        if not block:
                            streams.unregister(key.fd)
                        key.data.extend(block)
                        assert len(key.data) <= 2**20, args
                assert child.wait(timeout=deadline - time.monotonic()) == 0, err
                assert not err
                return out.decode()
            finally:
                if child.poll() is None:
                    child.kill()

    return invoke


def bounds(row):
    return row["status"], row["lower_bound"], row["upper_bound"]


def test_structured_codes(run):
    text = run(EX / "structured_codes.py")
    for k, x, z in [(1, ("weight_limit", 4, 6), 3), (4, ("exact", 4, 4), 4)]:
        row, end = json.JSONDecoder().raw_decode(text)
        text = text[end:].lstrip()
        assert (row["profile"]["n"], row["profile"]["k"]) == (18, k)
        assert bounds(row["distance"]["x"]) == x
        assert bounds(row["distance"]["z"]) == ("exact", z, z)
    assert not text


def test_sparse_lifted(run):
    row = json.loads(run(EX / "sparse_lifted.py"))
    assert row["n"] == 248 and row["check_counts"] == [124, 93]
    assert row["sparse_check_nonzeros"] == 682 and row["syndrome_matched"] is True


def test_family_analysis(run, tmp_path):
    path = tmp_path / "family.json"
    text = run(EX / "family_analysis.py", "--lifts", "3", "7", "--manifest", path)
    fingerprint = CyclicLiftFamily.load(path).fingerprint()
    for line, lift in zip(text.splitlines(), (3, 7), strict=True):
        row = json.loads(line)
        assert row["family"] == fingerprint and row["lift"] == lift
        p = row["parameters"]
        assert (p["status"], p["n"], p["k"]) == ("exact", 8 * lift, lift)


def test_reuse_upper(run):
    text = run(EX / "reuse_upper.py")
    assert text.strip() == "Rebound X logical upper bound 3; 0 new search candidates."


def test_toric_distance_program(run):
    program = Program.loads(run(EX / "toric_distance_program.py", "5"))
    assert tuple(program.outputs) == ("x_distance", "z_distance", "distance")


@pytest.mark.skipif(not find_spec("stim") or not find_spec("numpy"), reason="requires circuits")
def test_circuit_memory(run):
    rows = list(map(json.loads, run(EX / "circuit_memory.py").splitlines()))
    for r, basis in zip(rows, "xz", strict=True):
        assert r["provenance"]["sample_context"]["circuit"]["metadata"]["basis"] == basis
        assert (r["trials"], r["seed"]) == (100, 7)
        assert 0 <= r["syndrome_mismatches"] <= r["decoder_failures"]
        assert 0 <= r["logical_failures"] <= 100
        assert r["failures"] == r["decoder_failures"] + r["logical_failures"]
        assert r["failure_rate"] == r["failures"] / 100
        lo, hi = r["confidence_interval"]
        assert 0 <= lo <= r["failure_rate"] <= hi <= 1
    assert len({r["model_fingerprint"] for r in rows}) == 2


@pytest.mark.skipif(not find_spec("cvxpy") or not find_spec("scs"), reason="requires sdp")
def test_recovery_sdp(run):
    args = ("--noise", "phase_flip", "--probabilities", "0", "0.1", "--solver", "SCS")
    lines = run(EX / "recovery_sdp.py", *args).splitlines()
    for line, p in zip(lines, (0, 0.1), strict=True):
        row = json.loads(line)
        assert (row["encoding"], row["noise"], row["probability"]) == ("identity", "phase_flip", p)
        r = row["recovery"]
        assert (r["status"], r["solver"]) == ("numerical_optimal", "SCS")
        assert abs(r["numerical_gap"]) < 2e-6
        for side in ("primal", "dual"):
            assert r[side + "_status"] == "optimal"
            assert abs(r[side + "_objective"] - (1 - p)) < 2e-6
            d = r[side + "_diagnostics"]
            assert abs(d["hermiticity_residual"]) <= 1e-6
            assert abs(d["objective_imaginary_residual"]) <= 1e-6
        primal = r["primal_diagnostics"]
        assert abs(primal["trace_preservation_residual"]) <= 1e-6
        assert primal["minimum_eigenvalue"] >= -1e-6
        assert r["dual_diagnostics"]["minimum_slack_eigenvalue"] >= -1e-6


def test_readme_cli(run):
    args = ("--code", "steane")
    profile = json.loads(run(*CLI, "inspect", *args))
    assert (profile["n"], profile["k"]) == (7, 1)
    for limit, expected in [("3", ("exact", 3, 3)), ("1", ("weight_limit", 2, 3))]:
        row = json.loads(run(*CLI, "distance", *args, "--max-weight", limit))
        assert bounds(row["x"]) == bounds(row["z"]) == expected


def test_first_workflow(run, tmp_path):
    args = (*CLI, "run", EX / "programs/exact_steane.json")
    path = tmp_path / "run.json"
    text = run(*args)
    path.write_text(text, encoding="utf-8")
    record = json.loads(text)
    assert record["status"] == "completed" and record["ledger"]["used"]["candidates"] == 0
    result = record["artifacts"][record["outputs"]["distance"]]["payload"]
    assert bounds(result) == ("exact", 3, 3)
    assert json.loads(run(*args, "--replay", path))["matches"] is True
    audit = json.loads(run(*args, "--inspect", path))
    assert audit["status"] == "checked" and len(audit["claims"]) == 7
    assert audit["reported_distance_nodes"] == ["x_report", "z_report"]
    exact = [(c["node"], c["value"]) for c in audit["claims"] if c.get("status") == "exact"]
    assert exact == [("x_distance", 3), ("z_distance", 3), ("distance", 3)]
