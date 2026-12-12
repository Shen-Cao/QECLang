from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("benchmark_domain_optimum")


def test_small_domain_populations_and_finite_maxima(campaign):
    samples = {inputs[0]: inputs for inputs in campaign.small_specs(3)}
    for key, population, status in (
        ((3, 3, 1, 2, True), "empty", "empty"),
        ((3, 1, 0, 1, True), "no_logicals", "no_incumbent"),
        ((3, 1, 3, 3, True), "finite", "unavailable"),
        ((3, 3, 0, 2, True), "finite", "optimal"),
    ):
        row = campaign.small("census", samples[key])
        assert row["status"] == "checked", row.get("reason")
        assert row["oracle"]["population"] == population and row["result"]["status"] == status


def test_members_of_the_same_domain_can_have_different_distances(campaign):
    mixed, varying = (campaign.small("order_six", case) for case in campaign.contrasting_cases())
    assert mixed["status"] == varying["status"] == "checked"
    assert mixed["oracle"]["distances"] == {"no_logicals": 84, "2": 16}
    assert varying["oracle"]["distances"] == {"2": 14, "3": 28, "4": 8}
    assert varying["result"]["upper_bound"] >= varying["oracle"]["maximum"] == 4


def test_known_a2_index_preserves_member_and_domain_distinction(campaign):
    spec, ref = campaign.published("A2")
    row = campaign.observe("a2_one_region", spec, index=ref["index"], reference=ref, limits=campaign.ONE_REGION)
    assert row["status"] == "checked", row.get("reason")
    proof = row["proof_inspection"]
    assert proof["index"] == 34 and proof["member_distance"] == 8
    assert (proof["lower_bound"], proof["upper_bound"], proof["maximum"]) == (8, 22, None)
