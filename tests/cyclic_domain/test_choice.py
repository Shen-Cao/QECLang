from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.analysis.cyclic_quotient import chart
from qeclang.constructions import LiftedProduct
from qeclang.constructions.cyclic_domain import (
    CyclicDivisorSpec, DivisorLimits, build_cyclic_domain, certify_cyclic_choice,
    check_cyclic_choice, check_cyclic_count, index,
)


SPEC = CyclicDivisorSpec(63, 0x7c39, 5, 5)
LIMITS = DivisorLimits()


def test_ranked_choice_rechecks_by_an_independent_sweep(monkeypatch):
    def forbid(*args, **kwargs):
        pytest.fail("reader invoked a producer or binary lowering")

    monkeypatch.setattr(LiftedProduct, "lower", forbid)
    domain = build_cyclic_domain(SPEC)
    row = certify_cyclic_choice(domain, 34)
    assert row["status"] == "certified" and row["n"] == 126 and row["k"] == 28
    for obj, key in ((index, "_table"), (index, "_powers"), (chart, "_produce_sector")):
        monkeypatch.setattr(obj, key, forbid)
    checked = check_cyclic_choice(SPEC, row)
    assert checked["status"] == "checked" and checked["index"] == 34 and checked["size"] == 900
    assert checked["dimension_floor"] == checked["k"] == 28
    for key in ("steps", "chart_steps"):
        exact = replace(LIMITS, **{"max_"+key: checked[key]})
        assert check_cyclic_choice(SPEC, row, limits=exact)["status"] == "checked"
        short = replace(LIMITS, **{"max_"+key: checked[key]-1})
        refused = check_cyclic_choice(SPEC, row, limits=short)
        assert refused["status"] == "budget_exhausted" and refused["k"] is None


def test_count_handles_empty_domains_and_distinct_weights_without_chart():
    for spec in (SPEC, CyclicDivisorSpec(8, 3, 2, 3), CyclicDivisorSpec(8, 3, 2, 4, False)):
        record = build_cyclic_domain(spec).summary()
        checked = check_cyclic_count(spec, record, limits=replace(LIMITS, max_chart_steps=0))
        assert checked["status"] == "checked" and checked["size"] == record["size"]
        for key in ("size", "count_a", "count_b", "dimension_floor"):
            false = {**record, key: not record[key]}
            assert check_cyclic_count(spec, false)["status"] == "invalid_record"
        false = {**record, "count_b": record["count_b"]+1, "size": record["size"]+record["count_a"]}
        assert check_cyclic_count(spec, false)["status"] == "invalid_record"


def test_above_floor_and_zero_logicals_are_valid_choices():
    spec = CyclicDivisorSpec(8, 5, 2, 2)
    domain = build_cyclic_domain(spec)
    # Two opposite pairs have the extra factor (1+x)^2 in their common gcd.
    row = certify_cyclic_choice(domain, 4)
    assert row["dimension_floor"] == 4 and row["k"] == 8
    assert check_cyclic_choice(spec, row)["status"] == "checked"
    unit = CyclicDivisorSpec(3, 1, 1, 0)
    row = certify_cyclic_choice(build_cyclic_domain(unit), 0)
    assert check_cyclic_choice(unit, row)["k"] == 0


@pytest.mark.parametrize("edit", [
    lambda row: row.update(index=True), lambda row: row.update(index=35),
    lambda row: row.update(count_b=29, size=870), lambda row: row.update(source="0"*64),
    lambda row: row.update(steps=0), lambda row: row.update(chart_steps=True),
    lambda row: row.update(dimension_floor=26), lambda row: row.update(k=26, rank_x=50, rank_z=50),
    lambda row: row["limits"].update(max_half_tuples=1),
    lambda row: row["construction"]["a"]["entries"][0][0].reverse(),
    lambda row: row["spec"].update(anchored=False),
    lambda row: row["chart_certificate"]["sectors"]["z"].update(g="0x1"),
])
def test_modified_choice_is_rejected_without_publishing_a_rank(edit):
    row = deepcopy(certify_cyclic_choice(build_cyclic_domain(SPEC), 34))
    edit(row)
    checked = check_cyclic_choice(SPEC, row)
    assert checked["status"] == "invalid_record" and checked["index"] is None and checked["size"] is None
