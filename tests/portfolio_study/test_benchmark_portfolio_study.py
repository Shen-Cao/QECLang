from importlib import import_module
import json
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("benchmark_portfolio_study")


def test_smoke_runs_only_the_development_stream(campaign, tmp_path, capsys):
    path = tmp_path / "studies"
    assert campaign.main(["--smoke", "--output-dir", str(path)]) == 0
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    protocol, summary = records[0], records[-1]
    assert protocol["cohort"] == "smoke" and protocol["streams"] == [[7, 11]]
    assert summary["valid_campaign"] and len(list(path.glob("*.sqlite"))) == 3
    assert len([r for r in records if r["kind"] == "reassessment"]) == summary["distinct_winners"]
    arms = [r for r in records if r["kind"] == "arm"]
    assert {r["arm"] for r in arms} == {"symbolic", "physical", "automated"}
    for arm in arms:
        totals = summary["arm_totals"][arm["arm"]]
        assert arm["prefix"]["trials"] == 6 and arm["audit"]["verified_trials"] == 12
        assert totals["search"]["scored"] <= totals["search"]["evaluations"] <= 8
        assert totals["search"]["production_steps"] <= 400_000
        assert all(t["production_steps"] <= 120_000 for t in arm["trials"])
        assert totals["workflow_verification"] == arm["audit"]["reader_usage"]["workflow"]
    with pytest.raises(SystemExit):
        campaign.main(["--smoke", "--output-dir", str(path)])


def test_distance_comparison_preserves_uncertainty(campaign):
    def winner(source, a, b):
        return {"source": source, "reassessed": [a, b]}

    compare = campaign.distance_change
    assert compare(winner("a", 5, 7), winner("b", 3, 6)) == ("unresolved", None)
    assert compare(winner("a", 5, 7), winner("b", 3, 4)) == ("higher", None)
    assert compare(winner("a", 3, 3), winner("b", 5, 5)) == ("lower", -2)
    assert compare(winner("a", 3, 7), winner("a", 3, 7)) == ("equal", None)
    assert compare(None, winner("a", 3, 5)) == ("no_incumbent", None)
