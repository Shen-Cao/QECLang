import json

import pytest

from qeclang.cli import main
from qeclang.decoding import minimum_prices
from qeclang.decoding.redundant import producer


SELECT = ("--component", "x", "--syndrome", "0x1")
PAIR = (*SELECT, "--correction", "0x3", "--max-entries", "0", "--pair-rows", "1")


@pytest.fixture
def code(tmp_path):
    path = tmp_path / "gap.json"
    path.write_text(json.dumps(dict(schema="qeclang.code.v1", kind="css", n=4, hx=[],
                                    hz=[[0], [0, 1, 3], [2, 3]])), encoding="utf-8")
    return path


def run(capsys, *args, failure=None):
    assert main(["minimum-correction", *map(str, args)]) == (2 if failure else 0)
    result = json.loads(capsys.readouterr().out)
    if failure:
        assert result["status"] == failure and set(result) == {"status", "reason"}
    return result


def forbid(*args, **kwargs):
    raise AssertionError("unnecessary price or pair search")


def test_gap_and_original_binding(code, tmp_path, capsys, monkeypatch):
    direct = ("certify", code, *SELECT, "--correction", "0x3", "--max-entries", "0")
    run(capsys, *direct, failure="inconclusive")
    record = run(capsys, "certify", code, *PAIR, "--max-pairs", 2)
    assert record["schema"] == "qeclang.redundant_minimum.v1"
    assert record["combinations"] == [[0, 1]] and record["syndrome"] == "0x1"
    assert record["proof"]["prices"] == [1, 0, 0, 1] and record["proof"]["syndrome"] == "0x9"
    monkeypatch.setattr(producer, "propose_redundant_minimum", forbid)
    monkeypatch.setattr(minimum_prices, "propose_minimum_correction", forbid)
    path = tmp_path / "receipt.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    check = ("check", code, path, *SELECT)
    result = run(capsys, *check, "--max-indices", 2)
    assert result["status"] == "verified" and result["scope"] == "single_binary_component"
    assert result["source"] == record["source"] != record["proof"]["source"]
    assert result["syndrome"] == "0x1" and result["check_matrix"] == "hz"
    assert result["checks"] == 3 and result["auxiliary_checks"] == 1
    assert result["correction"] == "0x3" and result["minimum_weight"] == 2
    run(capsys, *check, "--max-indices", 1, failure="budget_exhausted")
    run(capsys, *check, "--max-indices", -1, failure="invalid_request")
    run(capsys, *check, "--max-bits", 500, failure="budget_exhausted")
    run(capsys, "check", code, path, "--component", "x", "--syndrome", "0x3", failure="invalid_record")


def test_direct_success_skips_pair_search(code, capsys, monkeypatch):
    monkeypatch.setattr(producer, "propose_redundant_minimum", forbid)
    args = ("certify", code, "--component", "x", "--syndrome", "0x3", "--correction", "0x1")
    direct = run(capsys, *args)
    assert direct["schema"] == "qeclang.minimum_correction.v1"
    assert direct == run(capsys, *args, "--pair-rows", 1, "--max-pairs", 0)
    for flag in ("--max-pairs", "--pair-rows"):
        run(capsys, *args, flag, -1, failure="invalid_request")


def test_pair_generation_limits_and_wrong_generated_word(code, capsys, monkeypatch):
    run(capsys, "certify", code, *PAIR, "--max-pairs", 1, failure="budget_exhausted")
    run(capsys, "certify", code, *PAIR, "--max-bits", 500, failure="budget_exhausted")
    record = run(capsys, "certify", code, *PAIR)
    # Both 0x3 and 0xd realize syndrome 1, but only the former is certified.
    heavier = ("certify", code, *SELECT, "--pair-rows", 1, "--max-iterations", 0, "--correction", "0xd")
    run(capsys, *heavier, failure="inconclusive")
    monkeypatch.setattr(producer, "propose_redundant_minimum", lambda *a, **kw: record)
    run(capsys, *heavier, failure="verification_failed")
    record["proof"]["capacity"] = 0
    run(capsys, "certify", code, *PAIR, failure="verification_failed")


def test_rejected_combinations_and_nested_proof(code, tmp_path, capsys):
    record = run(capsys, "certify", code, *PAIR)
    path = tmp_path / "altered.json"
    for variant in (record["proof"], record | {"combinations": [[0, True]]},
                    record | {"combinations": [[0, 2]]}, record | {"combinations": []},
                    record | {"source": record["proof"]["source"]},
                    record | {"proof": record["proof"] | {"syndrome": "0x1"}}):
        path.write_text(json.dumps(variant), encoding="utf-8")
        run(capsys, "check", code, path, *SELECT, failure="invalid_record")


def test_emit_redundant_lean_transfer(code, tmp_path, capsys):
    record = run(capsys, "certify", code, *PAIR)
    path = tmp_path / "proof.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    args = ("check", code, path, *SELECT, "--emit-lean-source")
    run(capsys, *args, "--lean-max-indices", 1, failure="budget_exhausted")
    assert main(["minimum-correction", *map(str, args)]) == 0
    source = capsys.readouterr().out
    assert "import QECLang.RedundantMinimum" in source and "checkRedundant_sound" in source
