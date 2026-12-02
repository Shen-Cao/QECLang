import json
from pathlib import Path

from qeclang.cli import main


RECTANGLE = Path(__file__).resolve().parents[1] / "examples" / "constructions" / "binomial_rectangle.json"


def test_separate_factor_count_order_and_volume_limits_across_cli_and_workflow(tmp_path, capsys):
    def call(args, exit_code=0):
        assert main(list(map(str, args))) == exit_code
        return json.loads(capsys.readouterr().out)

    raw = json.loads(RECTANGLE.read_text())
    raw["orders"] = [1]*16 + raw["orders"]
    for seed in ("a", "b"):
        terms = raw[seed]["entries"][0][0]
        terms[:] = [[0]*16 + term for term in terms]
    manifest = tmp_path / "product.json"
    manifest.write_text(json.dumps(raw))
    certify = ["binomial-distance", "certify", manifest]
    assert call(certify, 2)["status"] == "budget_exhausted"
    wide = certify + ["--max-factors", "18"]
    value = call(wide)
    assert (value["n"], value["k"], value["d_x"], value["d_z"]) == (48, 2, 4, 4)
    receipt = tmp_path / "evidence.json"
    receipt.write_text(json.dumps(value))
    assert call(["binomial-distance", "check", manifest, receipt, "--max-factors", "18"])["distance"] == 4
    program = tmp_path / "program.json"
    program.write_text(json.dumps(call(wide + ["--format", "program"])))
    run = ["run", program, "--max-lift-factors", "18", "--max-lift-order", "6",
           "--max-axis", "0", "--max-matrix-bits", "0", "--max-symbolic-sites", "48"]
    call(run, 2)
    run += ["--max-lift-group-size", "24"]
    output = tmp_path / "run.json"
    output.write_text(json.dumps(call(run)))
    assert call(run + ["--replay", output])["matches"]
    assert any(c.get("distance") == 4 for c in call(run + ["--inspect", output])["claims"])
