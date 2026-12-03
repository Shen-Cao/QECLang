from copy import deepcopy
from dataclasses import replace
from math import gcd

import pytest

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.constructions import LiftedProduct
from qeclang.constructions.cyclic_components import (
    ComponentLimits,
    admit_cyclic_components,
    check_cyclic_components,
    factor_cyclic_components,
    validate_component_certificate,
)
from qeclang.constructions.cyclic_components import factor
from qeclang.constructions.records import fingerprint
from qeclang.experiments.study import _candidate
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix


@pytest.mark.parametrize(
    "order, a, b, expected",
    [
        (1, [], [], (1, 1, 0, 0, (), ())),
        (13, [7], [], (13, 1, 7, 0, (0,), ())),
        (6, [], [4], (6, 1, 0, 4, (), (0,))),
        (5, [4], [1], (5, 1, 4, 1, (0,), (0,))),
        (12, [], [2, 6, 10], (4, 3, 0, 2, (), (0, 1, 2))),
        (24, [2, 8, 14], [3, 15], (6, 4, 2, 3, (0, 1, 2), (0, 2))),
        (12, [2, 8], [1, 5, 9], (2, 6, 2, 1, (0, 3), (0, 2, 4))),
        (13, [1, 5, 8], [3], (1, 13, 1, 3, (0, 4, 7), (0,))),
    ],
)
def test_bound_factor_and_origins(order, a, b, expected):
    parent = _candidate(a, b, order)
    result = factor_cyclic_components(parent)
    cert = result["certificate"]
    assert result["status"] == "factored" and cert["source"] == fingerprint(parent)
    relation = admit_cyclic_components(parent, cert)
    assert (
        relation.copies,
        relation.child_order,
        relation.origin_a,
        relation.origin_b,
        relation.a_support,
        relation.b_support,
    ) == expected
    assert relation.certificate() == cert
    assert relation.child_fingerprint == fingerprint(
        _candidate(expected[4], expected[5], expected[1])
    )
    assert gcd(relation.child_order, *relation.a_support, *relation.b_support) == 1


def test_reader_reconstructs_both_seeds_without_running_the_producer(monkeypatch):
    parent = _candidate([1, 53, 57], [2, 6, 14, 18], 60)
    cert = factor_cyclic_components(parent)["certificate"]
    monkeypatch.setattr(
        factor, "_produce", lambda *args: pytest.fail("reader ran factor discovery")
    )
    assert check_cyclic_components(parent, cert)["status"] == "checked"

    # This coarser decomposition reproduces every source exponent and uses its genuine child digest.
    coarse = {
        **cert,
        "copies": 2,
        "child_order": 30,
        "a_support": [0, 26, 28],
        "b_support": [0, 2, 6, 8],
    }
    coarse["child"] = fingerprint(_candidate(coarse["a_support"], coarse["b_support"], 30))
    forged = {**cert, "b_support": [0, 1, 2, 4]}
    forged["child"] = fingerprint(_candidate(forged["a_support"], forged["b_support"], 15))
    for altered in (
        coarse,
        forged,
        {**cert, "origin_b": 3},
        {**cert, "copies": 3},
        {**cert, "source": cert["child"]},
        {**cert, "child": cert["source"]},
    ):
        review = check_cyclic_components(parent, altered)
        assert review["status"] == "invalid_record" and review["copies"] is None
    shifted = _candidate([2, 54, 58], [2, 6, 14, 18], 60)
    assert check_cyclic_components(shifted, cert)["status"] == "invalid_record"


def test_malformed_wire_and_bounded_input():
    parent = _candidate([1, 5], [2], 12)
    cert = factor_cyclic_components(parent)["certificate"]
    for field, value in (
        ("schema", "wrong"),
        ("parent_order", True),
        ("copies", 0),
        ("copies", 2),
        ("origin_a", 12),
        ("child", "X" * 64),
        ("a_support", [1, 2]),
        ("a_support", [0, 1, 1]),
        ("a_support", [0, 3]),
        ("a_support", [False, 1]),
        ("a_support", (0, 1)),
        ("b_support", None),
    ):
        with pytest.raises(ValueError):
            validate_component_certificate({**cert, field: value})
    for invalid in (
        cert.keys(),
        {**cert, "unexpected": 0},
        {k: v for k, v in cert.items() if k != "source"},
    ):
        with pytest.raises(ValueError):
            validate_component_certificate(invalid)
    with pytest.raises(WorkLimitExceeded):
        validate_component_certificate(cert, limits=ComponentLimits(max_terms=2))
    with pytest.raises(WorkLimitExceeded):
        validate_component_certificate({**cert, "origin_a": 1 << 4097})


