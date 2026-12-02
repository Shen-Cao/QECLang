from copy import deepcopy
from dataclasses import replace

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.binomial_residual import (
    BinomialResidualLimits, PAULI_SCHEMA, classify_binomial_residual, producer, section)
from qeclang.analysis.binomial_residual.check import check_binomial_residual
from qeclang.constructions import LiftedProduct
from qeclang.symbolic import GroupAlgebraElement as G, GroupAlgebraMatrix as M


def lift(orders, a, b):
    def seed(terms):
        return M(((G.from_terms(orders, terms),),), 1, orders)
    return LiftedProduct(seed(a), seed(b))


def pauli(x=(), z=()):
    return {"schema": PAULI_SCHEMA, "x": list(x), "z": list(z)}


def receipt(code, error, correction=None, **kwargs):
    return classify_binomial_residual(code, certify_binomial_distance(code)["certificate"],
                                      error, correction=correction, **kwargs)


def assert_no_facts(report, status="invalid_record"):
    assert report["status"] == status, report
    for key in ("weight", "basis", "source", "syndrome", "logical_components", "classification"):
        assert report[key] is None


def test_disconnected_loops_cancel_only_in_the_same_torus(monkeypatch):
    orders = (3, 2, 3)
    source = lift(orders, ((0, 0, 0), (0, 0, 1)), ((0, 0, 0), (0, 1, 0)))
    a = [0, 1, 2]
    same, different = [3, 4, 5], [6, 7, 8]
    boundaries = receipt(source, pauli(z=a+same))
    separate = receipt(source, pauli(z=a+different))
    corrected = receipt(source, pauli(z=a+different), pauli(z=different))
    nothing = receipt(source, pauli(x=a, z=a), pauli(x=a, z=a))

    def forbidden(*args, **kwargs):
        pytest.fail("Euler reader called a cochain or a physical matrix producer")

    monkeypatch.setattr(producer, "logical_components", forbidden)
    monkeypatch.setattr(producer.PhysicalGeometry, "edge", forbidden)
    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    monkeypatch.setattr(BinaryMatrix, "rank", forbidden)
    for data, ids in ((boundaries, []), (separate, [0, 1]), (corrected, [0]), (nothing, [])):
        r = check_binomial_residual(source, data)
        assert r["status"] == "checked" and r["basis"] == [[3, 0], [0, 2]]
        assert r["logical_components"] == [{"component": c, "x": [0, 0], "z": [1, 0]} for c in ids]
        assert r["classification"] == ("logical" if ids else "stabilizer")
    assert check_binomial_residual(source, boundaries)["usage"]["located_vertices"] == 2
    assert check_binomial_residual(source, nothing)["usage"]["located_vertices"] == 0


def test_raw_face_row_syndrome_and_common_vertex_origin_for_closed_dual_components():
    code = lift((3, 2, 3), ((1, 0, 0), (1, 0, 1)), ((0, 0, 0), (0, 1, 0)))
    y = receipt(code, pauli(x=[0], z=[0]))
    checked = check_binomial_residual(code, y)
    assert checked["classification"] == "detectable" and checked["weight"] == 1
    assert checked["syndrome"] == {"x_checks": [12, 14], "z_checks": [0, 3]}
    assert checked["logical_components"] is None and checked["usage"]["located_vertices"] == 0
    loop = receipt(code, pauli(x=[18, 19, 20]))
    r = check_binomial_residual(code, loop)
    assert r["status"] == "checked"
    assert r["logical_components"] == [{"component": 0, "x": [1, 0], "z": [0, 0]}]
    shifted = deepcopy(loop)
    shifted["logical_components"][0]["component"] = 1
    assert_no_facts(check_binomial_residual(code, shifted))
    swapped = dict(y, syndrome={"x_checks": [0, 3], "z_checks": [12, 14]})
    assert_no_facts(check_binomial_residual(code, swapped))


def test_canonical_hnf_invariant_under_signed_change_of_verified_period_basis():
    source = lift((13,), ((0,), (1,)), ((0,), (5,)))
    row = receipt(source, pauli(z=[1, 2, 13, 18, 23]))
    assert row["classification"] == "logical"
    old = check_binomial_residual(source, row)
    assert old["basis"] == [[13, 0], [8, 1]]
    signed = deepcopy(row)
    u = signed["distance_certificate"]["basis"][0]
    signed["distance_certificate"]["basis"][0] = [-x for x in u]
    review = check_binomial_residual(source, signed)
    assert review["status"] == "checked" and review["logical_components"] == old["logical_components"]
    # Same lattice but a noncanonical output frame would change bit coordinates.
    assert_no_facts(check_binomial_residual(source, dict(row, basis=[[13, 0], [-5, 1]])))
    assert_no_facts(check_binomial_residual(source, dict(row, basis=signed["distance_certificate"]["basis"])))


