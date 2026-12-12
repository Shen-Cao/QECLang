import json
from pathlib import Path

from qeclang.cli import main
from qeclang.constructions import LiftedProduct


EXAMPLES = Path(__file__).resolve().parents[3] / "examples" / "constructions"
A2 = EXAMPLES / "generalized_bicycle_a2.json"
ORBIT = EXAMPLES / "shift_orbits_15.json"


def invoke(capsys, verb, *args, code=0):
    assert main(["cyclic-quotient", verb, *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def save(path, record):
    path.write_text(json.dumps(record))
    return path


def test_a2_layers_without_binary_lowering(tmp_path, capsys, monkeypatch):
    def forbid_lowering(*args, **kwargs):
        raise AssertionError("unexpected binary expansion")

    monkeypatch.setattr(LiftedProduct, "lower", forbid_lowering)
    chart = save(tmp_path / "chart.json", invoke(capsys, "certify", A2))
    for through in (1, 2, 3):
        row = invoke(capsys, "low-weight", A2, chart, "--through", through, code=2)
        assert row["status"] == "bounded" and row["through"] == row["excluded_through"] == through
        assert (row["lower_bound"], row["upper_bound"]) == (through + 1, 20)
        receipt = save(tmp_path / "bounds.json", row)
        checked = invoke(capsys, "inspect-low-weight", A2, receipt)
        assert checked["status"] == "checked" and checked["distance"] is None
        assert (checked["n"], checked["k"], checked["lower_bound"]) == (126, 28, through + 1)


def test_bare_chart_exact_distance_and_invalid_bindings(tmp_path, capsys):
    chart = save(tmp_path / "chart.json", invoke(capsys, "certify", ORBIT, "--format", "certificate"))
    row = invoke(capsys, "low-weight", ORBIT, chart)
    assert row["through"] == 3 and row["status"] == "exact" and row["distance"] == 3
    path = save(tmp_path / "result.json", row)
    assert invoke(capsys, "inspect-low-weight", ORBIT, path)["distance"] == 3
    assert invoke(capsys, "inspect-low-weight", A2, path, code=2)["status"] == "invalid_record"
    row["lower_bound"] = 4
    altered = save(path, row)
    assert invoke(capsys, "inspect-low-weight", ORBIT, altered, code=2)["status"] == "invalid_record"
    receipt = invoke(capsys, "certify", ORBIT)
    receipt["rank_x"] -= 1
    assert invoke(capsys, "low-weight", ORBIT, save(chart, receipt), code=2)["status"] == "invalid_record"
    path.write_text('{"through":1,"through":3}')
    assert invoke(capsys, "inspect-low-weight", ORBIT, path, code=2)["status"] == "invalid_request"


def test_chart_and_structural_ceilings_are_independent(tmp_path, capsys):
    chart = save(tmp_path / "chart.json", invoke(capsys, "certify", A2))
    for option in ("--max-steps", "--max-order", "--max-terms", "--max-input-bytes"):
        assert invoke(capsys, "low-weight", A2, chart, option, 0, code=2)["status"] == "budget_exhausted"
    partial = invoke(capsys, "low-weight", A2, chart, "--max-low-weight-steps", 0, code=2)
    assert partial["status"] == "bounded" and partial["steps"] == partial["excluded_through"] == 0
    assert (partial["lower_bound"], partial["upper_bound"]) == (1, 20)
    path = save(tmp_path / "partial.json", partial)
    assert invoke(capsys, "inspect-low-weight", A2, path)["status"] == "checked"
    complete = invoke(capsys, "low-weight", A2, chart, code=2)
    refused = invoke(capsys, "inspect-low-weight", A2, save(path, complete),
                     "--max-low-weight-steps", 0, code=2)
    assert refused["status"] == "budget_exhausted"
    assert invoke(capsys, "low-weight", A2, chart, "--max-obligations", -1, code=2)["status"] == "invalid_request"


def test_stabilizer_obligation_and_zero_dimension(tmp_path, capsys):
    manifest = json.loads(ORBIT.read_text())
    manifest["orders"] = [6]
    manifest["a"]["entries"] = [[[[0], [2], [3], [5]]]]
    manifest["b"]["entries"] = [[[[0], [1]]]]
    source = save(tmp_path / "source.json", manifest)
    chart = save(tmp_path / "chart.json", invoke(capsys, "certify", source))
    partial = invoke(capsys, "low-weight", source, chart, "--max-obligations", 0, code=2)
    assert partial["excluded_through"] == 1 and partial["lower_bound"] == 2
    full = invoke(capsys, "low-weight", source, chart)
    assert full["distance"] == 3
    receipt = save(tmp_path / "result.json", full)
    refused = invoke(capsys, "inspect-low-weight", source, receipt, "--max-obligations", 0, code=2)
    assert refused["status"] == "budget_exhausted"
    manifest["a"]["entries"] = [[[[0]]]]
    save(source, manifest)
    save(chart, invoke(capsys, "certify", source))
    empty = invoke(capsys, "low-weight", source, chart)
    assert empty["status"] == "no_logicals" and empty["k"] == 0
    assert invoke(capsys, "inspect-low-weight", source, save(receipt, empty))["distance"] is None
