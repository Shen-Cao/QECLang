from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("benchmark_abelian_binomials")


def test_shadow_and_generator_sizes_do_not_determine_joint_subgroup(campaign):
    measured = campaign.oracle.subgroup((4, 4), (1, 1), (1, 3))
    assert measured["coordinate_projection_sizes"] == measured["cyclic_orders_of_steps"] == [4, 4]
    assert measured["subgroup_size"] == 8
    assert measured["components"] == 2


def test_bounded_physical_search_matches_literal_256_word_oracle(campaign):
    orders = (2, 2)
    a, b = campaign.supports(orders, (1, 0), (0, 1), translated=True)
    checks = campaign.oracle.literal_rows(orders, a, b)
    full = campaign.oracle.physical_reference(orders, a, b, checks)
    partial = campaign.oracle.physical_reference(orders, a, b, checks, max_candidates=1)
    for name, same, opposite in (("x", *checks), ("z", *reversed(checks))):
        span = {0}
        for row in same:
            span |= {v ^ row for v in span}
        d = min(v.bit_count() for v in range(256) if v not in span and all(not (v & r).bit_count() % 2 for r in opposite))
        assert full["sectors"][name]["lower"] == full["sectors"][name]["upper"] == d
        p = partial["sectors"][name]
        assert p["status"] == "candidate_limit" and p["lower"] < p["upper"] and p["lower"] <= d <= p["upper"]
