import json
from pathlib import Path

from qeclang.cli import main


EXAMPLES = Path(__file__).parents[2] / "examples"
A2 = EXAMPLES / "constructions" / "generalized_bicycle_a2.json"
A2_SPEC = EXAMPLES / "domains" / "a2_divisor.json"


def invoke(capsys, *args, code=0, command="cyclic-domain"):
    assert main([command, *map(str, args)]) == code
    return json.loads(capsys.readouterr().out)


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def spec(tmp_path, divisor="0x11", weight=4):
    return save(tmp_path / "spec.json", dict(schema="qeclang.cyclic_divisor_spec.v1", order=8,
                divisor=divisor, weight_a=weight, weight_b=weight, anchored=True))


def test_target_is_strict_and_inspection_checks_the_declared_target(tmp_path, capsys):
    source = spec(tmp_path)
    bound = invoke(capsys, "bound", source, "--max-candidates", 0, "--target", 3)
    assert bound["status"] == "bounded" and bound["candidates"] == 0
    assert (bound["upper_bound"], bound["target"], bound["verdict"]) == (2, 3, "ruled_out")
    saved = save(tmp_path / "bound.json", bound)
    check = ("inspect-bound", source, saved)
    assert invoke(capsys, *check, "--target", 3)["status"] == "checked"
    assert invoke(capsys, *check, "--target", 2, code=2)["status"] == "invalid_record"
    equal = invoke(capsys, "bound", source, "--target", 2)
    assert equal["upper_bound"] == 2 and equal["verdict"] == "unresolved"
    assert invoke(capsys, "inspect-bound", source, save(saved, equal))["status"] == "checked"


def test_witness_on_a_selected_member_and_independent_logical_check(tmp_path, capsys):
    domain = spec(tmp_path)
    bound = save(tmp_path / "bound.json", invoke(capsys, "bound", domain))
    manifest = invoke(capsys, "select", domain, 0, "--format", "construction")
    source = save(tmp_path / "source.json", manifest)
    cert = invoke(capsys, "certify", source, "--format", "certificate", command="cyclic-quotient")
    chart = save(tmp_path / "chart.json", cert)
    make = ("witness", domain, bound, source, chart)
    result = invoke(capsys, *make)
    assert result["status"] == "logical" and result["weight"] == 2
    witness = save(tmp_path / "logical.json", result)
    checked = invoke(capsys, "inspect-logical", source, witness, command="cyclic-quotient")
    assert checked["status"] == "checked" and checked["weight"] == 2
    for cap in ("--max-output-sites", "--max-steps", "--max-order", "--max-terms"):
        assert invoke(capsys, *make, cap, 0, code=2)["status"] == "budget_exhausted"
    cert["claim"]["k"] -= 2
    save(chart, cert)
    assert invoke(capsys, *make, code=2)["status"] == "invalid_record"


def test_a2_chart_receipt_and_tampering(tmp_path, capsys):
    row = invoke(capsys, "bound", A2_SPEC, "--max-candidates", 64)
    assert row["status"] == "bounded" and row["candidates"] <= 64
    path = save(tmp_path / "a2-bound.json", row)
    assert invoke(capsys, "inspect-bound", A2_SPEC, path)["status"] == "checked"
    report = invoke(capsys, "certify", A2, command="cyclic-quotient")
    chart = save(tmp_path / "a2-chart.json", report)
    make = ("witness", A2_SPEC, path, A2, chart)
    logical = invoke(capsys, *make)
    assert logical["weight"] == row["upper_bound"]
    witness = save(tmp_path / "a2-logical.json", logical)
    assert invoke(capsys, "inspect-logical", A2, witness, command="cyclic-quotient")["status"] == "checked"
    report["k"] += 2
    save(chart, report)
    assert invoke(capsys, *make, code=2)["status"] == "invalid_record"
    row["upper_bound"] = 1
    save(path, row)
    assert invoke(capsys, "inspect-bound", A2_SPEC, path, code=2)["status"] == "invalid_record"


def test_unavailable_and_empty_domains_are_distinct(tmp_path, capsys):
    trivial = spec(tmp_path, "0x1", 3)
    assert invoke(capsys, "bound", trivial, code=2)["status"] == "unavailable"
    impossible = spec(tmp_path, "0x3", 3)
    assert invoke(capsys, "count", impossible)["size"] == 0
    result = invoke(capsys, "bound", impossible)
    assert result["status"] == "bounded" and result["scope"] == "positive_dimension_members"


def test_independent_budgets_and_strict_json(tmp_path, capsys):
    domain = spec(tmp_path)
    bound = save(tmp_path / "bound.json", invoke(capsys, "bound", domain))
    for request in (("bound", domain), ("inspect-bound", domain, bound)):
        for cap in ("--max-input-bytes", "--max-steps", "--max-order", "--max-terms"):
            assert invoke(capsys, *request, cap, 0, code=2)["status"] == "budget_exhausted"
    assert invoke(capsys, "bound", domain, "--target", "true", code=2)["status"] == "invalid_request"
    assert invoke(capsys, "bound", domain, "--max-candidates", -1, code=2)["status"] == "invalid_request"
    bound.write_text('{"word":"0x1", "word":"0x1"}', encoding="utf-8")
    assert invoke(capsys, "inspect-bound", domain, bound, code=2)["status"] == "invalid_request"
