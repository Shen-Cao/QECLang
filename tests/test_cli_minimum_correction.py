import json
from pathlib import Path
import subprocess

import pytest

from qeclang.cli import main
from qeclang.constructions import LiftedProduct, records
from qeclang.decoding import minimum_prices
from qeclang.interop import minimum
from qeclang.io import dump
from qeclang.workflow.json_input import canonical_json


CYCLIC = Path(__file__).parents[1] / "examples" / "constructions" / "binomial_13.json"
Z = ("--component", "z", "--syndrome", "0x3")


@pytest.fixture
def css(tmp_path):
    path = tmp_path / "code.json"
    path.write_text(json.dumps(dict(schema="qeclang.code.v1", kind="css", n=4,
                                    hx=[[0, 1], [1, 2]], hz=[[0, 1, 2], [3], [3]])), encoding="utf-8")
    return path


def invoke(capsys, *args, code=0):
    assert main(["minimum-correction", *map(str, args)]) == code
    text = capsys.readouterr().out
    result = json.loads(text)
    assert text == canonical_json(result) + "\n"
    if code:
        assert set(result) == {"status", "reason"}
    return result


def save(path, record):
    path.write_text(canonical_json(record), encoding="utf-8")
    return path


def forbidden(*args, **kwargs):
    raise AssertionError("unexpected expansion, optimization or subprocess")


@pytest.mark.parametrize(("arm", "matrix", "syn", "mask"), [
    ("x", "hz", "0x6", "0x8"), ("z", "hx", "0x3", "0x2"), ("x", "hz", "0x0", "0x0"),
])
def test_accepted_scope_and_ordered_matrix(css, capsys, tmp_path, monkeypatch, arm, matrix, syn, mask):
    select = ("--component", arm, "--syndrome", syn)
    record = invoke(capsys, "certify", css, *select, "--correction", mask, "--max-iterations", 0)
    assert record["schema"] == "qeclang.minimum_correction.v1" and "status" not in record
    path = save(tmp_path / "receipt.json", record)
    monkeypatch.setattr(minimum_prices, "propose_minimum_correction", forbidden)
    monkeypatch.setattr(minimum, "verify_minimum_literal", forbidden)
    row = invoke(capsys, "check", css, path, *select)
    assert row["status"] == "verified" and row["scope"] == "single_binary_component"
    assert (row["component"], row["check_matrix"]) == (arm, matrix)
    assert (row["syndrome"], row["correction"], row["minimum_weight"]) == (syn, mask, int(mask, 16).bit_count())
    assert row["source"] == record["source"] and "lean" not in row
    code = json.loads(css.read_text(encoding="utf-8"))
    code[matrix].reverse()
    save(css, code)
    assert invoke(capsys, "check", css, path, *select, code=2)["status"] == "invalid_record"


def test_cyclic_and_physical_agree_after_preflight(capsys, tmp_path, monkeypatch):
    code = records.load(CYCLIC).lower()
    packed = tmp_path / "physical.json"
    dump(code, packed)
    select = ("--component", "z", "--syndrome", hex(code.hx.matvec(1)))
    args = (*select, "--correction", "0x1", "--max-iterations", 0)
    record = invoke(capsys, "certify", CYCLIC, *args)
    assert record == invoke(capsys, "certify", packed, *args)
    receipt = save(tmp_path / "receipt.json", record)
    assert invoke(capsys, "check", packed, receipt, *select)["minimum_weight"] == 1
    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    for option in ("--max-input-bytes", "--max-axis", "--max-edges", "--max-matrix-bits",
                   "--max-lift-comparison-units", "--max-bits"):
        assert invoke(capsys, "certify", CYCLIC, *args, option, 0, code=2)["status"] == "budget_exhausted"
    for option in ("--lean-max-axis", "--lean-max-bits"):
        result = invoke(capsys, "check", CYCLIC, receipt, *select, "--emit-lean-source", option, 0, code=2)
        assert result["status"] == "budget_exhausted"


