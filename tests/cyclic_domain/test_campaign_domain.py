from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("benchmark_cyclic_domain")


def test_literal_domains_distinguish_empty_support_and_empty_population(campaign):
    cases = {spec: (left, right) for spec, left, right in campaign.small_specs(4)}
    assert cases[4, 5, 0, 1, True] == ([()], [])
    assert cases[4, 5, 2, 2, False] == ([(0, 2), (1, 3)], [(0, 2), (1, 3)])
    spec = (4, 3, 2, 2, True)
    row = campaign.observe("census", spec, *cases[spec])
    assert row["status"] == "checked", row
    assert row["native_dimensions"] == {"2": 8, "4": 1}
    assert [item["inspection"]["index"] for item in row["choices"]] == [0, 8]


def test_published_index_uses_positive_first_columns(campaign):
    a2 = next(p for p in campaign.PUBLISHED if p[0] == "A2")
    row = campaign.observe("published", a2)
    assert row["status"] == "checked", row
    assert row["support_census"]["single_supports_visited"] == 557845
    assert row["size"] == 900 and row["unconstrained_pairs"] == 557845**2
    item, = row["choices"]
    assert item["inspection"]["index"] == 34 and item["inspection"]["k"] == 28
    assert item["receipt"]["construction"]["a"]["entries"][0][0] == [[0], [41], [47], [49], [62]]


def test_campaign_separates_invalid_and_unissued_choices(campaign):
    controls = {row["case"]: row for row in campaign.controls()}
    assert len(controls) == 8 and all(row["status"] == "checked" for row in controls.values())
    assert controls["wrong_index"]["inspection"]["status"] == "invalid_record"
    assert controls["max_half_tuples"]["inspection"]["status"] == "budget_exhausted"
    assert controls["unissued_chart"]["inspection"]["status"] == "no_evidence"