def test_bad_locator_or_rebound_inputs_release_no_classification(monkeypatch):
    code = lift((3, 2, 3), ((0, 0, 0), (0, 0, 1)), ((0, 0, 0), (0, 1, 0)))
    row = receipt(code, pauli(z=[0, 1, 2, 6, 7, 8]))
    other = lift((3, 2, 3), ((1, 0, 0), (1, 0, 1)), ((0, 0, 0), (0, 1, 0)))
    for target, data in (
            (other, row), (code, dict(row, source="0"*64)), (code, dict(row, weight=True)),
            (code, dict(row, classification="stabilizer", logical_components=[])),
            (code, dict(row, error=pauli(z=[0, 1, 2]))), (code, dict(row, correction=pauli(x=[0]))),
            (code, dict(row, error=pauli(z=[1, 0]))), (code, dict(row, error=pauli(z=[0, 0]))),
            (code, dict(row, error=pauli(z=[True]))), (code, dict(row, error=pauli(x=[2*18]))),
            (code, dict(row, logical_components=row["logical_components"][::-1]))):
        assert_no_facts(check_binomial_residual(target, data))

    genuine = section.Section.locate

    def wrong_coset(self, vertex):
        component, xy = genuine(self, vertex)
        return (component+1) % 3, xy

    monkeypatch.setattr(section.Section, "locate", wrong_coset)
    rejected = check_binomial_residual(code, row)
    assert_no_facts(rejected)
    assert "coordinate equation" in rejected["reason"]


def test_independent_work_caps_sparse_at_astronomical_width_and_no_evidence(monkeypatch):
    m = 1 << 1000
    code = lift((m, 3), ((0, 0), (m//2, 0)), ((0, 0), (m//2, 0)))
    # Two VV edges connect the same pair of vertices across one horizontal period.
    sites = [3*(m//2-1)+2, 3*(m-1)+2]
    row = receipt(code, pauli(z=sites))
    monkeypatch.setattr(LiftedProduct, "lower", lambda *a, **k: pytest.fail("physical allocation"))
    checked = check_binomial_residual(code, row)
    assert checked["status"] == "checked" and checked["weight"] == 2
    assert checked["logical_components"] == [{"component": 3*m//2-1, "x": [0, 0], "z": [1, 0]}]
    used = checked["usage"]
    assert used["input_sites"] == used["residual_sites"] == 2 and used["located_vertices"] == 1
    assert used["coordinate_steps"] == 6
    limits = BinomialResidualLimits(max_factors=2, max_integer_bits=code.n.bit_length(),
                                    max_steps=used["steps"], max_coordinate_steps=used["coordinate_steps"],
                                    max_input_sites=used["input_sites"])
    assert check_binomial_residual(code, row, limits=limits)["status"] == "checked"
    for key in ("max_factors", "max_integer_bits", "max_steps", "max_coordinate_steps", "max_input_sites"):
        policy = replace(limits, **{key: getattr(limits, key)-1})
        assert_no_facts(check_binomial_residual(code, row, limits=policy), "budget_exhausted")
    stopped = receipt(code, pauli(z=sites), limits=BinomialResidualLimits(max_input_sites=0))
    assert_no_facts(check_binomial_residual(code, stopped), "no_evidence")
    assert_no_facts(check_binomial_residual(code, dict(stopped, classification="logical")))


def test_reported_usage_is_historical_and_strict_claim_types_are_checked():
    code = lift((2, 2), ((0, 0), (1, 0)), ((0, 0), (0, 1)))
    row = receipt(code, pauli(z=[0, 2]))
    changed = dict(row, usage=dict.fromkeys(row["usage"], 0))
    actual = check_binomial_residual(code, changed)
    assert actual["status"] == "checked" and actual["usage"]["steps"] > 0
    wrong = deepcopy(row)
    wrong["logical_components"][0]["z"][0] = True
    assert_no_facts(check_binomial_residual(code, wrong))
    open_y = receipt(code, pauli(x=[0], z=[0]))
    assert_no_facts(check_binomial_residual(code, dict(open_y, logical_components=[])))
