import json
from pathlib import Path

from qeclang.cli import main


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "constructions" / "binomial_rectangle.json"


def test_rectangle_coordinate_budgets_and_native_workflow(tmp_path, capsys):
    def call(args, exit_code=0):
        assert main(list(map(str, args))) == exit_code
        return json.loads(capsys.readouterr().out)

    distance = tmp_path / "metric.json"
    distance.write_text(json.dumps(call(["binomial-distance", "certify", EXAMPLE])))
    produce = ["binomial-logical", "produce", EXAMPLE, distance, "--sector", "x"]
    assert call(produce + ["--max-factors", "1"], 2)["status"] == "budget_exhausted"
    assert call(produce + ["--max-coordinate-steps", "7"], 2)["status"] == "budget_exhausted"
    partial = call(produce + ["--max-coordinate-steps", "8"])
    assert partial["status"] == "operator_only" and partial["coordinate_steps"] == 8
    witness = tmp_path / "logical.json"
    witness.write_text(json.dumps(partial))
    check = ["binomial-logical", "check", EXAMPLE, witness]
    facts = call(check)
    assert (facts["weight"], facts["conjugate_weight"], facts["evidence"]) == (4, 6, "operator_only")
    assert call(check + ["--max-coordinate-steps", "7"], 2)["status"] == "budget_exhausted"
    paired = call(produce + ["--max-coordinate-steps", "20"])
    assert paired["coordinate_steps"] == 20 and paired["status"] == "paired"
    witness.write_text(json.dumps(paired))
    lowered = call(["binomial-logical", "native", EXAMPLE, witness, "--format", "program"])
    program = tmp_path / "proof.json"
    program.write_text(json.dumps(lowered))
    run = tmp_path / "run.json"
    run.write_text(json.dumps(call(["run", program])))
    result = call(["run", program, "--inspect", run])
    assert any(c.get("upper_bound") == 4 and c.get("sector") == "x" for c in result["claims"])
