from importlib import import_module
import json
from pathlib import Path

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.codes import CSSCode
from qeclang.decoding.minimum_certificate import make_minimum_correction


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("branch_study.minima")


def _ties(study):
    # Syndrome 1 has two weight-two solutions, 3 and 5. OSD keeps 5.
    checks = BinaryMatrix((1, 7), 9)
    code = CSSCode(BinaryMatrix((), 9), checks)
    search = study.BranchDecoder(checks, **study.protocol.OPTIONS).decode(1)
    assert search.error == 3
    x = dict(baseline="osd0", iterations=30, replaced=False,
             search=dict(status="found", weight=2, error="0x3", nodes=search.nodes))
    z = dict(baseline="converged", iterations=0, replaced=False, search=None)
    original = dict(syndrome={"sx": "0x0", "sz": "0x1"}, validated_correction={"x": "0x5", "z": "0x0"})
    rows = [{"schema": "qeclang.bp_branch_trial.v1", "sectors": {"x": x, "z": z},
             "trial": dict(trial_index=i, source=original, target=original)} for i in range(2)]
    sectors = {s: dict.fromkeys(study._COUNTERS, 0) for s in ("x", "z")}
    sectors["x"].update(osd0=2, iterations=60, found=2, nodes=2*search.nodes, peak_nodes=search.nodes)
    sectors["z"]["converged"] = 2
    return code, rows, {"sectors": sectors}


def test_every_occurrence_including_equal_weight_solutions_is_checked(study):
    code, rows, record = _ties(study)
    result = study._evaluate(code, b"".join(map(study._encode, rows)), record, 2)
    assert result["packing"]["x"]["ties"] == result["found"] == result["certified"] == 2
    assert result["first_success"]["pair_32"] == 2
    costs = result["stages"]["pair_32"]
    assert costs["calls"] == costs["retained_rows"] == 2
    assert costs["proof_bytes"] > costs["price_bytes"] > 0
    example = result["examples"]["first_extended"]
    assert example["correction"] == "0x3" and example["trial_index"] == 0 and example["sector"] == "x"
    assert study.check_redundant_minimum(code.hz, 1, example["receipt"])
    rows[0]["sectors"]["x"]["search"]["error"] = "0x5"
    with pytest.raises(ValueError, match="packing result"):
        study._evaluate(code, b"".join(map(study._encode, rows)), record, 2)


def test_a_correct_minimum_for_a_different_word_is_refused(study, monkeypatch):
    checks = BinaryMatrix((7,), 3)
    other = make_minimum_correction(checks, 1, 2, [1])
    monkeypatch.setattr(study, "propose_minimum_correction", lambda *args, **kwargs: other)
    with pytest.raises(ValueError, match="submitted packing correction"):
        study._prove(checks, 1, 1, study._stages())


def test_inconclusive_proposals_leave_both_occurrences_unresolved(study, monkeypatch):
    code, rows, record = _ties(study)
    calls = []
    monkeypatch.setattr(study, "propose_minimum_correction", lambda *args, **kwargs: None)
    monkeypatch.setattr(study, "propose_redundant_minimum", lambda *args, pair_rows: calls.append(pair_rows))
    result = study._evaluate(code, b"".join(map(study._encode, rows)), record, 2)
    assert calls == [32, 128, 1024]*2
    assert result["unresolved"] == 2 and result["certified"] == 0
    assert result["examples"]["first_unresolved"]["receipt"] is None
    assert result["examples"]["first_unresolved"] == result["unresolved_examples"][0]
    assert all(cost["inconclusive"] == 2 for cost in result["stages"].values())
    many = [{**rows[0], "trial": {**rows[0]["trial"], "trial_index": i}} for i in range(10)]
    for counts in record["sectors"].values():
        for name in counts:
            if name != "peak_nodes":
                counts[name] *= 5
    capped = study._evaluate(code, b"".join(map(study._encode, many)), record, 10)
    assert capped["unresolved"] == 10
    assert [r["trial_index"] for r in capped["unresolved_examples"]] == list(range(8))


def test_no_results_without_an_admitted_campaign(study, tmp_path, capsys):
    path = tmp_path / "campaign.jsonl"
    path.write_text("")
    assert study.main([str(path), str(tmp_path), "--smoke"]) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "refused" and "conditions" not in report
