import json
from pathlib import Path

from qeclang.cli import main


EXAMPLE = Path(__file__).resolve().parents[3] / "examples" / "constructions" / "short_span_31.json"


def test_minimum_upper_materialization_and_native_verification(tmp_path, capsys):
    def call(verb, *args, exit_code=0):
        assert main(["cyclic-quotient", verb, str(EXAMPLE), *map(str, args)]) == exit_code
        return json.loads(capsys.readouterr().out)

    def save(name, data):
        path = tmp_path / name
        path.write_text(json.dumps(data))
        return path

    chart = save("chart.json", call("certify", "--format", "certificate"))
    args = [chart, "--sector", "z", "--coordinates", "0x1", "0x0"]
    baseline = call("synthesize", *args)
    minimum = call("minimize", *args)
    assert 0 < minimum["upper_bound"] == minimum["lower_bound"] < baseline["weight"]
    raw = save("minimum.json", minimum)
    verified = call("inspect-minimum", raw)
    assert verified["exact"] and verified["minimum"] == minimum["upper_bound"]
    tight = call("inspect-minimum", raw, "--max-transitions", 0, exit_code=2)
    assert tight["status"] == "budget_exhausted" and tight["attainable"] and tight["minimum"] is None
    pair = call("materialize", raw)
    pair_path = save("pair.json", pair)
    assert pair["weight"] == minimum["upper_bound"] and pair["status"] == "logical"
    assert call("inspect-logical", pair_path)["boundary_multiplier"] == minimum["boundary_multiplier"]
    assert call("native", pair_path)["status"] == "checked"
    assert call("materialize", raw, "--max-output-sites", 0, exit_code=2)["status"] == "budget_exhausted"
    # Attainment can be checked without upgrading the supplied lower claim.
    exaggerated = dict(minimum, lower_bound=baseline["weight"], upper_bound=baseline["weight"],
                       boundary_multiplier="0x0")
    alleged = save("false-minimum.json", exaggerated)
    assert call("inspect-minimum", alleged, exit_code=2)["status"] == "invalid_record"
    feasible = call("materialize", alleged)
    assert feasible["weight"] == baseline["weight"] and "minimum" not in feasible
    pair["boundary_multiplier"] = "0x0"
    assert call("inspect-logical", save("changed.json", pair), exit_code=2)["status"] == "invalid_record"
    bounded = call("minimize", *args, "--max-span", "0", exit_code=2)
    assert bounded["status"] == "bounded" and bounded["upper_bound"] == baseline["weight"]
    checked = call("inspect-minimum", save("bounded.json", bounded))
    assert checked["status"] == "checked" and not checked["exact"]
