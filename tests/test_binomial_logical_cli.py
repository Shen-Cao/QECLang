import json
from pathlib import Path

from qeclang.cli import main


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "constructions" / "binomial_13.json"


def test_physical_logical_cli_and_native_witness_program(tmp_path, capsys):
    def call(args, code=0):
        assert main(list(map(str, args))) == code
        return json.loads(capsys.readouterr().out)

    distance = tmp_path / "distance.json"
    distance.write_text(json.dumps(call(["binomial-distance", "certify", EXAMPLE])))
    logical = tmp_path / "logical.json"
    primary = call(["binomial-logical", "produce", EXAMPLE, distance, "--sector", "z", "--format", "certificate"])
    logical.write_text(json.dumps(primary))
    checked = call(["binomial-logical", "check", EXAMPLE, logical])
    assert checked["evidence"] == "paired" and checked["weight"] == checked["distance"] == 5
    native = ["binomial-logical", "native", EXAMPLE, logical]
    assert call(native + ["--max-word-bits", "0"], 2)["status"] == "budget_exhausted"
    program = tmp_path / "physical.json"
    program.write_text(json.dumps(call(native + ["--format", "program"])))
    saved = tmp_path / "physical-run.json"
    saved.write_text(json.dumps(call(["run", program])))
    claims = call(["run", program, "--inspect", saved])["claims"]
    assert any(c.get("sector") == "z" and c.get("upper_bound") == 5 for c in claims)


def test_operator_only_is_checkable_at_a_large_cyclic_order(tmp_path, capsys):
    def call(args, code=0):
        assert main(list(map(str, args))) == code
        return json.loads(capsys.readouterr().out)

    source = json.loads(EXAMPLE.read_text())
    order = 2**140 + 1
    source["orders"] = [order]
    source["b"] = source["a"]
    manifest = tmp_path / "skew.json"
    manifest.write_text(json.dumps(source))
    distance = tmp_path / "distance.json"
    distance.write_text(json.dumps(call(["binomial-distance", "certify", manifest, "--format", "certificate"])))
    row = call(["binomial-logical", "produce", manifest, distance, "--sector", "x", "--max-path-steps", "2"])
    assert row["status"] == "operator_only"
    logical = tmp_path / "partial.json"
    logical.write_text(json.dumps(row))
    checked = call(["binomial-logical", "check", manifest, logical])
    assert checked["evidence"] == "operator_only" and checked["weight"] == 2 and checked["conjugate_weight"] == order
    assert call(["binomial-logical", "native", manifest, logical], 2)["certificate"] is None
