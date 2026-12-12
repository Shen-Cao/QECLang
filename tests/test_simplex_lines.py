from collections import Counter

import pytest

from qeclang.algebra import SparseBinaryMatrix
from qeclang.algebra.binary import set_bits
from qeclang.analysis import simplex_lines
from qeclang.codes import SparseCSSCode
from qeclang.constructions import hypergraph_product, repetition_check
from qeclang.constructions.simplex import simplex_check
from qeclang.constructions.simplex_product import simplex_repetition


@pytest.mark.parametrize("m,b", [(2, 2), (3, 5), (4, 3), (4, 8)])
def test_line_totals_against_all_seed_combinations_and_literal_product(m, b):
    seed = simplex_check(m)
    code = hypergraph_product(seed, repetition_check(b))
    target = code.hx.matvec(sum(1 << (i*b) for i in range(seed.ncols)))
    assert tuple(set_bits(target)) == tuple(range(0, code.hx.nrows, b))
    lines, incidence, visits = set(), Counter(), 0
    for mask in range(1, 1 << seed.nrows):
        word = 0
        for i in set_bits(mask):
            word ^= seed.rows[i]
        if word.bit_count() != 3:
            continue
        labels = tuple(i+1 for i in set_bits(word))
        assert labels[0] ^ labels[1] == labels[2] and labels not in lines
        lines.add(labels)
        actual = parity = 0
        for i in set_bits(mask):
            for j in range(b):
                check = i*b+j
                parity ^= (target >> check) & 1
                actual ^= code.hx.rows[check]
                visits += 1
        assert parity == 1 and actual.bit_count() == 3*b
        incidence.update(set_bits(actual))
    row = simplex_lines.check_simplex_lines(m, b)
    assert row["status"] == "checked" and row["seed_rank"] == seed.nrows
    assert row["lines"] == len(lines) == row["total_price"]
    assert row["physical_xors"] == visits == row["seed_xors"]*b
    assert row["incidence_visits"] == (5*b-2)*row["seed_xors"]
    assert all(incidence[i] == (row["vv_load"] if i < seed.ncols*b else row["cc_load"]) for i in range(code.n))
    assert 3*row["total_price"] == row["capacity"]*seed.ncols


def test_default_63_site_seed_uses_sparse_physical_checks(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("unexpected full matrix materialization")

    monkeypatch.setattr(SparseCSSCode, "to_packed", forbidden)
    monkeypatch.setattr(SparseBinaryMatrix, "to_packed", forbidden)
    row = simplex_lines.check_simplex_lines(6, max_bits=1_000_000, max_work=2_500_000)
    assert (row["n_qubits"], row["length"], row["line_weight"]) == (3783, 32, 96)
    assert row["lines"] == 651 and row["capacity"] == row["vv_load"] == 31 and row["cc_load"] == 0
    assert row["payload_bits"] < row["x_checks"]*row["n_qubits"]
    assert row["work"] >= row["physical_xors"] + row["incidence_visits"]


def test_resource_caps_are_exact_and_shape_limits_precede_construction(monkeypatch):
    full = simplex_lines.check_simplex_lines(5)
    policy = dict(max_sites=full["n_qubits"], max_lines=full["lines"],
                  max_bits=full["payload_bits"], max_work=full["work"])
    assert simplex_lines.check_simplex_lines(5, **policy) == full
    with pytest.raises(ValueError, match="max_work"):
        simplex_lines.check_simplex_lines(5, max_work=full["work"]-1)

    def forbidden(*args, **kwargs):
        raise AssertionError("input preflight was skipped")

    monkeypatch.setattr(simplex_lines, "simplex_check", forbidden)
    monkeypatch.setattr(simplex_lines, "simplex_repetition", forbidden)
    for key, value in policy.items():
        for cap in (value-1 if key != "max_work" else 0, False, -1):
            with pytest.raises(ValueError, match=key):
                simplex_lines.check_simplex_lines(5, **{key: cap})
    with pytest.raises(ValueError, match="max_sites"):
        simplex_lines.check_simplex_lines(1 << 80)


def test_bad_seed_elimination_and_wrong_shape_are_rejected(monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(simplex_lines, "tracked_reduce", lambda *args: (0, None))
        with pytest.raises(ValueError, match="original seed"):
            simplex_lines.check_simplex_lines(3)
    foreign = simplex_repetition(3, 5)
    monkeypatch.setattr(simplex_lines, "simplex_repetition", lambda *args, **kwargs: foreign)
    with pytest.raises(ValueError, match="dimensions"):
        simplex_lines.check_simplex_lines(3, 4)


def test_permuted_physical_rows_and_nonzero_cc_support_are_rejected(monkeypatch):
    code = simplex_repetition(3, 4)
    first, second, *rest = code.hx.rows
    order = SparseCSSCode(SparseBinaryMatrix((second, first, *rest), code.n), code.hz)
    # Exchange VV site 1 and the first CC site. Neither belongs to the
    # syndrome-generating physical word, so the separate line check is needed.
    swap = {1: 28, 28: 1}

    def permute(matrix):
        return SparseBinaryMatrix.from_supports(
            ([swap.get(i, i) for i in row] for row in matrix.rows), matrix.ncols)

    shifted = SparseCSSCode(permute(code.hx), permute(code.hz))
    for bad, reason in ((order, "target syndrome"), (shifted, "physical line support")):
        monkeypatch.setattr(simplex_lines, "simplex_repetition", lambda *args, **kwargs: bad)
        with pytest.raises(ValueError, match=reason):
            simplex_lines.check_simplex_lines(3, 4)
