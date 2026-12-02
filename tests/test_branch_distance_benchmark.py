import importlib.util
from pathlib import Path

import pytest


@pytest.fixture
def campaign():
    path = Path(__file__).parents[1] / "scripts/benchmark_branch_distance.py"
    spec = importlib.util.spec_from_file_location("branch_distance_benchmark", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_native_call_instrumentation_covers_production_and_independent_reading(campaign):
    result = campaign.measured_audit(dict(name="small", case="bb_72", through=5,
                                         translations=True, steps=1_000_000))
    assert result["status"] == "observed"
    assert result["audit"]["assessment"]["pauli"]["status"] == "exact"
    producers = [row for row in result["calls"] if row["role"] == "producer"]
    readers = [row for row in result["calls"] if row["role"] == "reader"]
    assert len(producers) == 2 and len(readers) >= 2
    assert all(row["status"] == "excluded" and row["historical_nodes"] > 0 for row in producers)
    assert all(row["status"] == "checked_exclusion" and row["steps"] > 0 for row in readers)
    assert all("historical_nodes" not in row and "nodes" not in row for row in readers)


def test_forced_refusal_retains_a_bound_without_partial_membership_count(campaign):
    result = campaign.measured_audit(dict(name="zero", case="bb_72", through=5,
                                         translations=True, steps=0))
    assert result["status"] == "observed"
    interval = result["audit"]["assessment"]["pauli"]
    assert (interval["lower_bound"], interval["upper_bound"], interval["status"]) == (1, 6, "bounded")
    assert all(row["role"] == "producer" and row["status"] == "budget_exhausted"
               and row["distinct_stabilizer_words"] is None for row in result["calls"])


def test_timeout_summary_does_not_invent_zero_work(campaign):
    row = {"job": {"name": "timed_out"}, "result": {"status": "timeout", "calls": []}}
    result = campaign.summary([row])
    assert result["unexpected_outcomes"]
    assert result["jobs"]["timed_out"]["producer_steps"] is None
    assert result["jobs"]["timed_out"]["historical_producer_nodes"] is None
    assert result["jobs"]["timed_out"]["reader_steps"] is None
