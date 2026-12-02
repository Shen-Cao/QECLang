from copy import deepcopy
from dataclasses import replace
from itertools import product
from random import Random

import pytest

from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.binomial_residual import BinomialResidualLimits, PAULI_SCHEMA, classify_binomial_residual
from qeclang.analysis.binomial_logicals import certify_binomial_logical
from qeclang.constructions import LiftedProduct
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix


def lift(orders, p, q, *, shifted=False):
    def matrix(step, origin):
        other = tuple((a+b) % m for a,b,m in zip(step,origin,orders))
        element = GroupAlgebraElement.from_terms(orders, (origin,other))
        return GroupAlgebraMatrix(((element,),), 1, orders)
    zero = (0,)*len(orders)
    return LiftedProduct(matrix(p, tuple(n-1 for n in orders) if shifted else zero),
                         matrix(q, tuple(1 % n for n in orders) if shifted else zero))


def pauli(x=(), z=()):
    return {"schema": PAULI_SCHEMA, "x": list(x), "z": list(z)}


def sites(word):
    return [i for i in range(word.bit_length()) if (word >> i) & 1]


def literal(code, x, z):
    sx, sz = code.hx.matvec(z), code.hz.matvec(x)
    logical = not (code.hx.contains(x) and code.hz.contains(z))
    return {"x_checks": sites(sx), "z_checks": sites(sz)}, ("detectable" if sx or sz else "logical" if logical else "stabilizer")


@pytest.mark.parametrize("orders,p,q", [((2,), (1,), (1,)), ((2,2),(1,1),(1,1)), ((1,2,3),(0,1,1),(0,0,2))])
def test_raw_syndromes_and_residual_class_agree_with_packed_css(orders,p,q):
    construction = lift(orders,p,q,shifted=True)
    dc = certify_binomial_distance(construction)["certificate"]
    code = construction.lower()
    limit = 1 << code.n
    rng = Random(2233)
    if code.n <= 4:
        errors = product(range(limit),repeat=2)
    else:
        errors = [(v,0) for v in range(min(256,limit))] + [(0,v) for v in range(min(256,limit))]
        errors += [(rng.randrange(limit), rng.randrange(limit)) for _ in range(30)]
    for x,z in errors:
        cx,cz = rng.randrange(limit),rng.randrange(limit)
        result = classify_binomial_residual(construction,dc,pauli(sites(x^cx),sites(z^cz)),correction=pauli(sites(cx),sites(cz)))
        syndrome, classification = literal(code,x,z)
        assert result["status"] == "checked" and result["syndrome"] == syndrome
        assert result["classification"] == classification and result["weight"] == (x | z).bit_count()
        assert (result["logical_components"] is None) == (classification == "detectable")
        if classification != "detectable":
            assert bool(result["logical_components"]) == (classification == "logical")


def test_distinct_components_keep_signatures_and_face_boundaries_cancel():
    construction = lift((2,2,2),(1,0,0),(0,1,0))
    dc = certify_binomial_distance(construction)["certificate"]
    code = construction.lower()
    z = sum(1 << i for i in (0,1,4,5))
    x = (1 << 5) | (1 << 7)
    expected = [{"component": 0, "x": [0,0], "z": [1,0]},
                {"component": 1, "x": [0,1], "z": [1,0]}]
    for row in range(code.hx.nrows):
        result = classify_binomial_residual(construction,dc,pauli(sites(x^code.hx.rows[row]),sites(z^code.hz.rows[row])))
        assert result["basis"] == [[2,0],[0,2]]
        assert result["syndrome"] == {"x_checks": [],"z_checks": []}
        assert result["logical_components"] == expected


def test_empty_residual_and_explicit_correction_remain_distinct():
    construction = lift((3,4),(1,0),(0,1))
    dc = certify_binomial_distance(construction)["certificate"]
    error = pauli([0,4],[0,6])
    same = classify_binomial_residual(construction, dc, error, correction=error)
    assert same["classification"] == "stabilizer" and same["weight"] == 0
    assert same["logical_components"] == [] and same["usage"]["residual_sites"] == 0
    assert same["usage"]["input_sites"] == 8 and same["usage"]["coordinate_steps"] == 0
    before = deepcopy(same)
    error["z"].append(13)
    dc["claim"]["distance"] += 1
    assert same == before
    raw = classify_binomial_residual(construction, before["distance_certificate"], pauli())
    assert raw["correction"] is None and raw["error"] == pauli()


