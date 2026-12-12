import json
from pathlib import Path

from qeclang.cli import main


EXAMPLES = Path(__file__).parents[2] / "examples" / "constructions"
A2 = EXAMPLES / "generalized_bicycle_a2.json"
SMALL = EXAMPLES / "shift_orbits_15.json"


def invoke(capsys, *args, code=0):
    assert main(list(map(str, args))) == code
    return json.loads(capsys.readouterr().out)


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_a2_receipt_and_independent_reader_budgets(tmp_path, capsys):
    report = invoke(capsys, "cyclic-portfolio", "run", A2, "--regions", 1, "--seed", 104729,
                    "--max-region-candidates", 511, "--max-through", 7)
    assert report["status"] == "exact" and (report["n"], report["k"], report["distance"]) == (126, 28, 8)
    path = save(tmp_path / "receipt.json", report)
    read = ("cyclic-portfolio", "inspect", A2, path)
    checked = invoke(capsys, *read)
    assert checked["status"] == "checked" and checked["distance"] == 8
    for cap in ("--max-axis", "--max-matrix-bits", "--max-lift-degree", "--max-cyclic-algebra-steps",
                "--max-exclusion-verify-steps"):
        limited = invoke(capsys, *read, cap, 0, code=2)
        assert limited["status"] == "budget_exhausted", cap
    report["distance"] = 9
    save(path, report)
    assert invoke(capsys, *read, code=2)["status"] == "invalid_record"


def test_bounded_symbolic_result_exports_an_inspectable_program_and_run(tmp_path, capsys):
    opts = ("--max-axis", 0, "--max-matrix-bits", 0)
    produce = ("cyclic-portfolio", "run", A2, *opts)
    report = invoke(capsys, *produce, code=2)
    assert report["status"] == "bounded"
    assert (report["lower_bound"], report["upper_bound"], report["distance"]) == (4, 20, None)
    receipt = save(tmp_path / "receipt.json", report)
    inspected = invoke(capsys, "cyclic-portfolio", "inspect", A2, receipt, *opts)
    assert inspected["status"] == "checked" and inspected["distance"] is None
    program = save(tmp_path / "proof.json", invoke(capsys, *produce, "--format", "program"))
    run = save(tmp_path / "run.json", invoke(capsys, *produce, "--format", "run"))
    review = invoke(capsys, "run", program, "--inspect", run, *opts)
    claim, = [row for row in review["claims"] if row["node"] == report["claim_node"]]
    assert (claim["lower_bound"], claim["upper_bound"]) == (4, 20)
    wrong = invoke(capsys, "cyclic-portfolio", "inspect", SMALL, receipt, code=2)
    assert wrong["status"] == "invalid_record"


def test_admission_and_refused_exports(tmp_path, capsys):
    produce = ("cyclic-portfolio", "run", SMALL)
    for form in ("receipt", "program", "run"):
        stopped = invoke(capsys, *produce, "--max-steps", 0, "--format", form, code=2)
        assert stopped["status"] == "budget_exhausted" and not stopped.get("program") and not stopped.get("run")
    refused = save(tmp_path / "stopped.json", stopped)
    assert invoke(capsys, "cyclic-portfolio", "inspect", SMALL, refused, code=2)["status"] == "no_evidence"
    assert invoke(capsys, *produce, "--max-input-bytes", 0, code=2)["status"] == "budget_exhausted"
    assert invoke(capsys, *produce, "--max-probes", -1, code=2)["status"] == "invalid_request"
    bad = tmp_path / "malformed.json"
    bad.write_text('{"k": 1, "k": 2}', encoding="utf-8")
    read = ("cyclic-portfolio", "inspect", SMALL, bad)
    assert invoke(capsys, *read, code=2)["status"] == "invalid_request"
    save(bad, {})
    assert invoke(capsys, *read, code=2)["status"] == "invalid_record"


def test_no_logicals_is_a_successful_empty_interval(tmp_path, capsys):
    manifest = json.loads(SMALL.read_text(encoding="utf-8"))
    manifest["a"]["entries"] = [[[[0]]]]
    source = save(tmp_path / "unit.json", manifest)
    result = invoke(capsys, "cyclic-portfolio", "run", source, "--max-axis", 0)
    assert result["status"] == "no_logicals"
    path = save(tmp_path / "receipt.json", result)
    checked = invoke(capsys, "cyclic-portfolio", "inspect", source, path, "--max-axis", 0)
    assert checked["status"] == "checked" and checked["k"] == 0
    assert checked["distance"] is checked["lower_bound"] is checked["upper_bound"] is None


def test_large_parent_uses_explicit_symbolic_limits_without_expansion(tmp_path, capsys):
    manifest = json.loads(SMALL.read_text(encoding="utf-8"))
    copies = 2**80
    order = 15 * copies
    manifest["orders"] = [order]
    for origin, block in enumerate(("a", "b"), start=1):
        for site in manifest[block]["entries"][0][0]:
            site[0] = origin + copies * site[0]
    source = save(tmp_path / "parent.json", manifest)
    opts = ("--max-lift-order", order, "--max-symbolic-sites", 2*order,
            "--max-program-integer-bits", 128, "--max-axis", 0, "--max-matrix-bits", 0)
    result = invoke(capsys, "cyclic-portfolio", "run", source, *opts)
    receipt = save(tmp_path / "large.json", result)
    checked = invoke(capsys, "cyclic-portfolio", "inspect", source, receipt, *opts)
    assert checked["status"] == "checked"
    assert (checked["n"], checked["k"], checked["distance"]) == (2*order, 4*copies, 3)
