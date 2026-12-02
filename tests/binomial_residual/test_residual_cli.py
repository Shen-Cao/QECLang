import json
from pathlib import Path

from qeclang.cli import main


ROOT = Path(__file__).resolve().parents[2] / "examples"
RECTANGLE = ROOT / "constructions" / "binomial_rectangle.json"
WINDING = ROOT / "paulis" / "rectangle_z_loop.json"


def test_physical_syndromes_and_decoder_outcomes_across_both_cli_entries(tmp_path, capsys):
    def call(args, exit_code=0):
        assert main(list(map(str, args))) == exit_code
        return json.loads(capsys.readouterr().out)

    metric = tmp_path / "distance.json"
    metric.write_text(json.dumps(call(["binomial-distance", "certify", RECTANGLE])))
    cmd = ["binomial-residual", "classify", RECTANGLE, metric]
    receipt = tmp_path / "residual.json"
    verify = ["binomial-residual", "check", RECTANGLE, receipt]
    value = call(cmd + [WINDING])
    receipt.write_text(json.dumps(value))
    verified = call(verify)
    assert verified["classification"] == "logical" and verified["weight"] == 4
    assert verified["logical_components"] == [{"component": 0, "x": [0, 0], "z": [1, 0]}]
    value["logical_components"] = []
    receipt.write_text(json.dumps(value))
    assert call(verify, 2)["status"] == "invalid_record"

    cancelled = call(cmd + [WINDING, "--correction", WINDING])
    receipt.write_text(json.dumps(cancelled))
    assert call(verify)["classification"] == "stabilizer"
    assert cancelled["weight"] == 0 and cancelled["logical_components"] == []
    pauli = tmp_path / "y.json"
    pauli.write_text(json.dumps({"schema": "qeclang.sparse_pauli.v1", "x": [0], "z": [0]}))
    y = call(cmd + [pauli])
    assert y["syndrome"] == {"x_checks": [0, 18], "z_checks": [0, 5]} and y["weight"] == 1
    assert y["classification"] == "detectable" and y["logical_components"] is None
    receipt.write_text(json.dumps(y))
    assert call(verify)["syndrome"] == y["syndrome"]
    assert call(cmd + [pauli, "--max-input-sites", "1"], 2)["status"] == "budget_exhausted"
    assert call(verify + ["--max-input-bytes", "5"], 2)["status"] == "budget_exhausted"


def test_batch_cli_binds_the_expected_jobs_and_requires_explicit_prefix_inspection(tmp_path, capsys):
    def call(args, exit_code=0):
        assert main(list(map(str, args))) == exit_code
        return json.loads(capsys.readouterr().out)

    jobs = ROOT / "paulis" / "rectangle_workload.json"
    metric = tmp_path / "metric.json"
    metric.write_text(json.dumps(call(["binomial-distance", "certify", RECTANGLE, "--format", "certificate"])))
    command = ["binomial-residual", "batch", RECTANGLE, metric, jobs]
    output = tmp_path / "batch.json"
    verify = ["binomial-residual", "inspect-batch", RECTANGLE, jobs, output]
    full = call(command)
    output.write_text(json.dumps(full))
    assert call(verify)["verified_count"] == 4
    stopped = call(command + ["--max-cases", "2"], 2)
    output.write_text(json.dumps(stopped))
    assert call(verify, 2)["status"] == "incomplete"
    checked = call(verify + ["--allow-prefix"])
    assert checked["status"] == "checked_prefix" and checked["verified_count"] == 2
    different = json.loads(jobs.read_text())
    different["jobs"][-1]["error"] = different["jobs"][0]["error"]
    changed = tmp_path / "different.json"
    changed.write_text(json.dumps(different))
    assert call(["binomial-residual", "inspect-batch", RECTANGLE, changed, output,
                 "--allow-prefix"], 2)["status"] == "invalid_record"
