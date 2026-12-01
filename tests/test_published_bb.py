"""Literal Table-3 transcription and independent physical-convention checks."""
from dataclasses import FrozenInstanceError
import json

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.catalog.published_bb import (
    PUBLISHED_BB_SCHEMA, PUBLISHED_BB_SOURCE, bb_case, build_published_bb,
    check_published_bb_convention, published_bb_cases,
)
from qeclang.catalog.references import reference_cases
from qeclang.codes import CSSCode
from qeclang.constructions.lifted import LiftedProduct
from qeclang.symbolic.group_algebra import GroupAlgebraElement
from qeclang.symbolic.matrix import GroupAlgebraMatrix


# Independently transcribed from arXiv:2308.07915v2 Table 3, not distance evidence.
TABLE = (
    ("bb_72", (6, 6), ((3, 0), (0, 1), (0, 2)), ((0, 3), (1, 0), (2, 0)), 72, 12, 6),
    ("bb_90", (15, 3), ((9, 0), (0, 1), (0, 2)), ((0, 0), (2, 0), (7, 0)), 90, 8, 10),
    ("bb_108", (9, 6), ((3, 0), (0, 1), (0, 2)), ((0, 3), (1, 0), (2, 0)), 108, 8, 10),
    ("bb_144", (12, 6), ((3, 0), (0, 1), (0, 2)), ((0, 3), (1, 0), (2, 0)), 144, 12, 12),
    ("bb_288", (12, 12), ((3, 0), (0, 2), (0, 7)), ((0, 3), (1, 0), (2, 0)), 288, 12, 18),
    ("bb_360", (30, 6), ((9, 0), (0, 1), (0, 2)), ((0, 3), (25, 0), (26, 0)), 360, 12, 24),
    ("bb_756", (21, 18), ((3, 0), (0, 10), (0, 17)), ((0, 5), (3, 0), (19, 0)), 756, 16, 34),
)


def test_table_transcription_is_versioned_immutable_and_separate_from_old_snapshot():
    cases = published_bb_cases()
    assert type(cases) is tuple
    assert [(c.id, c.orders, c.a_terms, c.b_terms, c.reported_n, c.reported_k,
             c.reported_distance) for c in cases] == list(TABLE)
    assert all(bb_case(c.id) is c and c.case_id == c.id and c.version == 1 for c in cases)
    with pytest.raises(FrozenInstanceError):
        cases[0].reported_k = 999
    assert len(reference_cases()) == 14
    assert not {c.id for c in cases} & {c.id for c in reference_cases()}


@pytest.mark.parametrize("case", published_bb_cases(), ids=lambda case: case.id)
def test_metadata_distinguishes_reported_exact_distance_and_upper_only(case):
    data = case.to_dict()
    assert json.loads(json.dumps(data, allow_nan=False)) == data
    assert data["schema"] == PUBLISHED_BB_SCHEMA
    assert data["parameter_status"] == "literature_report_only"
    assert data["provenance"]["source"] == PUBLISHED_BB_SOURCE
    assert data["provenance"]["arxiv"] == "2308.07915v2"
    distance = data["reported"]["distance"]
    assert distance["scope"] == "code_distance"
    assert distance["upper_bound"] == case.reported_distance
    if case.id in ("bb_360", "bb_756"):
        assert distance["status"] == "reported_upper_bound" and distance["lower_bound"] is None
    else:
        assert distance["status"] == "reported_exact"
        assert distance["lower_bound"] == distance["upper_bound"]
    assert "circuit_distance" not in json.dumps(data)
    data["paper_b_terms"][0][0] = 999
    data["reported"]["distance"]["upper_bound"] = 999
    assert case.to_dict()["paper_b_terms"][0][0] != 999
    assert case.reported_distance != 999


@pytest.mark.parametrize("case", published_bb_cases(), ids=lambda case: case.id)
def test_compact_build_and_all_ordered_rows_match_paper_with_correct_n_k(case):
    lift = build_published_bb(case.id)
    assert lift.a.shape == lift.b.shape == (1, 1)
    assert lift.a.orders == lift.b.orders == case.orders
    assert lift.a.rows[0][0].terms == frozenset(case.a_terms)
    negative_b = frozenset(((-x) % case.orders[0], (-y) % case.orders[1]) for x, y in case.b_terms)
    assert lift.b.rows[0][0].terms == negative_b
    assert lift.n == case.reported_n
    code = lift.lower(max_sites=1024, max_bits=1_000_000)
    assert code.n == case.reported_n and code.k == case.reported_k
    checked = check_published_bb_convention(case.id, code)
    assert (checked.status, checked.scope, checked.reason) == ("verified", "ordered_paper_css_rows", None)
    assert checked.case_id == case.id and checked.steps == 8 * code.n
    assert all(row.bit_count() == 6 for row in code.hx.rows + code.hz.rows)
    assert code.hx.nrows == code.hz.nrows == code.n // 2


def test_non_square_raw_shift_sign_wraparound_and_little_endian_blocks():
    code = build_published_bb("bb_90").lower()
    # l=15,m=3; row (0,0): A=x^9+y+y^2, B=1+x^2+x^7.
    assert code.hx.rows[0] == sum(1 << i for i in (27, 1, 2, 45, 51, 66))
    assert code.hz.rows[0] == sum(1 << i for i in (0, 39, 24, 63, 47, 46))
    # Last row is (14,2); x and y shifts wrap their respective factors.
    assert code.hx.rows[44] == sum(1 << i for i in (26, 42, 43, 89, 50, 65))
    assert code.hz.rows[44] == sum(1 << i for i in (44, 38, 23, 62, 88, 87))


