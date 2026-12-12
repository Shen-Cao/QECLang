from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("benchmark_divisor_bound")


def test_forced_parity_can_require_either_block(campaign):
    supports = [(0, 1), (0, 2), (0, 3)]
    row = campaign.observe("census", (4, 1, 2, 2, True), supports, supports)
    assert row["status"] == "checked", row
    assert row["inspection"]["effective_divisor"] == "0x3"
    assert row["result"]["upper_bound"] == 4 and row["result"]["verdict"] == "unresolved"
    assert row["counts"]["materialized"] == 9 and row["distances"] == {"2": 9}
    assert row["examples"]["logical/stabilizer"]["witness"]["operator"] == [0, 1, 2, 3]
    assert row["examples"]["stabilizer/logical"]["witness"]["operator"] == [4, 5, 6, 7]


def test_no_forced_factor_and_no_logicals_are_distinct(campaign):
    no_factor = campaign.observe("census", (3, 1, 3, 3, True), [(0, 1, 2)], [(0, 1, 2)])
    assert no_factor["status"] == "checked" and no_factor["distances"] == {"2": 1}
    assert no_factor["counts"]["without_bound"] == 1 and not no_factor["examples"]
    zero_k = campaign.observe("census", (3, 1, 1, 0, True), [(0,)], [()])
    assert zero_k["status"] == "checked" and zero_k["inspection"]["upper_bound"] == 1
    assert zero_k["counts"]["no_logicals"] == 1 and not zero_k["distances"]


def test_invalid_bound_and_nonmember_controls(campaign):
    controls = {r["case"]: r for r in campaign.controls()}
    assert len(controls) == 8 and all(r["status"] == "checked" for r in controls.values())
    assert controls["forged_word"]["inspection"]["status"] == "invalid_record"
    assert controls["max_steps"]["inspection"]["status"] == "budget_exhausted"
    assert controls["unanchored"]["witness"]["operator"] is None
