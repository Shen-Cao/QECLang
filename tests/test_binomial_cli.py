import json
from pathlib import Path

from qeclang.cli import main


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "constructions" / "binomial_13.json"


def test_cli_certifies_the_supplied_manifest_and_checks_the_saved_result(tmp_path, capsys):
    def call(argv, expected=0):
        assert main(argv) == expected
        return json.loads(capsys.readouterr().out)

    cmd = ["binomial-distance", "certify", str(EXAMPLE)]
    full = call(cmd)
    assert (full["n"], full["k"], full["d_x"], full["d_z"]) == (26, 2, 5, 5)
    receipt = tmp_path / "receipt.json"
    receipt.write_text(json.dumps(full))
    check = ["binomial-distance", "check", str(EXAMPLE), str(receipt)]
    assert call(check)["distance"] == 5
    full["d_z"] = 4
    receipt.write_text(json.dumps(full))
    assert call(check, 2)["status"] == "invalid_record"
    receipt.write_text(json.dumps(call(cmd + ["--format", "certificate"])))
    assert call(check)["status"] == "checked"
    assert call(cmd + ["--max-steps", "0"], 2)["status"] == "budget_exhausted"
    assert call(check + ["--max-input-bytes", "10"], 2)["status"] == "budget_exhausted"


def test_cli_emits_an_inspectable_large_symbolic_workflow(tmp_path, capsys):
    def call(argv):
        assert main(list(map(str, argv))) == 0
        return json.loads(capsys.readouterr().out)

    source = json.loads(EXAMPLE.read_text())
    r = 2**34
    order = 2*r*r
    source["orders"] = [order]
    source["b"]["entries"] = [[[[0], [2*r-1]]]]
    path = tmp_path / "construction.json"
    path.write_text(json.dumps(source))
    program = tmp_path / "program.json"
    program.write_text(json.dumps(call(["binomial-distance", "certify", path, "--format", "program"])))
    run = ["run", program, "--max-lift-order", order, "--max-symbolic-sites", 2*order,
           "--max-program-integer-bits", 256, "--max-matrix-bits", 0, "--max-axis", 0]
    saved = tmp_path / "saved.json"
    saved.write_text(json.dumps(call(run)))
    assert call(run + ["--replay", saved])["matches"]
    checked = call(run + ["--inspect", saved])
    assert any(c["predicate"] == "structural_css_distance" and c["distance"] == 2*r for c in checked["claims"])