def test_huge_blocks_are_never_materialized_and_coordinate_caps_are_joint(monkeypatch):
    count = 1 << 1000
    construction = lift((3,count,4), (1,0,0), (0,0,1), shifted=True)
    dc = certify_binomial_distance(construction)["certificate"]
    sparse = certify_binomial_logical(construction,dc,sector="z",component=count-1)["certificate"]
    def forbidden(*a, **k):
        raise AssertionError("unexpected materialization")
    monkeypatch.setattr(LiftedProduct,"lower",forbidden)
    monkeypatch.setattr(LiftedProduct,"sparse_checks",forbidden)
    error = pauli(sparse["dual"],sparse["operator"])
    limits = BinomialResidualLimits()
    result = classify_binomial_residual(construction,dc,error,limits=limits)
    assert result["status"] == "checked" and result["basis"] == [[3,0],[0,4]]
    assert result["logical_components"] == [{"component":count-1,"x":[0,1],"z":[1,0]}]
    usage = result["usage"]
    assert usage["coordinate_steps"] == 3*(2*usage["residual_sites"]+usage["located_vertices"])
    for field, cost in (("max_input_sites",usage["input_sites"]),("max_coordinate_steps",usage["coordinate_steps"]),
                        ("max_steps",usage["steps"]),("max_factors",3)):
        assert classify_binomial_residual(construction,dc,error,limits=replace(limits,**{field:cost}))["status"] == "checked"
        refused = classify_binomial_residual(construction,dc,error,limits=replace(limits,**{field:cost-1}))
        assert refused["status"] == "budget_exhausted"
        assert all(refused[k] is None for k in ("classification","logical_components","weight","error","basis","syndrome","distance_certificate"))


@pytest.mark.parametrize("bad", [None, {"schema": PAULI_SCHEMA,"x":[]}, pauli([1,1]), pauli([2,1]), pauli([-1]),
                                  pauli([12]), pauli([True]), {"schema": PAULI_SCHEMA, "x": (), "z": []}])
def test_malformed_paulis_release_no_partial_claim(bad):
    construction = lift((2,3),(1,0),(0,1))
    dc = certify_binomial_distance(construction)["certificate"]
    result = classify_binomial_residual(construction,dc,bad)
    assert result["status"] == "invalid_record" and result["syndrome"] is None and result["error"] is None


def test_refusals_precede_unbounded_work_and_source_change_invalidates_evidence(monkeypatch):
    import qeclang.analysis.binomial_residual.producer as classifier
    construction = lift((4,3),(1,0),(0,1))
    dc = certify_binomial_distance(construction)["certificate"]
    other = lift((4,3),(1,0),(0,1),shifted=True)
    assert classify_binomial_residual(other,dc,pauli())["status"] == "invalid_record"
    assert classify_binomial_residual(construction,dc,pauli([1 << 6000]))["status"] == "budget_exhausted"
    with monkeypatch.context() as m:
        m.setattr(classifier,"check_binomial_distance",lambda *a,**k: pytest.fail("evaluated over-cap sparse input"))
        result = classify_binomial_residual(construction,dc,pauli([0]*50),limits=BinomialResidualLimits(max_input_sites=49))
        assert result["status"] == "budget_exhausted" and result["usage"]["steps"] == 0
    a,b=1,1
    for _ in range(280):
        a,b=b,a+b
    fib = lift((b,), (a,), (1,))
    dc = certify_binomial_distance(fib)["certificate"]
    result = classify_binomial_residual(fib,dc,pauli([0]))
    assert result["usage"]["steps"] > 500 and result["usage"]["coordinate_steps"] == 1
    assert classify_binomial_residual(fib,dc,pauli([0]),limits=BinomialResidualLimits(max_steps=200))["status"] == "budget_exhausted"
