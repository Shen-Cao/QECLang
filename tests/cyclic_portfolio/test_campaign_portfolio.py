from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("benchmark_cyclic_portfolio")


def test_three_arm_caps_and_a2_comparison(campaign):
    assert {p.max_steps for p in campaign.ARMS.values()} == {15_000_000}
    paper = next(p for p in campaign.PUBLISHED if p[0] == "A2")
    symbolic, physical, automated, comparison = campaign.published(paper)
    assert comparison["status"] == "checked", comparison
    assert comparison["intervals"] == {"symbolic": [4, 20], "physical": [8, 8], "automated": [8, 8]}
    assert all(n["op"] != "lift.css" for n in symbolic["result"]["program"]["nodes"])
    for row in (physical, automated):
        assert row["receipt_bytes"] > row["inspection_bytes"]
        assert row["inspection"]["reader_usage"]["exclusion_verify_steps"] > 0
        actions = {a["method"] for a in row["result"]["attempts"]}
        assert {"chart", "region", "syndrome_branch"} <= actions
        assert ("low_weight" in actions) == (row is automated)


def test_completed_prefix_and_zero_work_have_distinct_verdicts(campaign):
    rows = {r["case"]: r for r in campaign.controls()}
    assert len(rows) == 5 and all(r["status"] == "checked" for r in rows.values())
    assert rows["shifted_orbits"]["inspection"]["distance"] == 3
    assert rows["shifted_binomial"]["inspection"]["distance"] == 5
    assert rows["no_logicals"]["inspection"]["k"] == 0
    assert rows["orbit_refusal"]["inspection"]["inspection_status"] == "checked_prefix"
    assert rows["zero_work"]["inspection"]["status"] == "no_evidence"
