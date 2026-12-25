from collections import Counter
from fractions import Fraction
from itertools import combinations, product

import pytest

from qeclang.algebra.binary import set_bits
from qeclang.analysis.simplex_gap import (
    classify_simplex_z, inspect_simplex_xor, simplex_gap, simplex_z_word, slice_mixture,
)
from qeclang.constructions import simplex_repetition


@pytest.mark.parametrize("m,b", tuple(product((2, 3, 4), (2, 3))))
def test_affine_labels_distinguish_physical_logical_classes(m, b):
    code = simplex_repetition(m, b).to_packed()
    facts = simplex_gap(m, b)
    assert (facts["n"], facts["rank_x"], facts["rank_z"], facts["k"]) == (
        code.n, code.hx.rank(), code.hz.rank(), code.k)
    words = []
    for label in range(1 << m):
        candidate = simplex_z_word(m, label, b)
        vector = sum(1 << i for i in candidate["z"])
        assert tuple(set_bits(code.hx.matvec(vector))) == tuple(candidate["sx"])
        details = classify_simplex_z(m, candidate["z"], b)
        assert details["label"] == label
        assert details["minimum_in_class"] and details["global_minimum"] == bool(label)
        assert details["weight"] == (facts["minimum_weight"] if label else facts["other_class_minimum"])
        for stabilizer in code.hz.rows:
            shifted = classify_simplex_z(m, list(set_bits(vector ^ stabilizer)), b)
            assert shifted["label"] == label
        words.append(vector)
    for left, right in combinations(words, 2):
        assert not code.hz.contains(left ^ right)
        assert (left ^ right).bit_count() == facts["d_z"]
    assert not code.hx.contains((1 << code.n)-1)


@pytest.mark.parametrize("m,b", [(2, 2), (2, 3), (3, 2)])
def test_complete_per_class_weight_spectrum(m, b):
    code = simplex_repetition(m, b).to_packed()
    origin = simplex_z_word(m, 0, b)
    counts = {i: Counter() for i in range(1 << m)}
    basis = code.hx.nullspace().rows
    x = sum(1 << j for j in origin["z"])
    for i in range(1 << len(basis)):
        if i:
            x ^= basis[(i & -i).bit_length()-1]
        result = classify_simplex_z(m, tuple(set_bits(x)), b)
        counts[result["label"]][x.bit_count()] += 1
    facts = simplex_gap(m, b)
    assert counts[0][min(counts[0])] == facts["other_class_multiplicity"]
    assert min(counts[0]) == facts["other_class_minimum"]
    for label in range(1, 1 << m):
        assert min(counts[label]) == facts["minimum_weight"]
        assert counts[label][facts["minimum_weight"]] == 1


def test_local_parity_polytope_witness_for_every_redundant_row():
    m, b = 3, 2
    h = simplex_repetition(m, b).to_packed().hx
    target = sum(1 << j for j in simplex_z_word(m, length=b)["sx"])
    n = (1 << m)-1
    for chosen in range(1 << h.nrows):
        indices = list(set_bits(chosen))
        row = 0
        for i in indices:
            row ^= h.rows[i]
        point = inspect_simplex_xor(m, indices, b)
        labels = [i+1 for i in range(n) if (row >> (i*b)) & 1]
        assert labels == point["slice_labels"]
        assert point["rhs"] == (chosen & target).bit_count() % 2
        t = point["size"]
        uniform = Fraction(*point["uniform_mass"])
        ones = Fraction(*point["ones_mass"])
        assert 0 <= ones <= 1 and ones+uniform == 1
        if t:
            assert t >= 3 and ones + uniform*point["uniform_weight"]/t == Fraction(1, 3)
            assert point["uniform_weight"] % 2 == t % 2 == point["rhs"]


def test_symbolic_scaling_and_exact_fractions():
    for m in (2, 3, 4, 5, 9, 64, 512, 1024):
        r = simplex_gap(m)
        n = (1 << m)-1
        assert r["n"] == n**2 - m*((n-1)//2)
        assert r["distance"] == 1 << (m-1)
        assert r["multiplicity"] == r["logical_classes"] == n
        assert r["obstruction_even_with_parity"] == (m >= 4)
        assert Fraction(*r["price_ratio"]) == Fraction(r["line_count"], r["capacity"]) == Fraction(n, 3)
        assert Fraction(*r["all_check_lp"]) + Fraction(*r["additive_gap"]) == (n-1)//2
    assert simplex_gap(4)["n"] == 197
    assert simplex_gap(4)["minimum_weight"] == 7
    assert simplex_gap(4)["price_ratio"] == [5, 1]


def test_admission_guards_and_wrong_syndrome():
    for m in (False, 1, 2.0, 1 << 90):
        with pytest.raises(ValueError):
            simplex_gap(m)
    for options in ({"length": 1}, {"max_integer_bits": 0}, {"max_integer_bits": 10},
                    {"max_integer_bits": 4097}):
        with pytest.raises(ValueError):
            simplex_gap(10, **options)
    for label in (-1, True, 16):
        with pytest.raises(ValueError):
            simplex_z_word(4, label)
    for raw in ([0, 0], [True], [-1], [197], [1, 0], set()):
        with pytest.raises(ValueError):
            classify_simplex_z(4, raw)
        with pytest.raises(ValueError):
            inspect_simplex_xor(4, raw)
    with pytest.raises(ValueError, match="syndrome"):
        classify_simplex_z(4, [])
    for count in (1, 2):
        with pytest.raises(ValueError):
            slice_mixture(count)
