from dataclasses import replace
from itertools import product
from math import prod

import pytest

from qeclang.algebra.polynomial import ArithmeticBudget
from qeclang.analysis import binomial_product_paths
from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.analysis.binomial_logical_check import check_binomial_logical, to_native_binomial_witness
from qeclang.analysis.binomial_logicals import BinomialLogicalLimits, certify_binomial_logical
from qeclang.analysis.binomial_product_winding import prefix_radices
from qeclang.analysis.certificate_io import verify_certificate_record
from qeclang.constructions import LiftedProduct
from qeclang.symbolic import GroupAlgebraElement as G, GroupAlgebraMatrix as M


def lift(orders, a, b):
    def seed(terms):
        return M(((G.from_terms(orders, terms),),), 1, orders)
    return LiftedProduct(seed(a), seed(b))


def proof(code, *, sector="z", component=0, limits=BinomialLogicalLimits()):
    distance = certify_binomial_distance(code)["certificate"]
    return certify_binomial_logical(code, distance, sector=sector, component=component, limits=limits)["certificate"]


def must_refuse(code, cert, *, status="invalid_record", limits=BinomialLogicalLimits()):
    report = check_binomial_logical(code, cert, limits=limits)
    assert report["status"] == status, report
    for key in ("distance", "weight", "dual_weight", "operator_class", "dual_class", "evidence",
                "component_anchor", "operator_anchor"):
        assert report[key] is None
    return report


def test_prefix_minors_give_the_lexicographic_transversal_of_actual_cosets():
    for orders in ((2, 3), (2, 2, 2), (1, 3, 2), (2, 3, 4)):
        ambient = list(product(*(range(m) for m in orders)))
        for p, q in product(ambient[1:], repeat=2):
            radices, g = prefix_radices(orders, p, q, ArithmeticBudget())
            # A literal BFS, with a fresh least remaining root for each coset.
            unseen = set(ambient)
            roots = []
            while unseen:
                root = min(unseen)
                roots.append(root)
                pending = [root]
                unseen.remove(root)
                while pending:
                    v = pending.pop()
                    for step in (p, q):
                        nxt = tuple((x+y) % m for x, y, m in zip(v, step, orders))
                        if nxt in unseen:
                            unseen.remove(nxt)
                            pending.append(nxt)
            assert prod(radices) == g == len(roots)
            assert list(product(*(range(s) for s in radices))) == roots
    # The prefix is already transitive before an inactive factor is appended.
    assert prefix_radices((2, 2, 5), (1, 0, 0), (0, 1, 0), ArithmeticBudget()) == ([1, 1, 5], 5)


def test_translated_deformed_minimum_path_rechecks_without_the_producer(monkeypatch):
    code = lift((2, 13), ((0, 0), (0, 1)), ((0, 0), (0, 5)))
    cert = proof(code)
    # Replace +x,+x,-y,-y,-y by +x,-y,+x,-y,-y, then translate two horizontal steps.
    changed = dict(cert, operator=[3, 12, 28, 33, 37], operator_offset=[2, 0])
    assert changed["operator"] != cert["operator"]
    native_code = code.lower()
    monkeypatch.setattr(binomial_product_paths, "product_walk",
                        lambda *args, **kwargs: pytest.fail("reader regenerated a path"))
    monkeypatch.setattr(LiftedProduct, "lower", lambda *a, **kw: pytest.fail("reader lowered the lift"))
    checked = check_binomial_logical(code, changed)
    assert checked["status"] == "checked" and checked["evidence"] == "paired"
    assert checked["component_anchor"] == [0, 0] and checked["operator_anchor"] == [0, 2]
    assert checked["coordinate_steps"] == 2 * (len(changed["operator"]) + len(changed["dual"]))
    portable = to_native_binomial_witness(code, changed, code=native_code)
    assert portable["status"] == "checked" and verify_certificate_record(native_code, portable["certificate"])
    assert "incident" in must_refuse(code, dict(changed, operator_offset=[0, 0]))["reason"]


