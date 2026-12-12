"""Maximum over overlapping domains, exact-k restrictions, and verification quotas."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from qeclang.constructions.cyclic_domain import CyclicDivisorSpec, build_cyclic_domain
from qeclang.constructions.cyclic_rate import CyclicRateSpec
from qeclang.constructions.records import load
from qeclang.experiments.cyclic_portfolio import certify_cyclic_portfolio, check_cyclic_portfolio
from qeclang.experiments.domain_coverage import CoverageLimits, evaluate_domain_coverage
from qeclang.experiments.rate_optimum import RateOptimumLimits, certify_rate_optimum, check_rate_optimum
from qeclang.experiments.rate_screen import screen_cyclic_rate


SPEC = CyclicRateSpec(6, 2, 4, 2)
POLICY = RateOptimumLimits()


def _proof(spec, target):
    screen = screen_cyclic_rate(spec, target=target)
    evidence = [evaluate_domain_coverage(CyclicDivisorSpec.from_dict(g["representative"]))
                for g in screen["groups"]]
    return certify_rate_optimum(spec, screen, evidence)


@pytest.fixture(scope="module")
def asymmetric():
    return _proof(SPEC, 4)


def test_unequal_weights_and_per_dimension_maxima(asymmetric):
    row = check_rate_optimum(SPEC, asymmetric, target=4)
    assert row["status"] == "checked" and row["maximum"] == 4
    assert row["attaining_anchored_pairs"] == 8
    assert row["attaining_pairs"] == 8 * 6**2 // (2*4) == 36
    assert sum(x["anchored"] for x in row["dimension_bounds"]) == row["positive_anchored_pairs"]
    assert sum(x["total"] for x in row["dimension_bounds"]) == row["positive_pairs"]
    assert max(x["maximum"] or 0 for x in row["dimension_bounds"]) == 4
    assert check_rate_optimum(SPEC, asymmetric, target=5)["status"] == "invalid_record"


def test_positive_dimension_only_and_no_claim_without_adequate_coverage():
    spec = CyclicRateSpec(6, 3, 3, 0)
    complete = _proof(spec, 3)
    review = check_rate_optimum(spec, complete)
    assert review["maximum"] == 2 and review["positive_anchored_pairs"] == 16
    assert review["attaining_anchored_pairs"] == 16 and review["attaining_pairs"] == 64
    assert all(row["k"] > 0 for row in review["dimension_bounds"])
    screen = complete["screen"]
    prefix = evaluate_domain_coverage(CyclicDivisorSpec.from_dict(screen["groups"][0]["representative"]),
                                      limits=CoverageLimits(max_evaluations=1))
    incomplete = certify_rate_optimum(spec, screen, [prefix])
    assert incomplete["status"] == "bounded" and incomplete["maximum"] is None
    assert incomplete["attaining_pairs"] is None
    assert check_rate_optimum(spec, incomplete)["status"] == "checked"


def test_overlap_prevents_naive_summation():
    # The two minimal divisors 1+x^2 and 1+x^3 share an eligible exact gcd class.
    spec = CyclicRateSpec(12, 2, 10, 4)
    row = _proof(spec, 4)
    assert row["status"] == "optimal" and row["maximum"] == 4
    totals = [entry["size"] for entry in row["evidence"]]
    assert sum(totals) > row["positive_anchored_pairs"]
    assert row["attaining_anchored_pairs"] is None and row["attaining_pairs"] is None


def test_aggregate_allowances_and_failure_atomicity():
    spec = CyclicRateSpec(6, 2, 2, 4)
    row = _proof(spec, 3)
    cost = row["reader_usage"]
    assert len(row["evidence"]) == 2
    for field in ("members", "groups", "rank_steps", "affine_steps", "evaluations"):
        short = cost[field] - 1
        cover = POLICY.coverage.cover
        if field == "evaluations":
            cap = replace(POLICY.coverage, max_evaluations=short)
        elif field == "affine_steps":
            cap = replace(POLICY.coverage, cover=replace(cover, affine=replace(cover.affine, max_steps=short)))
        else:
            cap = replace(POLICY.coverage, cover=replace(cover, **{"max_"+field: short}))
        limited = check_rate_optimum(spec, row, limits=replace(POLICY, coverage=cap))
        assert limited["status"] == "budget_exhausted" and limited["maximum"] is None
        assert limited["reader_usage"][field] <= short
    failure = certify_rate_optimum(spec, row["screen"], row["evidence"], limits=replace(POLICY, max_evidence=1))
    assert failure["status"] == "budget_exhausted" and failure["evidence"] is None
    assert check_rate_optimum(spec, failure)["status"] == "no_evidence"


@pytest.mark.parametrize("edit", [
    lambda r: r.update(maximum=True), lambda r: r.update(best_index=999),
    lambda r: r.update(attaining_pairs=37), lambda r: r.update(lower_bound=5),
    lambda r: r["groups"][0].update(upper_bound=3), lambda r: r["reader_usage"].update(members=False),
    lambda r: r["screen"].update(positive_pairs=0), lambda r: r["evidence"][0].update(maximum=3),
    lambda r: r["evidence"].append(r["evidence"][0]), lambda r: r["evidence"][0]["spec"].update(anchored=False),
    lambda r: r["dimension_bounds"][-1].update(k=0),
])
def test_forged_joint_claim_withholds_all_facts(asymmetric, edit):
    forged = deepcopy(asymmetric)
    edit(forged)
    check = check_rate_optimum(SPEC, forged)
    assert check["status"] == "invalid_record"
    assert check["maximum"] is check["attaining_pairs"] is check["best_source"] is None


def test_126_qubit_fixture_matches_domain_index_and_physical_checks():
    lift = load(Path(__file__).parents[2] / "examples" / "constructions" / "cyclic_126_30_10.json")
    assert build_cyclic_domain(CyclicDivisorSpec(63, 0x9adf, 5, 5)).rank(lift) == 6
    code = lift.lower()
    assert (code.n, code.k) == (126, 30)
    assert all(m.rank() == 48 and all(r.bit_count() == 10 for r in m.rows) for m in (code.hx, code.hz))
    row = check_cyclic_portfolio(lift, certify_cyclic_portfolio(lift))
    assert row["status"] == "checked" and row["distance"] == 10
