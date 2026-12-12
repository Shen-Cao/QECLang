"""Prefix, rank and residue checks independent of affine orbit discovery."""
from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.constructions import cyclic_affine, records
from qeclang.constructions.cyclic_cover import check, producer
from qeclang.constructions.cyclic_cover.model import CoverLimits
from qeclang.constructions.cyclic_domain import CyclicDivisorDomain, CyclicDivisorSpec
from qeclang.experiments.study import _candidate


LIMITS = CoverLimits()
SMALL = CyclicDivisorSpec(5, 3, 2, 2)


def _reject(row, status="invalid_record"):
    assert row["status"] == status and row["reason"]
    assert row["size"] is row["group_count"] is row["result_status"] is None
    assert row["covered"] == 0 and row["complete"] is False


def test_independent_actions_and_split_groups_need_no_index_or_canonicalizer(monkeypatch):
    receipt = producer.cover_cyclic_domain(SMALL)
    groups = receipt["groups"]
    # Starting from native A={0,4}, B={0,1}, u=2 gives A*={0,2}, B={0,2}.
    # Keep the last equivalent member as its own representative.
    groups[0]["maps"] = [[0, 1, 0, 0], [3, 1, 0, 4], [5, 2, 0, 0], [6, 2, 0, 3],
                         [9, 2, 2, 0], [10, 2, 2, 3], [12, 1, 1, 0]]
    groups.append(dict(construction=records.to_dict(_candidate([0, 1], [0, 4], 5)),
                       maps=[[15, 1, 0, 0]]))

    def forbidden(*args, **kwargs):
        pytest.fail("cover inspection used an index or searched for a normal form")

    seen = set()
    kernel = check.count_and_rank

    def once(order, divisor, weight, anchored, support, budget, policy):
        assert support not in seen
        seen.add(support)
        return kernel(order, divisor, weight, anchored, support, budget, policy)

    monkeypatch.setattr(check, "count_and_rank", once)
    monkeypatch.setattr(producer, "build_cyclic_domain", forbidden)
    monkeypatch.setattr(producer, "canonical_cyclic", forbidden)
    monkeypatch.setattr(cyclic_affine, "canonical_cyclic", forbidden)
    monkeypatch.setattr(CyclicDivisorDomain, "rank", forbidden)
    monkeypatch.setattr(CyclicDivisorDomain, "select", forbidden)
    reviewed = check.check_cyclic_cover(SMALL, receipt)
    assert reviewed["status"] == "checked" and reviewed["result_status"] == "complete"
    assert reviewed["covered"] == reviewed["size"] == 16 and reviewed["group_count"] == 3
    assert seen == {(0, i) for i in range(1, 5)}
    assert reviewed["usage"]["distinct_supports"] == 4


def test_residue_zero_is_the_unit_only_at_order_one():
    spec = CyclicDivisorSpec(1, 1, 0, 1)
    receipt = producer.cover_cyclic_domain(spec)
    assert receipt["groups"][0]["maps"] == [[0, 0, 0, 0]]
    assert check.check_cyclic_cover(spec, receipt)["status"] == "checked"
    receipt["groups"][0]["maps"][0][1] = 1
    _reject(check.check_cyclic_cover(spec, receipt))

    spec = CyclicDivisorSpec(6, 5, 2, 2)
    receipt = producer.cover_cyclic_domain(spec)
    # Multiplication by two reproduces the requested supports on the even
    # sites but would collapse pairs of distinct physical site labels.
    receipt["groups"][0]["maps"][1] = [1, 2, 4, 0]
    bad = check.check_cyclic_cover(spec, receipt)
    _reject(bad)
    assert "multiplier" in bad["reason"]


def test_unit_image_can_leave_the_prescribed_divisor_domain():
    spec = CyclicDivisorSpec(7, 0xb, 3, 3)
    receipt = producer.cover_cyclic_domain(spec)
    assert check.check_cyclic_cover(spec, receipt)["covered"] == 9
    receipt["groups"][0]["maps"][1] = [1, 3, 0, 0]
    bad = check.check_cyclic_cover(spec, receipt)
    _reject(bad)
    assert "divisible" in bad["reason"]


