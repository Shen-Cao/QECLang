from importlib import import_module
import json
from pathlib import Path

import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"scripts"))
    return import_module("simplex_gap.posterior_benchmark")


def test_reversal_and_endpoint_sweeps(study, capsys):
    assert study.main(["--smoke"]) == 0
    _, example, zero, one, half, summary = map(json.loads, capsys.readouterr().out.splitlines())
    assert summary["valid_campaign"] and example["posterior"]["strict_reversal"]
    assert example["enumerated"]["words"] == 131072
    assert zero["impossible_observations"] == one["impossible_observations"] == 7
    assert half["syndromes"] == 256 and half["map_success"] == [1, 8]


def test_detects_altered_class_and_total_masses(study, monkeypatch):
    old = study.all_syndromes
    for alter in (lambda table: table.update(map_success_mass=0),
                  lambda table: table["rows"][0]["masses"].reverse()):
        def modified(*args, **kwargs):
            table = old(*args, **kwargs)
            alter(table)
            return table

        monkeypatch.setattr(study, "all_syndromes", modified)
        with pytest.raises(ArithmeticError):
            study.census(2, 3, 1, 4)