@pytest.mark.parametrize("sector", ["x", "z"])
def test_anchor_uses_componentwise_translation_and_original_dual_face_origin(sector):
    code = lift((4, 3), ((1, 0), (1, 1)), ((0, 2), (2, 2)))
    cert = proof(code, component=1, sector=sector)
    # P=(0,1). Translate each local block site by one last-axis step; carries stay in that axis.
    moved = []
    for j in cert["operator"]:
        block, site = divmod(j, 12)
        first, second = divmod(site, 3)
        moved.append(block*12 + first*3 + (second+1) % 3)
    accepted = dict(cert, operator=sorted(moved), operator_offset=[1, 0])
    report = check_binomial_logical(code, accepted)
    assert report["status"] == "checked" and report["operator_anchor"] == [1, 1]
    must_refuse(code, dict(accepted, component=0))
    other = proof(code, component=0, sector=sector)
    assert "overlap" in must_refuse(code, dict(accepted, dual=other["dual"]))["reason"]
    must_refuse(code, dict(accepted, operator_offset=[0, 0], dual=None))
    partial = check_binomial_logical(code, dict(accepted, dual=None))
    assert partial["evidence"] == "operator_only" and partial["weight"] == 2


def test_flat_carries_wrong_factor_schema_and_disconnected_conjugates_rejected():
    code = lift((2, 3), ((0, 0), (0, 1)), ((0, 0), (1, 2)))
    cert = proof(code)
    wrong = sorted((s//6)*6 + (s+1) % 6 for s in cert["operator"])
    must_refuse(code, dict(cert, operator=wrong, operator_offset=[1, 0]))
    must_refuse(code, dict(cert, schema="qeclang.binomial_logical_certificate.v1"))
    must_refuse(code, {k: v for k, v in cert.items() if k != "operator_offset"})
    for offset in (None, [False, 0], [0, 0, 0]):
        must_refuse(code, dict(cert, operator_offset=offset))
    must_refuse(code, dict(cert, operator_offset=[1 << 4096, 0]), status="budget_exhausted")
    rectangle = lift((2, 4), ((0, 0), (1, 0)), ((0, 0), (0, 1)))
    pair = proof(rectangle)
    assert pair["distance"] == 2 and pair["conjugate_weight"] == 4
    # Two disjoint even, length-two dual circuits. This has the right claimed weight.
    assert "connected" in must_refuse(rectangle, dict(pair, dual=[8, 9, 12, 13]))["reason"]


def test_astronomical_product_anchor_preflight_exact_resource_boundaries(monkeypatch):
    m = 1 << 1000
    code = lift((m, 3), ((0, 0), (m//2, 0)), ((0, 0), (m//2, 0)))
    components = 3*m//2
    record = proof(code, component=components-1)
    monkeypatch.setattr(LiftedProduct, "lower", lambda *a, **kw: pytest.fail("unexpected physical allocation"))
    checked = check_binomial_logical(code, record)
    assert checked["status"] == "checked" and checked["component_anchor"] == [m//2-1, 2]
    assert checked["coordinate_steps"] == 8 and checked["path_steps"] == 4
    caps = BinomialLogicalLimits(max_factors=2, max_coordinate_steps=8, max_path_steps=4,
                                 max_support_indices=4, max_integer_bits=code.n.bit_length(), max_steps=checked["steps"])
    assert check_binomial_logical(code, record, limits=caps)["status"] == "checked"
    for name in ("max_factors", "max_steps", "max_path_steps", "max_support_indices",
                 "max_coordinate_steps", "max_integer_bits"):
        limited = replace(caps, **{name: getattr(caps, name)-1})
        refused = must_refuse(code, record, status="budget_exhausted", limits=limited)
        if name == "max_coordinate_steps":
            assert refused["coordinate_steps"] == refused["path_steps"] == 0
    partial = proof(code, component=components-1, limits=BinomialLogicalLimits(max_coordinate_steps=4))
    assert check_binomial_logical(code, partial, limits=replace(caps, max_coordinate_steps=4))["evidence"] == "operator_only"
    native = to_native_binomial_witness(code, record, max_axis=0)
    assert native["status"] == "budget_exhausted" and native["certificate"] is None
