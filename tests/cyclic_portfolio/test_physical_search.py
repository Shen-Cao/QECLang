import json

import pytest

from qeclang.analysis.certificate_io import verify_certificate_record
from qeclang.analysis.syndrome_branch_check import check_syndrome_branch
from qeclang.constructions import LiftedProduct
from qeclang.experiments.cyclic_portfolio.physical import PhysicalLimits, physical_search
from qeclang.experiments.study import _candidate
from qeclang.workflow.lift_relations import comparison_units


def search(lift, rank, lower, upper, steps=200_000, **options):
    result = physical_search(lift, rank, lower, upper, limits=PhysicalLimits(**options), max_steps=steps)
    attempts = result["attempts"]
    assert sum(row["steps"] for row in attempts) == result["steps"] <= steps
    assert sum(row.get("candidates", 0) for row in attempts) == result["candidates"]
    assert json.loads(json.dumps(result)) == result
    return result


def test_a2_region_and_branch_share_an_allowance_and_retain_a_prefix():
    lift = _candidate((0, 41, 47, 49, 62), (0, 3, 13, 20, 42), 63)
    full = search(lift, 49, 4, 20, regions=1)
    code = lift.lower()
    assert full["expanded"] and full["candidates"] == 511
    assert full["attempts"][1]["region_size"] == 58
    assert full["attempts"][1]["upper_bound"] == 8
    assert verify_certificate_record(code, full["witness"])
    assert full["witness"]["claim"] == {"sector": "z", "distance_upper_bound": 8}
    assert check_syndrome_branch(code, full["exclusion"]).excluded_through == 7
    assert full == search(lift, 49, 4, 20, regions=1, steps=full["steps"])

    partial = search(lift, 49, 4, 20, regions=1, steps=full["steps"]-1)
    assert partial["attempts"][-1]["status"] == "budget_exhausted"
    assert partial["witness"] == full["witness"]
    assert check_syndrome_branch(code, partial["exclusion"]).excluded_through == 5
    assert partial["exclusion"]["permutations"] == [list(range(1, 63)) + [0] + list(range(64, 126)) + [63]]


def test_branch_only_retries_below_a_counterexample():
    lift = _candidate((0, 1), (0, 3), 5)
    result = search(lift, 4, 1, 7, regions=0)
    assert result["candidates"] == 0
    assert [(r["through"], r["upper_bound"]) for r in result["attempts"][1:]] == [(2, None), (4, 4), (3, 3)]
    assert verify_certificate_record(lift.lower(), result["witness"])
    assert check_syndrome_branch(lift.lower(), result["exclusion"]).excluded_through == 2


def test_expensive_depths_advance_one_layer_at_a_time():
    lift = _candidate((0, 1), (0, 11), 121)
    setup = comparison_units(lift) + 121**2 + lift.n
    result = search(lift, 120, 10, 12, regions=0, steps=setup+1)
    assert result["attempts"][-1]["through"] == 10
    assert result["attempts"][-1]["status"] == "budget_exhausted"
    assert result["exclusion"] is None and result["witness"] is None


def test_region_cap_returns_remaining_work_to_branch():
    lift = _candidate((0, 2, 3, 5), (0, 1), 6)
    row = search(lift, 5, 1, 3, max_region_steps=40)
    assert row["attempts"][1]["status"] == "budget_exhausted"
    assert row["attempts"][1]["steps"] <= 40 and row["witness"] is None
    assert check_syndrome_branch(lift.lower(), row["exclusion"]).excluded_through == 2
    free = _candidate((), (), 1)
    row = search(free, 0, 1, 2, max_through=0, max_region_candidates=1)
    assert row["attempts"][-1]["status"] == "budget_exhausted"
    assert row["candidates"] == 1 and row["witness"]["claim"]["distance_upper_bound"] == 1


def test_disabled_or_refused_stages_never_expand(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected packed lowering")

    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    lift = _candidate((0, 1), (0, 3), 5)
    for limits in ({"steps": 0}, {"max_axis": 9}, {"max_matrix_bits": 124}, {"max_indices": 9},
                   {"regions": 0, "max_through": 0}, {"max_region_candidates": 0, "max_through": 0},
                   {"max_region_steps": 0, "max_through": 0}):
        result = search(lift, 4, 1, 7, **limits)
        assert not result["expanded"] and not result["steps"]
    assert not search(lift, 4, 3, 3)["expanded"]
    assert not search(_candidate((0,), (), 5), 5, None, None)["expanded"]
    huge = _candidate((0, 1), (0, 2), 2**1024)
    assert not search(huge, 2**1024-1, 1, 5)["expanded"]


@pytest.mark.parametrize("options", [{"max_through": True}, {"regions": -1}, {"max_indices": 2**63},
                                     {"seed": False}, {"seed": 2**4096}])
def test_limits_reject_nonportable_values(options):
    with pytest.raises(ValueError):
        PhysicalLimits(**options)
