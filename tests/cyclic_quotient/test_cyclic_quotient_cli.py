import json
from pathlib import Path

from qeclang.analysis.certificate_io import verify_certificate_record
from qeclang.cli import main
from qeclang.constructions.records import load

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "constructions" / "generalized_bicycle_a2.json"


def test_a2_chart_classification_synthesis_and_native_witness(tmp_path, capsys):
    def call(args, code=0):
        assert main(list(map(str, args))) == code
        return json.loads(capsys.readouterr().out)

    def save(name, value):
        path = tmp_path / name
        path.write_text(json.dumps(value))
        return path

    def cmd(verb, *args):
        return ["cyclic-quotient", verb, EXAMPLE, *args]

    metric = call(cmd("certify"))
    chart = save("chart.json", metric)
    assert (metric["n"], metric["k"], metric["rank_x"], metric["rank_z"]) == (126, 28, 49, 49)
    assert call(cmd("check", chart))["status"] == "checked"
    assert call(cmd("certify", "--max-order", "62"), 2)["status"] == "budget_exhausted"
    word = call(cmd("synthesize", chart, "--sector", "x", "--coordinates", "0x0", "0x1"))
    proof = save("logical.json", word)
    assert word["status"] == "logical" and call(cmd("inspect-logical", proof))["kind"] == "logical"
    err = save("error.json", {"schema": "qeclang.sparse_pauli.v1", "x": word["operator"], "z": []})
    classified = call(cmd("classify", chart, err))
    assert classified["classification"] == "logical" and classified["coordinates"] == {
        "x": ["0x0", "0x1"], "z": ["0x0", "0x0"]}
    outcome = save("outcome.json", classified)
    assert call(cmd("inspect-residual", outcome))["status"] == "checked"
    assert call(cmd("classify", chart, err, "--correction", err))["classification"] == "stabilizer"
    assert call(cmd("native", proof, "--max-word-bits", "251"), 2)["status"] == "budget_exhausted"
    native = call(cmd("native", proof, "--format", "certificate"))
    assert verify_certificate_record(load(EXAMPLE).lower(), native)
    program = save("program.json", call(cmd("native", proof, "--format", "program")))
    run = save("run.json", call(["run", program]))
    claims = call(["run", program, "--inspect", run])["claims"]
    assert any(c.get("sector") == "x" and c.get("upper_bound") == word["weight"] for c in claims)
    old = classified["stabilizer_multipliers"]["x"]
    classified["stabilizer_multipliers"]["x"] = hex(int(old, 16) ^ 1)
    assert call(cmd("inspect-residual", save("changed.json", classified)), 2)["status"] == "invalid_record"
    metric["k"] += 1
    assert call(cmd("check", save("changed-chart.json", metric)), 2)["status"] == "invalid_record"
    zero = save("zero.json", call(cmd("synthesize", chart, "--sector", "z", "--coordinates", "0x0", "0x0")))
    assert call(cmd("inspect-logical", zero))["kind"] == "zero_class"
    assert call(cmd("native", zero), 2)["status"] == "zero_class"
