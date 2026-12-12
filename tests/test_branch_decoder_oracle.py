"""Compare bounded branch decoding to independently enumerated binary syndrome fibers."""
from dataclasses import FrozenInstanceError
from itertools import product
from random import Random

import pytest

from qeclang.algebra import BinaryMatrix, SparseBinaryMatrix
from qeclang.decoding.branch import BranchDecoder


def _presentations(rows, n):
    supports = tuple(tuple(j for j in range(n) if (mask >> j) & 1) for mask in rows)
    return BinaryMatrix(rows, n), SparseBinaryMatrix(supports, n)


def _minima(supports, n):
    """Enumerate bit tuples directly, retaining all tied minimum words per syndrome."""
    best = {}
    for bits in product((0, 1), repeat=n):
        syndrome = sum((sum(bits[j] for j in check) % 2) << i for i, check in enumerate(supports))
        word = sum(value << i for i, value in enumerate(bits))
        weight = sum(bits)
        if syndrome not in best or best[syndrome][0] > weight:
            best[syndrome] = weight, {word}
        elif best[syndrome][0] == weight:
            best[syndrome][1].add(word)
    return best


def _compare(rows, n, radii):
    packed, sparse = _presentations(rows, n)
    best = _minima(sparse.rows, n)
    for checks in (packed, sparse):
        for radius in radii:
            decoder = BranchDecoder(checks, max_weight=radius)
            for syndrome in range(1 << len(rows)):
                actual = decoder.decode(syndrome)
                weight, minima = best.get(syndrome, (n+1, set()))
                assert 1 <= actual.nodes <= 100_000
                if weight <= radius:
                    assert actual.status == "found" and actual.success
                    assert type(actual.error) is int and actual.error in minima
                    assert actual.weight == weight == actual.error.bit_count()
                else:
                    assert actual.status == "weight_limit" and not actual.success
                    assert actual.error is actual.weight is None


@pytest.mark.parametrize("m,n", [(m, n) for m, n in product(range(5), repeat=2) if m*n <= 9])
def test_all_small_binary_matrices_syndromes_and_radii(m, n):
    for rows in product(range(1 << n), repeat=m):
        _compare(rows, n, range(n+1))


def test_larger_mixed_and_redundant_checks_against_full_syndrome_oracle():
    rng = Random(10103)
    for n in (7, 9, 10):
        for probability in (0.2, 0.7):
            rows = tuple(sum((rng.random() < probability) << j for j in range(n)) for _ in range(5))
            _compare((*rows, rows[0] ^ rows[3], rows[4]), n, (1, 2, 3, 4, n))


@pytest.mark.parametrize("syndrome,radius,status", [(7, 5, "found"), (7, 1, "weight_limit"), (0, 0, "found")])
def test_exact_node_boundary_and_no_tentative_answer(syndrome, radius, status):
    # Syndrome 7 has two optima of weight two and feasible completions of weight three.
    for checks in _presentations((0b00011, 0b10100, 0b11000), 5):
        answer = BranchDecoder(checks, max_weight=radius).decode(syndrome)
        assert answer.status == status
        if syndrome == 7 and status == "found":
            assert answer.weight == 2 and answer.error in {0b10001, 0b10010}
        if syndrome == 0:
            assert (answer.error, answer.weight, answer.nodes) == (0, 0, 1)
        exact = BranchDecoder(checks, max_weight=radius, max_nodes=answer.nodes)
        assert exact.decode(syndrome) == answer
        exact.decode(1)
        assert exact.decode(syndrome) == answer
        for cap in range(answer.nodes):
            limited = BranchDecoder(checks, max_weight=radius, max_nodes=cap)
            stop = limited.decode(syndrome)
            assert stop.status == "budget_exhausted" and stop.nodes == cap and not stop.success
            assert stop.error is stop.weight is None and limited.decode(syndrome) == stop


def test_high_column_and_check_bits_with_disconnected_and_dependent_rows():
    rows = [0]*193
    for i, j in ((0, 64), (65, 128), (127, 519), (192, 768)):
        rows[i] = 1 << j
    rows[129] = rows[0] ^ rows[192]
    syndrome = (1 << 0) | (1 << 65) | (1 << 192)
    expected = (1 << 64) | (1 << 128) | (1 << 768)
    for checks in _presentations(tuple(rows), 769):
        decoder = BranchDecoder(checks, max_weight=4)
        answer = decoder.decode(syndrome)
        assert answer.success and (answer.weight, answer.error) == (3, expected)
        for bad in (syndrome ^ (1 << 129), syndrome ^ (1 << 191)):
            assert decoder.decode(bad).status == "weight_limit"
        assert BranchDecoder(checks, max_weight=2).decode(syndrome).status == "weight_limit"


def test_input_rejections_and_immutable_results():
    for checks in _presentations((3, 5), 3):
        for radius in (-1, 4, True, 1.5):
            with pytest.raises(ValueError):
                BranchDecoder(checks, max_weight=radius)
        for options in ({"max_variables": 2}, {"max_checks": 1}, {"max_edges": 3},
                        {"max_bits": 0}, {"max_nodes": -1}, {"max_nodes": True}):
            with pytest.raises(ValueError):
                BranchDecoder(checks, max_weight=2, **options)
        decoder = BranchDecoder(checks, max_weight=2)
        for syndrome in (-1, 4, False, 0.0):
            with pytest.raises(ValueError):
                decoder.decode(syndrome)
        result = decoder.decode(3)
        with pytest.raises(FrozenInstanceError):
            result.error = 0
