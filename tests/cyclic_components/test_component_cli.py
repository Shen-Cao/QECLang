import json
from pathlib import Path

from qeclang.cli import main


FIXTURE = Path(__file__).resolve().parents[2] / "examples" / "constructions" / "four_shifted_copies.json"


def invoke(capsys, *args, code=0):
    assert main([str(arg) for arg in args]) == code
    return json.loads(capsys.readouterr().out)


def save(path, value):
    path.write_text(json.dumps(value))
    return path


def test_factor_export_map_roundtrip_and_envelope_binding(tmp_path, capsys):
    result = invoke(capsys, "cyclic-components", "factor", FIXTURE)
    assert result["copies"] == 4 and result["child_order"] == 15
    factor = save(tmp_path / "factor.json", result)
    assert invoke(capsys, "cyclic-components", "check", FIXTURE, factor)["status"] == "checked"
    child = invoke(capsys, "cyclic-components", "factor", FIXTURE, "--format", "child")
    assert child == json.loads(FIXTURE.with_name("shift_orbits_15.json").read_text())
    embedded = invoke(capsys, "cyclic-components", "embed", FIXTURE, factor, "--component", 3, "--labels", 14, 15)
    assert embedded["labels"] == [0, 61]
    assert invoke(capsys, "cyclic-components", "project", FIXTURE, factor, "--labels", 0, 61)["labels"] == [[3,14], [3,15]]
    assert invoke(capsys, "cyclic-components", "embed", FIXTURE, factor, "--component", 0,
                  "--kind", "z_check", "--labels", 0)["labels"] == [59]
    assert invoke(capsys, "cyclic-components", "project", FIXTURE, factor, "--labels", 0, 61,
                  "--max-map-indices", 1, code=2)["status"] == "budget_exhausted"
    assert invoke(capsys, "cyclic-components", "factor", FIXTURE, "--max-factor-steps", 0,
                  code=2)["status"] == "budget_exhausted"
    result["origin_a"] += 1
    bad = save(tmp_path / "changed.json", result)
    assert invoke(capsys, "cyclic-components", "check", FIXTURE, bad, code=2)["status"] == "invalid_record"


def test_child_only_distance_and_reuse_on_a_different_parent(tmp_path, capsys):
    opts = ("--max-child-order", 15)
    original = invoke(capsys, "cyclic-components", "distance", FIXTURE, *opts)
    assert (original["n"], original["k"], original["distance"]) == (120, 16, 3)
    archived = save(tmp_path / "archived.json", original)
    assert invoke(capsys, "cyclic-components", "inspect-distance", FIXTURE, archived, *opts)["status"] == "checked"
    # The new parent has no affordable packed or parent-polynomial representation.
    copies = 1 << 1024
    parent = json.loads(FIXTURE.read_text())
    parent["orders"] = [15*copies]
    parent["a"]["entries"] = [[[[43+i*copies] for i in (0,13,14)]]]
    parent["b"]["entries"] = [[[[97+i*copies] for i in (0,1,3,4)]]]
    giant = save(tmp_path / "giant.json", parent)
    factor = save(tmp_path / "giant-factor.json",
                  invoke(capsys, "cyclic-components", "factor", giant, "--format", "certificate"))
    transported = invoke(capsys, "cyclic-components", "transport", giant, factor, archived, *opts)
    assert (transported["n"], transported["k"], transported["distance"]) == (30*copies, 4*copies, 3)
    assert transported["source"] != original["source"] and transported["child"] == original["child"]
    receipt = save(tmp_path / "transported.json", transported)
    checked = invoke(capsys, "cyclic-components", "inspect-distance", giant, receipt, *opts)
    assert checked["status"] == "checked" and checked["distance"] == 3
    transported["k"] += 1
    assert invoke(capsys, "cyclic-components", "inspect-distance", giant,
                  save(receipt, transported), code=2)["status"] == "invalid_record"
