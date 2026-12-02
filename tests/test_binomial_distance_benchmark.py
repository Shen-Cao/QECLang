from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("benchmark_binomial_distance")


def test_literal_census_keeps_all_translations_and_both_sector_witnesses(campaign):
    small = [(order, a, b) for group, order, a, b, _ in campaign.specimens() if group == "physical_census"]
    assert len(small) == len(set(small)) == 1596
    data = campaign.binomial_distance_oracle.literal_binary_css(12, (1, 5), (3, 9))
    assert data["k"] == 4 and data["sectors"]["x"]["rank"] == data["sectors"]["z"]["rank"] == 10
    assert data["sectors"]["x"]["upper"] == data["sectors"]["z"]["upper"] == 2
    assert data["sectors"]["x"]["witness"] != data["sectors"]["z"]["witness"]


def test_raw_wire_and_reference_retained_if_native_reader_disagrees(campaign, monkeypatch):
    inspect = campaign.check_binomial_distance

    def false_rank(*args, **kwargs):
        return {**inspect(*args, **kwargs), "rank_z": 0}

    monkeypatch.setattr(campaign, "check_binomial_distance", false_rank)
    row = campaign.observation("physical_census", 2, (0, 1), (0, 1), None)
    assert row["status"] == "error" and row["reader"]["rank_z"] == 0
    assert row["producer"]["certificate"] and row["reference"]["sectors"]["z"]["rank"] == 1
