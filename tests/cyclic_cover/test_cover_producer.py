from dataclasses import replace
from math import gcd

import pytest

from qeclang.constructions.cyclic_affine import canonical_cyclic
from qeclang.constructions.cyclic_cover import producer
from qeclang.constructions.cyclic_cover.model import CoverLimits
from qeclang.constructions.cyclic_domain import CyclicDivisorSpec, build_cyclic_domain
from qeclang.constructions.records import from_dict
from qeclang.experiments.study import _candidate


def supports(lift):
    return tuple(tuple(sorted(i for i, in matrix.rows[0][0].terms)) for matrix in (lift.a, lift.b))


def validate_prefix(spec, result):
    domain = build_cyclic_domain(spec)
    assert result["size"] == domain.size and result["count"] == domain.summary()
    assert result["complete"] == (result["covered"] == domain.size)
    assert result["status"] == ("complete" if result["complete"] else "partial")
    L = spec.order
    indices, anchors = [], []
    for group in result["groups"]:
        rep = from_dict(group["construction"])
        anchor = domain.rank(rep)
        anchors.append(anchor)
        assert group["maps"][0] == [anchor, 1 % L, 0, 0]
        assert group["maps"] == sorted(group["maps"])
        for index, unit, a, b in group["maps"]:
            indices.append(index)
            assert gcd(unit, L) == 1 and all(0 <= i < L for i in (unit, a, b))
            transformed = tuple(tuple(sorted((unit*j + shift) % L for j in terms))
                                for terms, shift in zip(supports(rep), (a, b), strict=True))
            assert transformed == supports(domain.select(index))
    assert anchors == sorted(anchors)
    assert sorted(indices) == list(range(result["covered"]))


@pytest.mark.parametrize("args", [(1, 1, 0, 0), (4, 3, 1, 2), (5, 1, 0, 1, False),
                                  (6, 3, 2, 2), (7, 1, 2, 3, False)])
def test_partition_agrees_with_literal_unit_and_independent_translation_search(args):
    spec = CyclicDivisorSpec(*args)
    result = producer.cover_cyclic_domain(spec)
    assert result["complete"]
    validate_prefix(spec, result)
    expected = {}
    L = spec.order
    domain = build_cyclic_domain(spec)
    for i in range(domain.size):
        seeds = supports(domain.select(i))
        key = min(tuple(min(tuple(sorted((u*j+d) % L for j in row)) for d in range(L)) for row in seeds)
                  for u in range(L) if gcd(u, L) == 1)
        expected.setdefault(key, []).append(i)
    assert [[m[0] for m in g["maps"]] for g in result["groups"]] == list(expected.values())


def test_canonical_image_outside_domain_uses_native_anchor_and_preserves_prefix():
    spec = CyclicDivisorSpec(7, 11, 3, 3)
    domain = build_cyclic_domain(spec)
    normal = canonical_cyclic(domain.select(0))["canonical_supports"]
    with pytest.raises(ValueError):
        domain.rank(_candidate(normal["a"], normal["b"], 7))
    complete = producer.cover_cyclic_domain(spec)
    validate_prefix(spec, complete)
    assert complete["size"] == complete["covered"] == 9 and len(complete["groups"]) == 1
    steps = complete["usage"]["affine_steps"]
    base = CoverLimits()
    exact = replace(base, affine=replace(base.affine, max_steps=steps))
    assert producer.cover_cyclic_domain(spec, limits=exact)["complete"]
    limited = replace(base, affine=replace(base.affine, max_steps=steps-1))
    partial = producer.cover_cyclic_domain(spec, limits=limited)
    validate_prefix(spec, partial)
    assert partial["covered"] == 8 and partial["usage"]["affine_steps"] <= steps-1
    assert partial["groups"][0]["maps"] == complete["groups"][0]["maps"][:-1]


def test_group_ceiling_continues_through_known_keys_and_ignores_key_digest(monkeypatch):
    def same_digest(*args, **kwargs):
        return {**canonical_cyclic(*args, **kwargs), "canonical_key": "0"*64}

    monkeypatch.setattr(producer, "canonical_cyclic", same_digest)
    spec = CyclicDivisorSpec(7, 1, 2, 3)
    groups = producer.cover_cyclic_domain(spec, limits=CoverLimits(max_groups=3))
    members = producer.cover_cyclic_domain(spec, limits=CoverLimits(max_members=6))
    assert len(groups["groups"]) == 3 and groups["groups"] == members["groups"]
    assert groups["covered"] == members["covered"] == 6
    assert "max_groups" in groups["reason"] and "max_members" in members["reason"]
    validate_prefix(spec, groups)


@pytest.mark.parametrize("field", ["max_steps", "max_bits", "max_terms", "max_order"])
def test_preparation_and_affine_refusals_have_different_scope(field):
    base = CoverLimits()
    spec = CyclicDivisorSpec(5, 1, 2, 3)
    limited = replace(base, affine=replace(base.affine, **{field: 0}))
    partial = producer.cover_cyclic_domain(spec, limits=limited)
    validate_prefix(spec, partial)
    assert partial["covered"] == 0 and partial["reason"] and partial["usage"]["index_steps"]
    failed = producer.cover_cyclic_domain(spec, limits=replace(base, domain=replace(base.domain, max_steps=0)))
    assert failed["status"] == "budget_exhausted" and failed["size"] is failed["count"] is None
    invalid = producer.cover_cyclic_domain(CyclicDivisorSpec(4, 7, 2, 3))
    assert invalid["status"] == "invalid_record" and invalid["size"] is None


def test_a2_full_cover_and_actual_ordered_actions():
    spec = CyclicDivisorSpec(63, 0x7c39, 5, 5)
    result = producer.cover_cyclic_domain(spec, limits=CoverLimits(max_rank_steps=0))
    assert result["covered"] == 900 and result["complete"]
    assert [len(g["maps"]) for g in result["groups"]] == [75]*12
    assert result["usage"]["rank_steps"] == result["usage"]["distinct_supports"] == 0
    validate_prefix(spec, result)
