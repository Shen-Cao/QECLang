from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("benchmark_cyclic_rate")


def test_asymmetric_weights_and_repeated_factors(campaign):
    row = campaign.observe(campaign.CyclicRateSpec(6, 2, 4, min_k=4))
    assert row["status"] == "checked", row.get("reason")
    profiles = row["inspection"]["classes"]
    assert {entry["gcd"]: entry["total"] for entry in profiles} == {"0x3": 162, "0x5": 54, "0x9": 9}
    assert row["inspection"]["eligible_anchored_pairs"] == 14


def test_empty_words_and_permissive_threshold(campaign):
    for a, b, floor, n in ((0, 6, 12, 0), (0, 0, 12, 1), (1, 3, 0, 120)):
        row = campaign.observe(campaign.CyclicRateSpec(6, a, b, floor))
        assert row["status"] == "checked", row.get("reason")
        assert row["inspection"]["eligible_pairs"] == n


def test_order_24_domains_overlap_and_include_proper_multiples(campaign):
    row = campaign.observe(campaign.FOCAL[0], large=True)
    assert row["status"] == "checked", row.get("reason")
    assert row["anchored_coverage"] == {"union": 372505, "domain_sum": 385730,
                                        "overlap": 13225, "proper_multiples": 99705}
    assert len(row["domain_checks"]) == 4
    controls = {c["case"]: c for c in campaign.controls()}
    assert len(controls) == 10 and all(row["status"] == "checked" for row in controls.values())
    assert controls["added_overlaps"]["inspection"]["status"] == "invalid_record"
