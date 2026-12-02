from dataclasses import replace
from itertools import product
from math import prod

import pytest

from qeclang.analysis import binomial_logicals as logicals
from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.certificates import LogicalWitness, verify_css_logical
from qeclang.constructions import LiftedProduct
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix


def source(orders, p, q, first=None, second=None):
    zero = (0,) * len(orders)
    def matrix(origin, step):
        end = tuple((x+y) % m for x,y,m in zip(origin, step, orders))
        value = GroupAlgebraElement.from_terms(orders, (origin, end))
        return GroupAlgebraMatrix(((value,),), 1, orders)
    return LiftedProduct(matrix(first or zero, p), matrix(second or zero, q))


def forbidden(*args, **kwargs):
    raise AssertionError("unadmitted physical or group-sized expansion")


def anchors(orders, p, q):
    def add(t, v):
        return tuple((x+y) % m for x,y,m in zip(t,v,orders))
    points = list(product(*(range(m) for m in orders)))
    subgroup, queue = {points[0]}, [points[0]]
    while queue:
        vertex = queue.pop()
        for t in (p,q):
            nxt = add(vertex, t)
            if nxt not in subgroup:
                subgroup.add(nxt)
                queue.append(nxt)
    return sorted({min(add(vertex, h) for h in subgroup) for vertex in points})


def flatten(point, orders):
    index = 0
    for value, m in zip(point, orders):
        index = index*m+value
    return index


@pytest.mark.parametrize("orders", [(2,2), (2,3), (2,2,2), (1,2,2,1), (3,3)])
def test_original_labels_and_component_order_against_literal_cosets(orders):
    vectors = list(product(*(range(m) for m in orders)))
    for p, q in product(vectors[1:], repeat=2):
        lift = source(orders, p, q, vectors[-2], vectors[1])
        code = lift.lower()
        distance = certify_binomial_distance(lift)["certificate"]
        a1 = max(lift.a.rows[0][0].terms)
        b0 = min(lift.b.rows[0][0].terms)
        cosets = anchors(orders, p, q)
        assert len(cosets) == code.k//2
        for i, anchor in enumerate(cosets):
            for sector in ("x", "z"):
                result = logicals.certify_binomial_logical(lift, distance, sector=sector, component=i)
                cert = result["certificate"]
                assert cert["schema"] == logicals.PRODUCT_SCHEMA and cert["operator_offset"] == [0,0]
                assert cert["component"] == i and result["status"] == "paired"
                assert result["coordinate_steps"] == len(orders)*result["path_steps"]
                op, dual = (sum(1 << j for j in cert[key]) for key in ("operator", "dual"))
                assert verify_css_logical(code, LogicalWitness(sector, op, dual, cert["distance"]))
                assert dual.bit_count() == cert["conjugate_weight"]
                if sector == "z":
                    check = code.hx.rows[flatten(anchor, orders)]
                else:
                    face = tuple((r+a-b) % m for r,a,b,m in zip(anchor,a1,b0,orders))
                    check = code.hz.rows[flatten(face, orders)]
                assert check & op


def test_coordinate_budget_joint_exact_cutoffs_and_cyclic_compatibility(monkeypatch):
    limits = logicals.BinomialLogicalLimits()
    lift = source((3,7), (1,0), (0,1))
    dc = certify_binomial_distance(lift)["certificate"]
    def run(**settings):
        return logicals.certify_binomial_logical(lift, dc, sector="z", limits=replace(limits, **settings))
    exact = run(max_coordinate_steps=20)
    assert exact["status"] == "paired" and exact["coordinate_steps"] == 20 and exact["path_steps"] == 10
    for cap in (6,19):
        partial = run(max_coordinate_steps=cap)
        assert partial["status"] == "operator_only" and partial["coordinate_steps"] == 6
        assert partial["certificate"]["operator"] == exact["certificate"]["operator"]
        assert partial["certificate"]["dual"] is None and "max_coordinate_steps" in partial["reason"]
    assert run(max_steps=exact["steps"])["status"] == "paired"
    cyclic = source((7,), (1,), (2,))
    old = logicals.certify_binomial_logical(cyclic, certify_binomial_distance(cyclic)["certificate"], sector="x",
                                            limits=replace(limits, max_coordinate_steps=0, max_factors=1))
    assert old["status"] == "paired" and old["coordinate_steps"] == 0 and "operator_offset" not in old["certificate"]
    monkeypatch.setattr(logicals, "product_walk", forbidden)
    for settings in ({"max_steps": exact["steps"]-1}, {"max_coordinate_steps":5}, {"max_factors":1}):
        refusal = run(**settings)
        assert refusal["status"] == "budget_exhausted" and refusal["certificate"] is None
        assert refusal["coordinate_steps"] == refusal["path_steps"] == 0


def test_astronomical_coset_count_and_partner_are_admitted_separately(monkeypatch):
    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    monkeypatch.setattr(LiftedProduct, "sparse_checks", forbidden)
    inactive = 1 << 1000
    orders = (1,3,inactive,5)
    lift = source(orders, (0,1,0,0), (0,0,0,1), (0,2,inactive-1,4), (0,1,inactive-2,2))
    dc = certify_binomial_distance(lift)["certificate"]
    result = logicals.certify_binomial_logical(lift, dc, sector="x", component=inactive-1,
                                               limits=logicals.BinomialLogicalLimits(max_coordinate_steps=32))
    assert result["status"] == "paired" and result["coordinate_steps"] == 32
    cert = result["certificate"]
    assert cert["component"] == inactive-1 and (cert["distance"], cert["conjugate_weight"]) == (3,5)
    assert max(cert["operator"] + cert["dual"]) >= prod(orders)
    active = (1 << 512)+1
    lift = source((active,inactive), (1,0), (1,0))
    dc = certify_binomial_distance(lift)["certificate"]
    partial = logicals.certify_binomial_logical(lift, dc, sector="z", component=inactive-1,
                                                limits=logicals.BinomialLogicalLimits(max_coordinate_steps=4))
    assert partial["status"] == "operator_only"
    assert partial["certificate"]["conjugate_weight"] == active and partial["coordinate_steps"] == 4
    assert len(partial["certificate"]["operator"]) == 2
