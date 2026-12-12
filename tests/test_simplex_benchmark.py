from importlib import import_module
import json
from pathlib import Path

import pytest


@pytest.fixture
def driver(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1]/"scripts"))
    return import_module("simplex_gap.benchmark")


def test_smoke_contains_each_validation_mode(driver, capsys):
    assert driver.main(["--smoke"]) == 0
    protocol, *rows, summary = map(json.loads, capsys.readouterr().out.splitlines())
    assert protocol["kind"] == "protocol" and protocol["smoke"] is True
    assert summary["valid_campaign"]
    assert [r["kind"] for r in rows] == ["finite"]*4 + ["lines"]*3 + ["sparse"]*3 + ["symbolic"]
    for row in rows[:4]:
        assert row["projections"] == 1 << row["oracle"]["seed"]["rank"]
    assert rows[6]["result"]["lines"] == 35
    assert rows[9]["profile"]["n"] == 197 and rows[9]["profile"]["minimum_weight"] == 7
    assert "locality" not in rows[10] and rows[10]["profile"]["m"] == 16


@pytest.mark.parametrize("field", ["multiplicity", "d_z", "logical_classes", "rank_x", "price_ratio"])
def test_oracle_disagreement_rejects_the_campaign(driver, capsys, monkeypatch, field):
    original = driver.oracle
    monkeypatch.setattr(driver, "oracle", lambda m, b: {**original(m, b), field: -1})
    assert driver.main(["--smoke"]) == 2
    _, summary = map(json.loads, capsys.readouterr().out.splitlines())
    assert not summary["valid_campaign"] and field in summary["reason"]


def test_independent_local_mixture_is_required(driver, capsys, monkeypatch):
    original = driver.inspect_simplex_xor
    monkeypatch.setattr(driver, "inspect_simplex_xor", lambda *a: {**original(*a), "ones_mass": [2, 3]})
    assert driver.main(["--smoke"]) == 2
    assert "convex decomposition" in capsys.readouterr().out


def test_transition_benchmark_controls_and_timing_scopes(driver, capsys, monkeypatch):
    study = import_module("simplex_gap.trellis_benchmark")
    assert study.main(["--smoke"]) == 0
    rows = list(map(json.loads, capsys.readouterr().out.splitlines()))
    assert rows[-1]["valid_campaign"] and rows[-1]["transitions"] == 2
    assert sum(r["result"]["newly_resolved"] for r in rows if r["kind"] == "physical") == 85
    assert sum(r["result"]["newly_counted"] for r in rows if r["kind"] == "physical") == 185
    assert rows[-2]["projection"]["status"] == "bounded"
    assert "max_states" in rows[-2]["reason"]
    reference = study.transition_oracle
    monkeypatch.setattr(study, "transition_oracle", lambda *a: {**reference(*a), "multiplicity": 0})
    with pytest.raises(ArithmeticError, match="multiplicity"):
        study._compare(2, 3, [0, 2])