@pytest.mark.parametrize("change", [
    lambda g: g.reverse(),
    lambda g: g[0]["maps"].pop(),
    lambda g: g[0]["maps"].reverse(),
    lambda g: g[0]["maps"][0].__setitem__(slice(None), [0, 4, 4, 1]),
    lambda g: g[0]["maps"][1].__setitem__(0, 1),
    lambda g: g[0]["maps"][1].__setitem__(1, True),
    lambda g: g[0]["maps"][1].__setitem__(2, -1),
    lambda g: g[0]["maps"][1].__setitem__(3, 5),
    lambda g: g[0]["maps"][1].__setitem__(3, 0),
    lambda g: g[0]["maps"][1].__setitem__(3, 3),
    lambda g: g[1].update(construction=g[0]["construction"]),
    lambda g: g[0]["construction"]["a"]["entries"][0][0].reverse(),
    lambda g: g[0]["construction"]["b"]["entries"][0][0][0].__setitem__(0, False),
    lambda g: g[0]["construction"]["b"]["entries"][0][0].pop(),
    lambda g: g[0].update(extra=True),
])
def test_reject_malformed_or_incomplete_partitions(change):
    receipt = producer.cover_cyclic_domain(SMALL)
    change(receipt["groups"])
    _reject(check.check_cyclic_cover(SMALL, receipt))


def test_a_partial_partition_must_cover_the_actual_initial_segment():
    receipt = producer.cover_cyclic_domain(SMALL, limits=replace(LIMITS, max_members=4))
    review = check.check_cyclic_cover(SMALL, receipt)
    assert review["status"] == "checked" and review["result_status"] == "partial"
    assert review["covered"] == 4 and review["size"] == 16 and not review["complete"]
    receipt["groups"][0]["maps"][1] = [5, 2, 0, 0]
    _reject(check.check_cyclic_cover(SMALL, receipt))


def test_empty_domain_zero_retained_prefix_and_preparation_refusal_are_distinct():
    blocked = replace(LIMITS, max_members=0, max_groups=0, max_rank_steps=0,
                      affine=replace(LIMITS.affine, max_steps=0))
    for spec, status in ((CyclicDivisorSpec(1, 3, 1, 0), "complete"), (SMALL, "partial")):
        receipt = producer.cover_cyclic_domain(spec, limits=blocked)
        reviewed = check.check_cyclic_cover(spec, receipt, limits=blocked)
        assert reviewed["status"] == "checked" and reviewed["result_status"] == status
        assert reviewed["covered"] == reviewed["group_count"] == reviewed["usage"]["rank_steps"] == 0
    no_index = replace(LIMITS, domain=replace(LIMITS.domain, max_steps=0))
    receipt = producer.cover_cyclic_domain(SMALL, limits=no_index)
    _reject(check.check_cyclic_cover(SMALL, receipt), "no_evidence")
    _reject(check.check_cyclic_cover(SMALL, dict(receipt, covered=1)))


def test_exact_independent_ceilings_and_rank_cache_reuse():
    receipt = producer.cover_cyclic_domain(SMALL)
    usage = check.check_cyclic_cover(SMALL, receipt)["usage"]
    policy = replace(LIMITS, max_members=16, max_groups=2, max_rank_steps=usage["rank_steps"],
                     domain=replace(LIMITS.domain, max_steps=usage["index_steps"]),
                     affine=replace(LIMITS.affine, max_steps=usage["affine_steps"],
                                    max_order=5, max_terms=4, max_bits=192))
    assert check.check_cyclic_cover(SMALL, receipt, limits=policy)["status"] == "checked"
    for caps in (dict(max_members=15), dict(max_groups=1), dict(max_rank_steps=usage["rank_steps"] - 1),
                 dict(domain=replace(policy.domain, max_steps=usage["index_steps"] - 1)),
                 dict(affine=replace(policy.affine, max_steps=usage["affine_steps"] - 1)),
                 dict(affine=replace(policy.affine, max_order=4)),
                 dict(affine=replace(policy.affine, max_terms=3)),
                 dict(affine=replace(policy.affine, max_bits=191))):
        _reject(check.check_cyclic_cover(SMALL, receipt, limits=replace(policy, **caps)), "budget_exhausted")


def test_count_and_history_do_not_authorize_extra_coverage():
    receipt = producer.cover_cyclic_domain(SMALL)
    _reject(check.check_cyclic_cover(replace(SMALL, anchored=False), receipt))
    for path, key, value in (("count", "count_b", 5), ("count", "steps", 0),
                             ("usage", "distinct_supports", True), ("limits", "max_members", 0)):
        forged = deepcopy(receipt)
        forged[path][key] = value
        _reject(check.check_cyclic_cover(SMALL, forged))
    for change in (dict(size=True), dict(complete=1), dict(covered=False),
                   dict(status="partial", reason="incomplete")):
        _reject(check.check_cyclic_cover(SMALL, dict(receipt, **change)))
