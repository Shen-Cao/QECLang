from copy import deepcopy
from itertools import combinations, product
from math import gcd

import pytest

from qeclang.analysis import binomial_distance as distance
from qeclang.analysis import binomial_lattice as lattice
from qeclang.analysis.distance import css_distance
from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import fingerprint
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix
from qeclang.algebra.polynomial import WorkLimitExceeded


def scalar(a, b, order):
    def matrix(terms):
        element = GroupAlgebraElement.from_terms((order,), ((i,) for i in terms))
        return GroupAlgebraMatrix(((element,),), 1, (order,))
    return LiftedProduct(matrix(a), matrix(b))


def forbidden(*args, **kwargs):
    raise AssertionError("unnecessary expansion or lattice reduction")


def test_cyclic_lattice_matches_literal_physical_css_codes():
    for order in range(2, 7):
        for a, b in product(combinations(range(order), 2), repeat=2):
            lift = scalar(a, b, order)
            code = lift.lower()
            result = distance.certify_binomial_distance(lift)
            checked = distance.check_binomial_distance(lift, result["certificate"])
            assert result["status"] == "exact" and checked["status"] == "checked"
            assert checked["k"] == code.k and checked["rank_x"] == code.hx.rank() and checked["rank_z"] == code.hz.rank()
            for sector in ("x", "z"):
                physical = css_distance(code, sector, max_weight=checked["distance"])
                assert physical.status == "exact" and physical.lower_bound == checked["d_"+sector] == checked["distance"]


