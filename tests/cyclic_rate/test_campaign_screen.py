from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("benchmark_rate_screen")


def test_small_physical_target_and_repeated_root_controls(campaign):
    for args, target, verdict in (
        ((3, 1, 1, 0), 2, "empty"), ((4, 0, 2), 2, "ruled_out"), ((5, 2, 2), 3, "unresolved"),
    ):
        row = campaign.observe(campaign.CyclicRateSpec(*args), target=target)
        assert row["status"] == "checked", row.get("reason")
        assert row["inspection"]["verdict"] == verdict
        assert row["oracle"]["attain_target"] <= row["inspection"]["remaining_pairs"]


def test_invertible_unit_carries_a_witness_to_another_domain(campaign):
    spec = campaign.CyclicRateSpec(7, 3, 3, 6)
    result = campaign.screen_cyclic_rate(spec, target=5)
    rows = campaign.samples(spec, result)
    assert len(rows) == 6
    assert {r["domain"] for r in rows} == {0, 1}
    assert all(r["rank_x"] == r["rank_z"] == 4 and r["k"] == 6 for r in rows)
    assert all((int(r["operator"], 16) & int(r["dual"], 16)).bit_count() % 2 for r in rows)


def test_eligible_class_shared_with_rejected_domain_is_removed(campaign):
    row = campaign.observe(campaign.FOCAL[0], large=True, target=9)
    assert row["status"] == "checked", row.get("reason")
    assert row["counts"]["anchored_pairs"]["eliminated_by_overlap"] == 13225
    assert row["result"]["remaining_anchored_pairs"] == 190176
    controls = {r["case"]: r for r in campaign.controls()}
    assert len(controls) == 7 and all(r["status"] == "checked" for r in controls.values())
    assert controls["double_counted_overlap"]["inspection"]["status"] == "invalid_record"