def test_rejections_and_inconclusive_proposal(css, capsys, monkeypatch):
    args = ("certify", css, *Z, "--correction")
    assert invoke(capsys, *args, "0xa", "--max-entries", 0, code=2)["status"] == "inconclusive"
    for mask in ("1", "0x", "0x_1", "0x10", "0x1"):
        assert invoke(capsys, *args, mask, code=2)["status"] == "invalid_request"
    for flag, value in (("--max-iterations", -1), ("--max-entries", -1), ("--scale", 0), ("--max-axis", -1)):
        assert invoke(capsys, *args, "0x2", flag, value, code=2)["status"] == "invalid_request"
    # Distinct ordered sites of Hz share a syndrome. A proposed proof must be for the supplied site.
    x = ("certify", css, "--component", "x", "--syndrome", "0x1", "--correction")
    other = invoke(capsys, *x, "0x2")
    monkeypatch.setattr(minimum_prices, "propose_minimum_correction", lambda *a, **kw: other)
    assert invoke(capsys, *x, "0x1", code=2)["status"] == "verification_failed"


def test_untrusted_evidence_and_external_syndrome(css, capsys, tmp_path):
    record = invoke(capsys, "certify", css, *Z, "--correction", "0x2")
    path = save(tmp_path / "receipt.json", record)
    check = ("check", css, path)
    for syndrome, expected in (("0x1", "invalid_record"), ("0x4", "invalid_request")):
        assert invoke(capsys, *check, "--component", "z", "--syndrome", syndrome, code=2)["status"] == expected
    assert invoke(capsys, *check, *Z, "--max-input-bytes", css.stat().st_size, code=2)["status"] == "budget_exhausted"
    for change in (dict(weight=True), dict(capacity=1), dict(prices=[0, 0]), dict(lean_project="untrusted")):
        save(path, record | change)
        assert invoke(capsys, *check, *Z, code=2)["status"] == "invalid_record"
    path.write_text('{"weight":1,"weight":1}', encoding="utf-8")
    assert invoke(capsys, *check, *Z, code=2)["status"] == "invalid_request"


def test_explicit_lean_output_and_replay(css, capsys, tmp_path, monkeypatch):
    record = invoke(capsys, "certify", css, *Z, "--correction", "0x2")
    path = save(tmp_path / "receipt.json", record)
    check = ("check", css, path, *Z)
    monkeypatch.chdir(tmp_path)
    assert main(["minimum-correction", *map(str, check), "--emit-lean-source"]) == 0
    source = capsys.readouterr().out
    assert source.startswith("import QECLang.MinimumCorrection") and "theorem minimum" in source
    for option in ("--lean-max-work", "--lean-max-source-bytes"):
        assert invoke(capsys, *check, "--emit-lean-source", option, 0, code=2)["status"] == "budget_exhausted"
    for invalid in ("https://example.org", "//share/path", "."):
        assert invoke(capsys, *check, "--lean-project", invalid, code=2)["status"] == "invalid_request"
    project = tmp_path / "trusted"
    project.mkdir()
    (project / "lakefile.toml").touch()

    def verify(checks, syndrome, receipt, *, project, limits):
        assert project == tmp_path / "trusted" and limits.timeout_seconds == 9
        assert (checks.nrows, syndrome, receipt) == (2, 3, record)
        return dict(status="lean_literal_verified")

    monkeypatch.setattr(minimum, "verify_minimum_literal", verify)
    replay = (*check, "--lean-project", "trusted", "--lean-timeout-seconds", 9)
    assert invoke(capsys, *replay)["lean"]["status"] == "lean_literal_verified"

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(["lake"], 9)

    monkeypatch.setattr(minimum, "verify_minimum_literal", timeout)
    assert invoke(capsys, *replay, code=2)["status"] == "budget_exhausted"
