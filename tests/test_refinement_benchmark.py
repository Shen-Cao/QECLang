from importlib import import_module
from pathlib import Path

import pytest


@pytest.fixture
def campaign(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return import_module("benchmark_refinement")


def test_fresh_control_retains_historical_bounds_and_reuses_supplied_uppers(campaign, tmp_path):
    path = tmp_path / "study.sqlite"
    config = campaign.cohort.policy(13, "mutate", "description")
    campaign.run_checked_study(path, config, target_trials=3)
    result = campaign.fresh_assessment(path, 0)
    assert result["producer_steps"] == 0
    assert result["decision"] == result["fresh_only_decision"] == "unresolved"
    for role, joint in (("incumbent", [4, 4]), ("challenger", [4, 5])):
        arm = result["arms"][role]
        assert arm["fresh"][0] == 1 and arm["historical"] == arm["joint"] == joint
        assert arm["work"]["initial_witnesses_verified"] == 2 and arm["work"]["basis_proxy_bits"] == 0


def test_comparative_oracle_requires_strictly_separated_intervals(campaign):
    assert campaign.decision({"incumbent": [4, 5], "challenger": [5, 6]}) == "unresolved"
    assert campaign.decision({"incumbent": [4, 4], "challenger": [5, 6]}) == "challenger_better"
    assert campaign.decision({"incumbent": [4, 4], "challenger": [4, 4]}) == "equal"
