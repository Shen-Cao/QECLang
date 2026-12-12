from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("benchmark_cyclic_workflow")


@pytest.mark.parametrize("name,k,lo,hi,restriction", [
    ("A3", 6, 4, 8, "max_exclusion_verify_steps"),
    ("orbit15", 4, 3, 3, "max_cyclic_transitions"),
    ("no_logicals", 0, None, None, "max_cyclic_algebra_steps"),
])
def test_sibling_programs_archive_under_independent_limits(campaign, name, k, lo, hi, restriction):
    case = next(item for item in campaign.bases() if item[0] == name)
    preparation, direct, shifted = campaign.trials(*case)
    for copies, row, limit in ((1, direct, restriction), (4, shifted, "max_lift_comparison_units")):
        assert row["status"] == "checked", row.get("reason")
        assert row["replayed"] and row["evidence_sha256"] == preparation["evidence_sha256"]
        assert row["result"]["k"] == copies*k
        assert (row["result"]["lower_bound"], row["result"]["upper_bound"]) == (lo, hi)
        assert row["archive"]["retrieve_usage"] == row["inspection"]["reader_usage"]
        assert row["refusal"]["zero_limit"] == limit
        assert not row["refusal"]["inspection"]["claims"]
    assert direct["archive"]["bundle_id"] != shifted["archive"]["bundle_id"]
    assert shifted["result"]["n"] == 4*direct["result"]["n"]
    if name == "A3":
        assert len(preparation["probes"]) == 8
        assert preparation["low_weight"]["upper_bound"] == 16
        joins = [(c["lower_bound"], c["upper_bound"]) for c in direct["inspection"]["claims"]
                 if c["method"] == "lift.cyclic_intersection"]
        assert joins == [(4, 16), (4, 8)]
