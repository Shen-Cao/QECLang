import json
from pathlib import Path

from qeclang.cli import main


EXAMPLE = Path(__file__).resolve().parents[3] / "examples" / "constructions" / "shift_orbits_15.json"


def test_code_wide_distance_partial_coverage_and_original_site_witness(tmp_path, capsys):
    def call(verb, *args, code=0):
        assert main(["cyclic-quotient", verb, str(EXAMPLE), *map(str, args)]) == code
        return json.loads(capsys.readouterr().out)

    def save(name, row):
        path = tmp_path / name
        path.write_text(json.dumps(row))
        return path

    chart = save("chart.json", call("certify", "--format", "certificate"))
    report = call("distance", chart)
    assert report["coverage_complete"] and report["covered_labels"] == 15
    assert [row["period"] for row in report["orbits"]] == [3]*5
    receipt = save("distance.json", report)
    verdict = call("inspect-distance", receipt)
    assert verdict["distance"] == verdict["d_x"] == verdict["d_z"] == 3
    physical = save("witness.json", call("distance-witness", receipt))
    assert call("inspect-logical", physical)["weight"] == 3
    assert call("native", physical)["status"] == "checked"
    assert call("distance-witness", receipt, "--max-algebra-steps", "0", code=2)["status"] == "budget_exhausted"
    partial = call("distance", chart, "--max-orbits", "0", code=2)
    assert not partial["coverage_complete"] and partial["covered_labels"] == 0
    subset = save("limited.json", partial)
    reviewed = call("inspect-distance", subset)
    assert reviewed["attainable"] and reviewed["lower_bound"] == 1 and reviewed["upper_bound"] == 3
    assert call("distance-witness", subset)["weight"] == 3
    report["orbits"][0]["period"] = 15   # returns to the label, but is not its first return
    assert call("inspect-distance", save("overcount.json", report), code=2)["status"] == "invalid_record"