def test_nonunit_generators_disconnected_offsets_and_winding_parallel_edges():
    for order, a, b, k, d in ((2, (0,1), (0,1), 2, 2),
                              (6, (3,5), (2,5), 2, 2),
                              (12, (1,5), (5,11), 4, 2),
                              (15, (0,3), (5,11), 6, 3)):
        lift = scalar(a, b, order)
        result = distance.certify_binomial_distance(lift)
        assert (result["n"], result["k"], result["distance"]) == (2*order, k, d)
    for order in range(2, 33):
        for p, q in combinations(range(1, order), 2):
            lift = scalar((0,p), (0,q), order)
            result = distance.certify_binomial_distance(lift)
            # Enumerate all Manhattan shells up to the smaller single-axis period.
            upper = min(order//gcd(order, p), order//gcd(order, q))
            expected = next(w for w in range(1, upper + 1)
                            if any((p*x + q*(w-abs(x))*sign) % order == 0
                                   for x in range(-w, w+1) for sign in (-1,1)))
            assert result["distance"] == expected


def test_certificate_is_source_bound_and_verifier_accepts_valid_signed_bases(monkeypatch):
    lift = scalar([1,2], [2,6], 13)
    result = distance.certify_binomial_distance(lift)
    cert = result["certificate"]
    assert cert["source"] == fingerprint(lift)
    assert result == distance.certify_binomial_distance(lift)
    monkeypatch.setattr(lattice, "reduced_kernel_basis", forbidden)
    valid = deepcopy(cert)
    valid["basis"][0] = [-value for value in valid["basis"][0]]
    assert distance.check_binomial_distance(lift, valid)["status"] == "checked"
    shifted = scalar([2,3], [2,6], 13)
    assert distance.check_binomial_distance(shifted, cert)["status"] == "invalid_record"
    for malformed in ([[0,0], cert["basis"][1]], [[1,0],[0,13]],
                      [[2*x for x in cert["basis"][0]], cert["basis"][1]],
                      [[x+5*y for x,y in zip(*cert["basis"])], cert["basis"][1]]):
        bad = {**cert, "basis": malformed}
        assert distance.check_binomial_distance(lift, bad)["status"] == "invalid_record"
    for key in cert["claim"]:
        bad = deepcopy(cert)
        bad["claim"][key] += 1
        assert distance.check_binomial_distance(lift, bad)["distance"] is None


def test_huge_order_without_lowering_and_checking_without_reduction(monkeypatch):
    size = 2**1024 - 1
    lift = scalar((1, 2), (2, 2**512 + 2), size)
    monkeypatch.setattr(LiftedProduct, "symbolic_checks", forbidden)
    monkeypatch.setattr(LiftedProduct, "lower", forbidden)
    result = distance.certify_binomial_distance(lift)
    assert result["status"] == "exact" and result["steps"] < 100
    assert result["distance"] == 2**512 + 1
    monkeypatch.setattr(lattice, "reduced_kernel_basis", forbidden)
    checked = distance.check_binomial_distance(lift, result["certificate"])
    assert checked["status"] == "checked" and checked["distance"] == result["distance"]


def test_bit_and_step_refusals_leave_no_claims(monkeypatch):
    lift = scalar([1,2], [2,6], 13)
    produced = distance.certify_binomial_distance(lift)
    cert = produced["certificate"]
    methods = ((distance.certify_binomial_distance, (lift,)), (distance.check_binomial_distance, (lift, cert)))
    for method, args in methods:
        initial = method(*args)
        assert method(*args, limits=distance.BinomialLimits(max_steps=initial["steps"]))["status"] == initial["status"]
        for limit in (0, 1, initial["steps"]-1):
            failed = method(*args, limits=distance.BinomialLimits(max_steps=limit))
            assert failed["status"] == "budget_exhausted" and failed["steps"] == limit
            assert failed["distance"] is None and failed["k"] is None and failed.get("certificate") is None
        assert method(*args, limits=distance.BinomialLimits(max_integer_bits=5))["status"] == initial["status"]
    over = {**cert, "basis": [[1 << 4097, 0], [0,1]]}
    assert distance.check_binomial_distance(lift, over)["status"] == "budget_exhausted"
    monkeypatch.setattr(distance, "fingerprint", forbidden)
    assert distance.certify_binomial_distance(lift, limits=distance.BinomialLimits(max_integer_bits=4))["status"] == "budget_exhausted"
    assert distance.certify_binomial_distance(scalar([0,1], [1,2], 1 << 100_000))["status"] == "budget_exhausted"
    for single in ([], [0], [0,1,2]):
        assert distance.certify_binomial_distance(scalar(single, [1,2], 13))["status"] == "unsupported"
    for options in ({"max_integer_bits": 4097}, {"max_steps": False}, {"max_integer_bits": -1}):
        with pytest.raises(ValueError):
            distance.BinomialLimits(**options)


def test_only_scalar_seeds_admit_distance_certificates():
    element = GroupAlgebraElement.from_terms((3,5), ((1,1),(1,2)))
    for row in ((element,element),(element,)):
        matrix = GroupAlgebraMatrix((row,), len(row), (3,5))
        lift = LiftedProduct(matrix,matrix)
        expected = "invalid_record" if len(row) == 1 else "unsupported"
        assert distance.check_binomial_distance(lift, {})["status"] == expected
    with pytest.raises(TypeError):
        distance.certify_binomial_distance("lift")


def test_schema_admission_is_exact_fixed_arity_and_range_checked():
    cert = distance.certify_binomial_distance(scalar([0,1], [0,2], 5))["certificate"]
    assert distance.validate_binomial_certificate(cert) is None
    bad = [
        {**cert, "schema": "other"}, {**cert, "unknown": True}, {**cert, "basis": []},
        {**cert, "source": "F"*64}, {**cert, "basis": [[True,0],[0,1]]},
        {**cert, "claim": {**cert["claim"], "distance": -1}}, {**cert, "basis": [(1,2),(2,3)]},
    ]
    for record in bad:
        with pytest.raises(ValueError):
            distance.validate_binomial_certificate(record)
    with pytest.raises(WorkLimitExceeded):
        distance.validate_binomial_certificate(cert, max_integer_bits=1)