def test_build_does_not_expand_or_analyze_and_accepts_even_cyclic_orders(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("recipe loading must stay symbolic")
    for cls, names in ((LiftedProduct, ("lower", "sparse_checks", "symbolic_checks")),
                       (GroupAlgebraElement, ("lower", "lower_sparse")),
                       (GroupAlgebraMatrix, ("lower", "lower_sparse")),
                       (BinaryMatrix, ("rank", "solve", "rref", "nullspace"))):
        for name in names:
            monkeypatch.setattr(cls, name, forbidden)
    for case in published_bb_cases():
        assert build_published_bb(case.id).n == case.reported_n
        assert len(case.to_dict()["orders"]) == 2
    assert any(order % 2 == 0 for order in build_published_bb("bb_72").a.orders)


def test_checker_is_independent_of_all_producer_lowering_and_rank_helpers(monkeypatch):
    codes = [(case.id, build_published_bb(case.id).lower()) for case in published_bb_cases()]
    def forbidden(*args, **kwargs):
        raise AssertionError("convention reader cannot use producer helpers")
    import qeclang.catalog.published_bb as published
    monkeypatch.setattr(published, "build_published_bb", forbidden)
    for cls, names in ((LiftedProduct, ("lower", "sparse_checks", "symbolic_checks")),
                       (GroupAlgebraElement, ("_support_at", "lower", "lower_sparse", "involution")),
                       (GroupAlgebraMatrix, ("lower", "lower_sparse", "adjoint")),
                       (BinaryMatrix, ("rank", "solve", "rref", "nullspace", "transpose"))):
        for name in names:
            monkeypatch.setattr(cls, name, forbidden)
    for identifier, code in codes:
        assert check_published_bb_convention(identifier, code).status == "verified"


def test_naive_seed_and_transpose_sector_row_order_mixups_are_rejected():
    case, lift = bb_case("bb_90"), build_published_bb("bb_90")
    code = lift.lower()
    raw_b = GroupAlgebraElement.from_terms(case.orders, case.b_terms)
    naive = LiftedProduct(lift.a, GroupAlgebraMatrix(((raw_b,),), 1, case.orders)).lower()
    transposed = LiftedProduct(lift.a.adjoint(), lift.b.adjoint()).lower()
    swapped = CSSCode(code.hz, code.hx)
    reordered = CSSCode(BinaryMatrix(code.hx.rows[::-1], code.n), code.hz)
    changed_basis = CSSCode(BinaryMatrix((code.hx.rows[0] ^ code.hx.rows[1],)
                                        + code.hx.rows[1:], code.n), code.hz)
    for wrong in (naive, transposed, swapped, reordered, changed_basis):
        assert (wrong.n, wrong.k) == (code.n, code.k)
        checked = check_published_bb_convention(case.id, wrong)
        assert checked.status == "mismatch" and checked.steps > 0


def test_reversing_ordered_group_factors_is_not_the_same_physical_presentation():
    case = bb_case("bb_90")
    orders = case.orders[::-1]
    a = GroupAlgebraElement.from_terms(orders, (term[::-1] for term in case.a_terms))
    b = GroupAlgebraElement.from_terms(orders, (term[::-1] for term in case.b_terms)).involution()
    wrong = LiftedProduct(GroupAlgebraMatrix(((a,),), 1, orders),
                          GroupAlgebraMatrix(((b,),), 1, orders)).lower()
    assert wrong.n == case.reported_n and wrong.k == case.reported_k
    assert check_published_bb_convention(case.id, wrong).status == "mismatch"


def test_limits_have_exact_boundaries_partial_work_and_preallocation_refusal(monkeypatch):
    identifier = "bb_72"
    code = build_published_bb(identifier).lower()
    payload, steps = code.n * code.n + 2 * code.n, 8 * code.n
    assert check_published_bb_convention(identifier, code, max_sites=code.n,
                                        max_bits=payload, max_steps=steps).status == "verified"
    partial = check_published_bb_convention(identifier, code, max_steps=steps - 1)
    assert partial.status == "budget_exhausted" and partial.steps == steps - 1
    assert check_published_bb_convention(identifier, code, max_steps=0).steps == 0
    import qeclang.catalog.published_bb as published
    def forbidden(*args, **kwargs):
        raise AssertionError("preflight must precede expected-row generation")
    monkeypatch.setattr(published, "_paper_row", forbidden)
    for limits in ({"max_sites": code.n - 1}, {"max_bits": payload - 1}):
        check = check_published_bb_convention(identifier, code, **limits)
        assert check.status == "budget_exhausted" and check.steps == 0
    empty = CSSCode(BinaryMatrix((), code.n), BinaryMatrix((), code.n))
    assert check_published_bb_convention(identifier, empty).status == "mismatch"


def test_unknown_identifiers_types_and_malformed_limits():
    code = build_published_bb("bb_72").lower()
    for function in (bb_case, build_published_bb):
        with pytest.raises(KeyError):
            function("bb_882")
        with pytest.raises(TypeError):
            function(72)
    with pytest.raises(TypeError):
        check_published_bb_convention("bb_72", code.to_stabilizer())
    for name in ("max_sites", "max_bits", "max_steps"):
        for value in (-1, True, 0.5):
            with pytest.raises(ValueError):
                check_published_bb_convention("bb_72", code, **{name: value})
