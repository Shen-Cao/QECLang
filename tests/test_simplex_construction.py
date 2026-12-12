from collections import Counter
from itertools import chain, pairwise

import pytest

from qeclang.constructions import simplex


def _ordered_labels(m):
    """Form each entire path using rotations of fixed-width binary strings."""
    for k in range(1, m):
        path = []
        for i in range(2**(k-1)):
            bits = bin(i)[2:].zfill(k-1)
            image = int(bits[-1]+bits[:-1], 2)
            path.extend((i, 2**(k-1) + image))
        assert sorted(path) == list(range(2**k))
        for u, v in pairwise(path):
            yield tuple(sorted((u ^ v, 2**k + u, 2**k + v)))


@pytest.mark.parametrize("m", range(2, 10))
def test_literal_paths_and_packed_row_order(m):
    n = 2**m-1
    rows = simplex.simplex_supports(m, max_sites=n)
    assert type(rows) is tuple and len(set(rows)) == len(rows) == n-m
    for sites, labels in zip(rows, _ordered_labels(m), strict=True):
        assert type(sites) is tuple and tuple(i+1 for i in sites) == labels
        a, b, c = labels
        assert 1 <= a < b < c <= n and a ^ b == c
    degrees = Counter(chain.from_iterable(rows))
    assert len(degrees) == n and max(degrees.values()) == {2: 1, 3: 3, 4: 4}.get(m, 5)
    checks = simplex.simplex_check(m, max_sites=n, max_bits=n*(n-m))
    assert checks.shape == (n-m, n) and checks.nnz == 3*(n-m)
    assert checks.rows == tuple(sum(1 << j for j in row) for row in rows)


@pytest.mark.parametrize("m", range(2, 9))
def test_kernel_is_exactly_the_constant_weight_linear_functions(m):
    checks = simplex.simplex_check(m)
    n = 2**m-1
    assert checks.rank() == n-m
    kernel = checks.nullspace()
    assert kernel.shape == (m, n)
    words = set()
    for coefficient in range(1, n+1):
        word = sum(((coefficient & label).bit_count() % 2) << (label-1) for label in range(1, n+1))
        assert word.bit_count() == 2**(m-1)
        assert checks.matvec(word) == 0 and kernel.contains(word)
        words.add(word)
    assert len(words) == n


def test_sparse_support_bound_is_attained_without_packing(monkeypatch):
    def reject(*args, **kwargs):
        raise AssertionError("unexpected matrix allocation")

    monkeypatch.setattr(simplex, "BinaryMatrix", reject)
    rows = simplex.simplex_supports(16)
    degrees = Counter(chain.from_iterable(rows))
    assert len(rows) == 65535-16
    assert max(degrees.values()) == degrees[14-1] == 5
    with pytest.raises(ValueError, match="max_bits"):
        simplex.simplex_check(16)


def test_rejections_precede_path_enumeration_and_large_shifts(monkeypatch):
    def reject(*args):
        raise AssertionError("unexpected path enumeration")

    monkeypatch.setattr(simplex, "_triples", reject)
    for m in (2, 3, 7, 15):
        n = (1 << m)-1
        for constructor in (simplex.simplex_check, simplex.simplex_supports):
            with pytest.raises(ValueError, match="max_sites"):
                constructor(m, max_sites=n-1)
        with pytest.raises(ValueError, match="max_bits"):
            simplex.simplex_check(m, max_sites=n, max_bits=n*(n-m)-1)
    for constructor in (simplex.simplex_check, simplex.simplex_supports):
        with pytest.raises(ValueError, match="max_sites"):
            constructor(1 << 100)
        for m in (-1, 0, 1, True, 2.5):
            with pytest.raises(ValueError):
                constructor(m)
        with pytest.raises(ValueError):
            constructor(3, max_sites=True)
    for limit in (False, None, -1, 100.0):
        with pytest.raises(ValueError):
            simplex.simplex_check(3, max_bits=limit)
