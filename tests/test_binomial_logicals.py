from copy import deepcopy
from dataclasses import replace
from itertools import combinations, product

import pytest

from qeclang.analysis import binomial_logicals as logicals
from qeclang.analysis.binomial_distance import certify_binomial_distance, check_binomial_distance
from qeclang.analysis.binomial_geometry import manhattan, optimal_conjugate, shortest_winding
from qeclang.analysis.certificates import LogicalWitness, verify_css_logical
from qeclang.constructions import LiftedProduct
from qeclang.experiments.study import _candidate

Limits = logicals.BinomialLogicalLimits


def produce(lift, *, sector="z", component=0, limits=Limits()):
    distance = certify_binomial_distance(lift)["certificate"]
    return logicals.certify_binomial_logical(lift, distance, sector=sector, component=component, limits=limits)


def packed(sites):
    return sum(1 << i for i in sites)


def oracle_conjugate_weight(code, sector, primary):
    opposite = code.hz if sector == "z" else code.hx
    for weight in range(1, code.n + 1):
        for sites in combinations(range(code.n), weight):
            word = packed(sites)
            if (word & primary).bit_count() % 2 and not opposite.matvec(word):
                return weight
    raise AssertionError("no dual logical detected")


def test_physical_supports_and_minimum_conjugates_across_original_offsets():
    for order in range(2, 7):
        for a, b in product(combinations(range(order), 2), repeat=2):
            lift = _candidate(a, b, order)
            code = lift.lower()
            distance = certify_binomial_distance(lift)["certificate"]
            for component, sector in product(range(code.k//2), ("x", "z")):
                result = logicals.certify_binomial_logical(lift, distance, component=component, sector=sector)
                cert = result["certificate"]
                assert result["status"] == "paired" and cert["distance"] == distance["claim"]["distance"]
                assert all(cert[key] == sorted(set(cert[key])) for key in ("operator", "dual"))
                op, dual = packed(cert["operator"]), packed(cert["dual"])
                assert verify_css_logical(code, LogicalWitness(sector, op, dual, cert["distance"]))
                assert cert["conjugate_weight"] == dual.bit_count() == oracle_conjugate_weight(code, sector, op)
                assert result["support_indices"] == result["path_steps"] == cert["distance"] + cert["conjugate_weight"]


def test_minimum_conjugate_requires_integer_shift_outside_four_shortest_candidates():
    lift = _candidate([0,1], [0,100], 102)
    cert = produce(lift)["certificate"]
    assert cert["distance"] == 3 and cert["conjugate_weight"] == 51
    basis = ((2,1), (-20,41))
    w = shortest_winding(basis)
    assert w == (2,1) and optimal_conjugate(basis, w) == (0,51)
    assert min(manhattan(c) for c in (basis[1], (-18,42), (22,-40))) == 60
    assert oracle_conjugate_weight_small_classes(basis, w) == 51
    assert len(cert["dual"]) == 51


def oracle_conjugate_weight_small_classes(basis, w):
    u, v = basis
    area = abs(u[0]*v[1] - u[1]*v[0])
    odd = []
    for i, j in product(range(-15,16), repeat=2):
        tx, ty = i*u[0]+j*v[0], i*u[1]+j*v[1]
        if ((w[0]*ty-w[1]*tx)//area) % 2:
            odd.append(abs(tx)+abs(ty))
    return min(odd)


def test_geometry_class_selection_and_deterministic_ties():
    basis = ((2,0),(0,2))
    assert shortest_winding(basis) == (0,2)
    assert shortest_winding(basis, parity=(1,0)) == (2,0)
    assert shortest_winding(basis, parity=(0,1)) == (0,2)
    assert optimal_conjugate(basis, (0,-2)) == (2,0)
    for parity in ((1,1), (0,0), (True,False), (2,0), (1,)):
        with pytest.raises(ValueError):
            shortest_winding(basis, parity=parity)


def test_astronomical_partner_and_component_do_not_trigger_expansion(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("physical expansion is forbidden")
    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    monkeypatch.setattr(LiftedProduct, "symbolic_checks", forbidden)
    order = (1 << 1024) + 1
    lift = _candidate([0,1], [0,1], order)
    for sector in ("x","z"):
        row = produce(lift, sector=sector, limits=Limits(max_path_steps=2, max_support_indices=2))
        cert = row["certificate"]
        assert row["status"] == "operator_only" and row["path_steps"] == row["support_indices"] == 2
        assert cert["dual"] is None and len(cert["operator"]) == cert["distance"] == 2
        assert cert["conjugate_weight"] == manhattan(cert["conjugate_winding"]) == order
        assert any(i >= order for i in cert["operator"])
    g = 1 << 1000
    components = _candidate([0,g], [0,g], 2*g)
    result = produce(components, component=g-1, limits=Limits(max_path_steps=4, max_support_indices=4))
    assert result["status"] == "paired" and result["path_steps"] == 4
    assert result["certificate"]["component"] == g-1


@pytest.mark.parametrize("field", ["max_path_steps", "max_support_indices"])
def test_exact_output_cutoffs_and_preflight(field, monkeypatch):
    lift = _candidate([0,1], [0,1], 7)
    complete = produce(lift)
    assert complete["path_steps"] == 9
    for cap in (2,8):
        partial = produce(lift, limits=replace(Limits(), **{field: cap}))
        assert partial["status"] == "operator_only" and partial["path_steps"] == 2
        assert partial["certificate"]["operator"] == complete["certificate"]["operator"]
        assert field in partial["reason"]
    assert produce(lift, limits=replace(Limits(), **{field:9}))["status"] == "paired"
    monkeypatch.setattr(logicals, "_walk", lambda *a: pytest.fail("visited an edge before checking limits"))
    failed = produce(lift, limits=replace(Limits(), **{field:1}))
    assert failed["certificate"] is None and failed["status"] == "budget_exhausted" and failed["path_steps"] == 0


def test_source_binding_input_admission_and_arithmetic_budget():
    lift = _candidate([1,2], [0,3], 7)
    old = certify_binomial_distance(lift)["certificate"]
    start = check_binomial_distance(lift, old)["steps"]
    completed = logicals.certify_binomial_logical(lift, old, sector="x", limits=Limits(max_steps=start+3))
    assert completed["status"] == "paired" and completed["steps"] == start+3
    for budget in (0,start-1,start,start+2):
        refused = logicals.certify_binomial_logical(lift, old, sector="x", limits=Limits(max_steps=budget))
        assert refused["status"] == "budget_exhausted" and refused["certificate"] is None and refused["path_steps"] == 0
    unchanged = deepcopy(completed["certificate"]["distance_certificate"])
    old["claim"]["distance"] += 1
    assert completed["certificate"]["distance_certificate"] == unchanged
    assert logicals.certify_binomial_logical(lift, old, sector="x")["status"] == "invalid_record"
    source_mismatch = _candidate([2,3], [0,3], 7)
    assert logicals.certify_binomial_logical(source_mismatch, unchanged, sector="x")["status"] == "invalid_record"
    assert logicals.certify_binomial_logical(_candidate([],[],7), unchanged, sector="x")["status"] == "unsupported"
    for options in (dict(sector="y"), dict(sector="x", component=True), dict(sector="x", component=1)):
        with pytest.raises(ValueError):
            logicals.certify_binomial_logical(lift, unchanged, **options)
    with pytest.raises(ValueError):
        Limits(max_path_steps=True)
