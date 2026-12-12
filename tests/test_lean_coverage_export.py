from dataclasses import replace
from importlib import import_module
import json
import os
from pathlib import Path
import subprocess

import pytest

from qeclang.decoding.coverage_certificate import certify_coverage_cut
from qeclang.interop.coverage import CoverageReplayLimits, render_coverage_literal, verify_coverage_literal


ROOT = Path(__file__).parents[1]


@pytest.fixture
def cli(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT/"scripts"))
    return import_module("coverage_proof.__main__")


def _record(cli, case):
    checks, syndrome, state = cli.example(case)
    record = certify_coverage_cut(checks, syndrome, **state)
    assert record is not None
    return (checks, syndrome, record), state


@pytest.mark.parametrize("name,rule", [("node", "checkCut_sound"), ("child", "checkChild_sound")])
def test_real_literal_uses_typed_charged_rows_and_actual_masks(cli, name, rule):
    args, opts = _record(cli, name)
    text = render_coverage_literal(*args, **opts)
    assert "def rows : Demands 126" in text and rule in text
    assert "def budget : Nat := 4" in text and "def cap : Nat := 60" in text
    assert ("containsSite" in text) == (name == "child")
    assert "native_decide" not in text
    literals = []
    for line in text.splitlines():
        if "Bits.nil" in line:
            bits = [token.split()[0] for token in line.split("Bits.cons ")[1:]]
            assert len(bits) == 126
            literals.append(sum((value == "true") << i for i, value in enumerate(bits)))
    checks, _, proof = args
    expected = [((1 << 126)-1) ^ opts["forbidden"]]
    expected.extend(row for row, price in zip(checks.rows, proof["prices"], strict=True) if price)
    if name == "child":
        expected.append(1 << 68)
    assert literals == expected


def test_reject_before_subprocess_and_cleanup_generated_files(cli, tmp_path):
    args, opts = _record(cli, "small")
    calls = []

    def capture(command, **options):
        assert options["cwd"] == tmp_path and options["timeout"] == 90
        calls.append(command)
        if len(calls) == 2:
            assert Path(command[-1]).read_text() == render_coverage_literal(*args, **opts)

    for field in ("max_axis", "max_bits", "max_work", "max_source_bytes"):
        limits = replace(CoverageReplayLimits(), **{field: 0})
        with pytest.raises(ValueError, match=field):
            verify_coverage_literal(*args, project=tmp_path, runner=capture, limits=limits, **opts)
    with pytest.raises(ValueError):
        render_coverage_literal(*args[:2], dict(args[2], capacity="1\n#eval 42"), **opts)
    assert not calls
    result = verify_coverage_literal(*args, project=tmp_path, runner=capture, **opts)
    assert result["predicate"] == "coverage_node" and len(calls) == 2
    assert not Path(calls[1][-1]).exists()


def test_supplied_certificate_and_malformed_controls(cli, capsys, tmp_path):
    path = tmp_path/"price.json"
    assert cli.main(["small", "--emit-certificate"]) == 0
    proof = json.loads(capsys.readouterr().out)
    path.write_text(json.dumps(proof))
    assert cli.main(["small", "--emit-source", "--certificate", str(path)]) == 0
    assert "theorem excluded" in capsys.readouterr().out
    for invalid in ('{"capacity":1,"capacity":1}', json.dumps(dict(proof, forbidden="0x1")),
                    json.dumps(dict(proof, prices=[0]*8)), " "*65537):
        path.write_text(invalid)
        assert cli.main(["small", "--certificate", str(path)]) == 2
        assert json.loads(capsys.readouterr().out)["status"] == "refused"


@pytest.mark.skipif(os.getenv("QECLANG_TEST_LEAN") != "1", reason="optional Lean integration")
@pytest.mark.parametrize("name", ["node", "child"])
def test_lean_accepts_order63_local_exclusion(cli, name):
    args, opts = _record(cli, name)
    result = verify_coverage_literal(*args, project=ROOT/"formal", **opts)
    assert result["status"] == "lean_literal_verified" and result["width"] == 126


@pytest.mark.skipif(os.getenv("QECLANG_TEST_LEAN") != "1", reason="optional Lean integration")
def test_lean_refuses_non_strict_price_cut_after_translation(cli, tmp_path):
    args, opts = _record(cli, "small")
    literal = render_coverage_literal(*args, **opts)
    changed = literal.replace("budget : Nat := 2", "budget : Nat := 3")
    assert changed != literal
    path = tmp_path/"Invalid.lean"
    path.write_text(changed)
    cmd = ["lake", "env", "lean", str(path)]
    result = subprocess.run(cmd, cwd=ROOT/"formal", timeout=60, capture_output=True, text=True)
    assert result.returncode != 0 and "decide" in result.stdout
