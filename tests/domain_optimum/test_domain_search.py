"""Bounded index scheduling is separate from a proof of the domain maximum."""
from copy import deepcopy
from dataclasses import replace
from random import Random

import pytest

from qeclang.constructions.cyclic_domain import CyclicDivisorSpec
from qeclang.experiments.domain_optimum import (
    DomainSearchLimits, OptimumReaderLimits, check_domain_search, optimize_cyclic_domain, search,
)


MIXED = CyclicDivisorSpec(6, 3, 2, 4)
DEFAULTS = DomainSearchLimits()


def test_lazy_sampling_matches_dense_partial_fisher_yates_and_scales_to_large_indices():
    for size in range(30):
        dense = list(range(size))
        rng = Random(19)
        for i in range(size):
            j = rng.randrange(i, size)
            dense[i], dense[j] = dense[j], dense[i]
        assert list(search._indices(size, size+1, 19)) == dense
        assert list(search._indices(size, 7, 19)) == dense[:7]
    drawn = list(search._indices(2**160, 50, -1))
    assert len(set(drawn)) == 50 and all(0 <= i < 2**160 for i in drawn)


def test_all_positions_visited_remains_a_member_lower_bound():
    result = optimize_cyclic_domain(MIXED, limits=replace(DEFAULTS, max_trials=100))
    assert result["status"] == "bounded"
    assert result["size"] == 50 == len({trial["index"] for trial in result["trials"]})
    assert result["member_distance"] == result["lower_bound"] == 4
    assert result["upper_bound"] == 6 and result["maximum"] is None
    read = check_domain_search(MIXED, result)
    assert read["status"] == "checked" and read["history_verified"] is False


def test_reader_only_needs_the_retained_mathematical_proof(monkeypatch):
    row = optimize_cyclic_domain(MIXED, limits=replace(DEFAULTS, max_trials=4))

    def forbid(*args, **kwargs):
        pytest.fail("result inspection invoked a producer")

    for name in ("_indices", "build_cyclic_domain", "certify_cyclic_choice", "certify_cyclic_portfolio"):
        monkeypatch.setattr(search, name, forbid)
    assert check_domain_search(MIXED, row)["status"] == "checked"
    policy = OptimumReaderLimits()
    short = replace(policy, domain=replace(policy.domain, max_steps=0))
    check = check_domain_search(MIXED, row, limits=short)
    assert check["status"] == "budget_exhausted" and check["index"] is check["maximum"] is None


@pytest.mark.parametrize("edit", [
    lambda r: r.update(size=2), lambda r: r.update(requested_index=r["index"]),
    lambda r: r.update(member_lower=True), lambda r: r.update(upper_bound=r["member_upper"]),
    lambda r: r.update(production_steps=0), lambda r: r.update(proof=None),
    lambda r: r["count"].update(count_b=17), lambda r: r["bound"].update(upper_bound=17),
    lambda r: r["trials"][0].update(allowance=0),
    lambda r: r["trials"][1].update(index=r["trials"][0]["index"]),
])
def test_false_summary_and_inconsistent_budget_are_rejected(edit):
    forged = deepcopy(optimize_cyclic_domain(MIXED, limits=replace(DEFAULTS, max_trials=3)))
    edit(forged)
    review = check_domain_search(MIXED, forged)
    assert review["status"] == "invalid_record" and review["lower_bound"] is None


def test_stopped_schedule_keeps_last_admitted_member():
    cap = 500
    first = optimize_cyclic_domain(MIXED, limits=replace(DEFAULTS, max_total_steps=cap, max_trials=1))
    partial = optimize_cyclic_domain(MIXED, limits=replace(DEFAULTS, max_total_steps=cap, max_trials=2))
    assert partial["status"] == "bounded" and partial["proof"] == first["proof"]
    assert partial["production_steps"] <= cap
    assert partial["trials"][1]["status"] == "budget_exhausted"
    assert check_domain_search(MIXED, partial)["status"] == "checked"


def test_refusals_do_not_claim_domain_emptiness_or_optimality():
    for opts in (dict(max_trials=0), dict(max_total_steps=0),
                 dict(domain=replace(DEFAULTS.domain, max_chart_steps=0)),
                 dict(bound=replace(DEFAULTS.bound, max_steps=0))):
        row = optimize_cyclic_domain(MIXED, limits=replace(DEFAULTS, **opts))
        assert row["status"] == "budget_exhausted"
        assert check_domain_search(MIXED, row)["status"] == "no_evidence"
    for case, status in ((CyclicDivisorSpec(6, 1, 1, 0), "no_incumbent"),
                         (CyclicDivisorSpec(6, 1, 3, 3), "unavailable"),
                         (CyclicDivisorSpec(6, 3, 3, 3), "empty")):
        row = optimize_cyclic_domain(case)
        assert row["status"] == status and row["maximum"] is None
        inspected = check_domain_search(case, row)
        assert inspected["status"] == ("checked" if status == "empty" else "no_evidence")
    for value in (True, -1, 50):
        with pytest.raises(ValueError):
            optimize_cyclic_domain(MIXED, index=value)
