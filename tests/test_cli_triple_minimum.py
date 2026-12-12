import json

import pytest

from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.cli import main
from qeclang.decoding.redundant import obstruction, producer
from qeclang.io import load


X = ("--component", "x", "--syndrome", "0x7")
Z = ("--component", "z", "--syndrome", "0xf", "--correction", "0xf")


def invoke(capsys, *args, failure=None):
    assert main(["minimum-correction", *map(str, args)]) == (2 if failure else 0)
    result = json.loads(capsys.readouterr().out)
    if failure:
        assert result["status"] == failure and set(result) == {"status", "reason"}
    return result


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.fixture
def triple(tmp_path):
    return save(tmp_path / "triple.json", dict(schema="qeclang.code.v1", kind="css", n=5, hx=[],
                                             hz=[[0], [1], [0, 1, 2], [0, 1, 3]]))


@pytest.fixture
def obstructed(tmp_path):
    code = save(tmp_path / "pairs.json", dict(schema="qeclang.code.v1", kind="css", n=4, hz=[],
                                            hx=[[1, 2, 3], [0, 2, 3], [0, 1, 3], [0, 1, 2], [0, 1]]))
    proof = dict(schema="qeclang.pair_obstruction.v1", source=presentation_fingerprint(load(code).hx),
                 syndrome="0xf", correction="0xf", weight=4, charges=[0, 0, 1, 1], capacity=1)
    return code, proof


def forbid(*args, **kwargs):
    raise AssertionError("unexpected search")


def test_triples_close_gap_and_use_existing_reader(triple, tmp_path, capsys, monkeypatch):
    args = ("certify", triple, *X, "--correction", "0x7", "--max-entries", 0)
    invoke(capsys, *args, failure="inconclusive")
    invoke(capsys, *args, "--pair-rows", 4, failure="inconclusive")
    invoke(capsys, *args, "--triple-rows", 4, "--max-candidates", 3, failure="budget_exhausted")
    record = invoke(capsys, *args, "--triple-rows", 4, "--max-candidates", 4)
    assert record["schema"] == "qeclang.redundant_minimum.v1"
    assert [0, 1, 2] in record["combinations"]
    path = save(tmp_path / "proof.json", record)
    monkeypatch.setattr(producer, "propose_triple_minimum", forbid)
    check = ("check", triple, path, *X)
    result = invoke(capsys, *check)
    assert result["minimum_weight"] == 3 and result["correction"] == "0x7"
    assert result["auxiliary_checks"] == len(record["combinations"])
    assert main(["minimum-correction", *map(str, check), "--emit-lean-source"]) == 0
    assert "checkRedundant_sound" in capsys.readouterr().out
    # Toggling unmeasured site four keeps the syndrome but changes the candidate.
    monkeypatch.setattr(producer, "propose_triple_minimum", lambda *a, **kw: record)
    invoke(capsys, "certify", triple, *X, "--correction", "0x17", "--max-entries", 0,
           "--triple-rows", 4, failure="verification_failed")


def test_augmentation_options_and_direct_priority(triple, capsys, monkeypatch):
    monkeypatch.setattr(producer, "propose_triple_minimum", forbid)
    args = ("certify", triple, "--component", "x", "--syndrome", "0xd", "--correction", "0x1")
    assert invoke(capsys, *args) == invoke(capsys, *args, "--triple-rows", 5, "--max-candidates", 0)
    for flag in ("--triple-rows", "--max-candidates"):
        invoke(capsys, *args, flag, -1, failure="invalid_request")
    with pytest.raises(SystemExit) as exc:
        main(["minimum-correction", *map(str, args), "--pair-rows", "1", "--triple-rows", "1"])
    assert exc.value.code == 2


def test_obstruction_generation_rechecks_supplied_claim(obstructed, capsys, monkeypatch):
    code, proof = obstructed

    def propose(checks, syndrome, correction, **options):
        assert checks.rows == (14, 13, 11, 7, 3)
        assert syndrome == correction == 15 and options["max_pairs"] == 4
        assert options["max_entries"] == 200 and options["max_iterations"] == 18 and options["scale"] == 7
        return proof

    monkeypatch.setattr(obstruction, "propose_pair_obstruction", propose)
    args = ("obstruct", code, *Z, "--max-pairs", 4, "--max-entries", 200, "--max-iterations", 18, "--scale", 7)
    assert invoke(capsys, *args) == proof
    proof["charges"][-1] = 0
    invoke(capsys, *args, failure="verification_failed")
    monkeypatch.setattr(obstruction, "propose_pair_obstruction", lambda *a, **kw: None)
    invoke(capsys, *args, failure="inconclusive")


def test_check_obstruction_bounds_no_claim_about_minimality(obstructed, tmp_path, capsys, monkeypatch):
    code, proof = obstructed
    path = save(tmp_path / "obstruction.json", proof)
    monkeypatch.setattr(obstruction, "propose_pair_obstruction", forbid)
    args = ("check-obstruction", code, path, *Z)
    result = invoke(capsys, *args, "--max-pairs", 4)
    assert result["status"] == "verified" and result["scope"] == "original_and_pair_prices_with_parity"
    assert result["minimality"] == "undetermined" and "minimum_weight" not in result
    assert result["conclusion"] == "insufficient" and result["check_matrix"] == "hx"
    assert result["weight"] == 4 and result["source"] == proof["source"]
    for flag, value in (("--max-pairs", 3), ("--max-bits", 0), ("--max-input-bytes", code.stat().st_size)):
        invoke(capsys, *args, flag, value, failure="budget_exhausted")
    invoke(capsys, *args[:-1], "0xe", failure="invalid_record")
    invoke(capsys, *args[:-1], "0x10", failure="invalid_request")
    invoke(capsys, "check", code, path, *Z[:4], failure="invalid_record")
    for change in (dict(capacity=True), dict(charges=[0, 0, 0, 1]), dict(source="foreign"), dict(minimum_weight=4)):
        save(path, proof | change)
        invoke(capsys, *args, failure="invalid_record")


def test_pair_obstruction_and_triple_minimum_can_both_hold(obstructed, tmp_path, capsys):
    pytest.importorskip("scipy.optimize")
    code, _ = obstructed
    record = invoke(capsys, "obstruct", code, *Z)
    path = save(tmp_path / "obstruction.json", record)
    assert invoke(capsys, "check-obstruction", code, path, *Z)["minimality"] == "undetermined"
    certificate = invoke(capsys, "certify", code, *Z, "--triple-rows", 4, "--max-candidates", 8)
    assert any(len(row) == 3 for row in certificate["combinations"])
    path = save(tmp_path / "minimum.json", certificate)
    assert invoke(capsys, "check", code, path, *Z[:4])["minimum_weight"] == 4
