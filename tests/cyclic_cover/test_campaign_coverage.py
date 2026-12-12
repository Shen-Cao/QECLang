from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("benchmark_domain_coverage")


def test_trivial_population_and_all_zero_dimension_have_different_histories(campaign):
    inputs = {case[0]: case for case in campaign.small_specs(3)}
    empty = campaign.observe("census", inputs[3, 3, 1, 2, True])
    zero = campaign.observe("census", inputs[3, 1, 1, 1, False])
    assert empty["status"] == zero["status"] == "checked"
    assert empty["inspection"]["result_status"] == "empty"
    assert zero["inspection"]["result_status"] == "no_logicals"
    assert empty["result"]["group_count"] == 0 and zero["result"]["zero_members"] == 9


def test_weighted_coverage_counts_only_positive_dimensional_members(campaign):
    mixed, varying = (campaign.observe("order_six", case) for case in campaign.contrasting_cases())
    assert mixed["status"] == varying["status"] == "checked"
    assert mixed["inspection"]["zero_members"] == 84 and mixed["inspection"]["histogram"] == {"2": 16}
    assert varying["inspection"]["histogram"] == {"2": 14, "3": 28, "4": 8}
    assert varying["result"]["maximum"] == 4 and varying["result"]["evaluated_groups"] == 9


def test_unassessed_and_unmapped_are_separate(campaign):
    rows = {r["case"]: r for r in campaign.controls()}
    assert all(row["status"] == "checked" for row in rows.values())
    empty_prefix = rows["partial_zero"]["inspection"]
    assert empty_prefix["result_status"] == "incomplete" and empty_prefix["zero_members"] == 1
    assert not empty_prefix["complete"] and empty_prefix["unassessed_members"] == 8
    known = rows["no_assessments"]["inspection"]
    assert known["complete"] and known["unassessed_members"] == 50
    assert rows["broken_map"]["inspection"]["status"] == "invalid_record"