def test_relation_keeps_the_same_values_it_checked(monkeypatch):
    from qeclang.constructions.cyclic_components import model

    parent = _candidate([1, 5], [2], 12)
    cert = factor_cyclic_components(parent)["certificate"]
    validate = model.integer

    def change_during_validation(value, bits, name):
        validate(value, bits, name)
        if name == "child exponent":
            cert["a_support"][0] = False

    monkeypatch.setattr(model, "integer", change_during_validation)
    relation = admit_cyclic_components(parent, cert)
    assert cert["a_support"][0] is False
    assert type(relation.certificate()["a_support"][0]) is int


def test_independent_exact_budget_boundaries_and_shared_usage():
    parent = _candidate([2, 8], [1, 5, 9], 12)
    production = factor_cyclic_components(parent)
    cert = production["certificate"]
    review = check_cyclic_components(parent, cert)
    producer_cost, reader_cost = production["steps"], review["steps"]
    assert factor_cyclic_components(parent, limits=ComponentLimits(max_steps=producer_cost)) == {
        **production,
        "limits": {**production["limits"], "max_steps": producer_cost},
    }
    low = factor_cyclic_components(parent, limits=ComponentLimits(max_steps=producer_cost - 1))
    assert (
        low["status"] == "budget_exhausted"
        and low["steps"] < producer_cost
        and low["certificate"] is None
    )
    for local_cap, outer_cap in (
        (reader_cost - 1, 2 * reader_cost),
        (2 * reader_cost, reader_cost - 1),
    ):
        shared = ArithmeticBudget(outer_cap)
        with pytest.raises(WorkLimitExceeded):
            admit_cyclic_components(
                parent, cert, limits=ComponentLimits(max_steps=local_cap), budget=shared
            )
        assert 0 < shared.used <= min(outer_cap, local_cap)
    shared = ArithmeticBudget(2 * reader_cost)
    shared.charge(reader_cost)
    relation = admit_cyclic_components(
        parent, cert, limits=ComponentLimits(max_steps=reader_cost), budget=shared
    )
    assert relation.copies == 2 and shared.used == 2 * reader_cost
    with pytest.raises(WorkLimitExceeded):
        admit_cyclic_components(parent, cert, budget=shared)


def test_refuse_before_hashing_or_physical_allocation(monkeypatch):
    def forbid(*args):
        pytest.fail("unadmitted source was fingerprinted")

    parent = _candidate([0, 4], [0, 6], 12)
    work = ComponentLimits()
    monkeypatch.setattr(factor, "fingerprint", forbid)
    for policy in (
        replace(work, max_terms=3),
        replace(work, max_integer_bits=4),
        replace(work, max_steps=0),
    ):
        assert factor_cyclic_components(parent, limits=policy)["status"] == "budget_exhausted"
        assert check_cyclic_components(parent, {}, limits=policy)["status"] == "budget_exhausted"
    for orders, columns in (((2, 3), 1), ((13,), 2)):
        word = GroupAlgebraElement.from_terms(orders, [(0,) * len(orders)])
        matrix = GroupAlgebraMatrix(((word,) * columns,), columns, orders)
        parent = LiftedProduct(matrix, matrix)
        assert factor_cyclic_components(parent)["status"] == "unsupported"
        assert check_cyclic_components(parent, {})["status"] == "unsupported"


def test_sparse_factorization_does_not_iterate_the_parent_order(monkeypatch):
    copies = 1 << 1024
    parent = _candidate(
        [43 + i * copies for i in (0, 13, 14)], [97 + i * copies for i in (0, 1, 3, 4)], 15 * copies
    )

    def forbid(*args, **kwargs):
        pytest.fail("factorization attempted physical or block expansion")

    for name in ("lower", "sparse_checks", "symbolic_checks"):
        monkeypatch.setattr(LiftedProduct, name, forbid)
    result = factor_cyclic_components(parent)
    assert result["status"] == "factored"
    relation = admit_cyclic_components(parent, result["certificate"])
    assert relation.copies == copies and relation.child_order == 15
    cert = relation.certificate()
    changed = deepcopy(cert)
    changed["a_support"][1] = 2
    assert relation.a_support == (0, 13, 14)
    assert check_cyclic_components(parent, changed)["status"] == "invalid_record"
    assert check_cyclic_components(parent, cert)["status"] == "checked"
    assert (
        factor_cyclic_components(parent, limits=ComponentLimits(max_steps=1))["status"]
        == "budget_exhausted"
    )
