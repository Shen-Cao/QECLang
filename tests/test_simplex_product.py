"""Ordered incidence and admission checks for sparse simplex products."""
import pytest

from qeclang.algebra import BinaryMatrix, SparseBinaryMatrix
from qeclang.codes import SparseCSSCode
from qeclang.constructions import hypergraph_product, repetition_check
from qeclang.constructions import simplex_product as product
from qeclang.constructions.simplex import simplex_check


@pytest.mark.parametrize("m,length", [
    (2, None), (2, 5), (3, 2), (3, None), (3, 7), (4, 2), (4, None), (5, 3), (5, None),
])
def test_sparse_product_matches_both_ordered_kronecker_blocks(m, length):
    b = 2**(m-1) if length is None else length
    seed = simplex_check(m)
    dense = hypergraph_product(seed, repetition_check(b))
    sparse = product.simplex_repetition(m, length)
    assert isinstance(sparse, SparseCSSCode)
    assert sparse.to_packed() == dense and dense.k == m
    edges = dense.hx.nnz + dense.hz.nnz
    shared = sum((x & z).bit_count() for x in dense.hx.rows for z in dense.hz.rows)
    work = dense.hx.nrows + dense.hz.nrows + edges + shared
    assert dense.hx.nrows + dense.hz.nrows == sparse.n - m
    assert sparse.validation_work == work
    assert product.simplex_product_shape(m, length) == dict(
        m=m, length=b, n=seed.ncols, seed_rows=seed.nrows, n_qubits=dense.n,
        x_checks=dense.hx.nrows, z_checks=dense.hz.nrows, edges=edges, validation_work=work)
    assert sparse.locality.max_qubit_degree <= 7 and sparse.locality.max_check_weight <= 7


def test_open_repetition_endpoints_have_one_adjacent_edge():
    code = product.simplex_repetition(2, 3)
    assert code.hx.rows == ((0, 3, 6, 9), (1, 4, 7, 9, 10), (2, 5, 8, 10))
    assert code.hz.rows == ((0, 1, 9), (1, 2, 10), (3, 4, 9), (4, 5, 10),
                            (6, 7, 9), (7, 8, 10))


def _forbid(*args, **kwargs):
    pytest.fail("unexpected materialization")


def test_exact_combined_caps_and_refusal_before_seed_generation(monkeypatch):
    limits = dict(max_sites=40, max_checks=37, max_edges=150, max_validation_work=331)
    code = product.simplex_repetition(3, **limits)
    assert (code.n, code.hx.nrows, code.hz.nrows, code.validation_work) == (40, 16, 21, 331)
    monkeypatch.setattr(product, "simplex_supports", _forbid)
    for name, cap in limits.items():
        with pytest.raises(ValueError, match=name):
            product.simplex_repetition(3, **{**limits, name: cap - 1})
        for invalid in (True, -1, 1.5):
            with pytest.raises(ValueError, match=name):
                product.simplex_repetition(3, **{**limits, name: invalid})


def test_integer_only_shape_and_extreme_requests(monkeypatch):
    monkeypatch.setattr(product, "simplex_supports", _forbid)
    monkeypatch.setattr(SparseBinaryMatrix, "from_supports", _forbid)
    huge = 1 << 1024
    shape = product.simplex_product_shape(512, max_sites=huge)
    assert shape["length"] == 1 << 511 and shape["n"] == (1 << 512) - 1
    assert shape["x_checks"] + shape["z_checks"] == shape["n_qubits"] - 512
    with pytest.raises(ValueError, match="max_checks"):
        product.simplex_repetition(512, max_sites=huge, max_checks=0)
    for m, length in ((huge, None), (huge, 2), (2, huge), (10, None)):
        with pytest.raises(ValueError, match="max_sites"):
            product.simplex_repetition(m, length)


@pytest.mark.parametrize("bad", [True, 1, 0, -3, 2.5])
def test_dimensions_require_integers_at_least_two(bad):
    with pytest.raises(ValueError):
        product.simplex_repetition(bad)
    with pytest.raises(ValueError):
        product.simplex_repetition(2, bad)


@pytest.mark.parametrize("m,length,sites", [(8, None, 64_009), (12, 3, 20_451)])
def test_large_sparse_products_do_not_materialize_packed_checks(monkeypatch, m, length, sites):
    monkeypatch.setattr(BinaryMatrix, "__init__", _forbid)
    monkeypatch.setattr(SparseBinaryMatrix, "to_packed", _forbid)
    shape = product.simplex_product_shape(m, length, max_sites=sites)
    code = product.simplex_repetition(m, length, max_sites=sites, max_checks=sites-m,
                                      max_edges=shape["edges"], max_validation_work=shape["validation_work"])
    assert code.n == sites and code.hx.nnz + code.hz.nnz == shape["edges"]
    assert code.validation_work == shape["validation_work"]
    assert code.locality.max_check_weight == code.locality.max_qubit_degree == 7
