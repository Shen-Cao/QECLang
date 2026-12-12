from itertools import product

import pytest

from qeclang.algebra import BinaryMatrix, SparseBinaryMatrix
from qeclang.decoding.walsh import (
    WalshLimitExceeded, admit_walsh, affine_weights, decode_affine_syndrome, walsh_work,
)


def test_numeric_label_order_matches_explicit_binary_dot_products():
    for d, n in product(range(4), repeat=2):
        costs = [0, 3, 7][:n]
        for signatures in product(range(1 << d), repeat=n):
            for offset in product((0, 1), repeat=n):
                expected = []
                for label in range(1 << d):
                    total = 0
                    for i, column in enumerate(signatures):
                        dot = sum((column >> j) & (label >> j) & 1 for j in range(d))
                        total += costs[i]*((dot+offset[i]) % 2)
                    expected.append(total)
                assert affine_weights(offset, signatures, d, costs=costs) == tuple(expected)


def test_signs_repeated_labels_and_exact_large_costs():
    c = 2**63-1
    assert affine_weights([0, 1, 1], [1, 1, 0], 2, costs=[c, c, c]) == (2*c,)*4
    data = bytearray([1, 0, 1])
    assert affine_weights(data, range(1, 4), 2) == (2, 0, 2, 2)
    assert data == bytearray([1, 0, 1])
    assert affine_weights([], [], 4) == (0,)*16
    assert affine_weights([1, 0, 1], [0, 0, 0], 0) == (2,)


def _check_fibers(rows, n, costs):
    fibers = {}
    for bits in product((0, 1), repeat=n):
        word = sum(bit << j for j, bit in enumerate(bits))
        syndrome = sum(((word & row).bit_count() % 2) << i for i, row in enumerate(rows))
        cost = sum(bits) if costs is None else sum(c*b for c, b in zip(costs, bits))
        fibers.setdefault(syndrome, {})[word] = cost
    matrix = BinaryMatrix(rows, n)
    for syndrome in range(1 << len(rows)):
        answer = decode_affine_syndrome(matrix, syndrome, costs=costs)
        assert 1 << answer["dimension"] == len(fibers[0])
        if syndrome not in fibers:
            assert answer["status"] == "inconsistent" and answer["multiplicity"] == 0
            assert answer["correction"] is answer["minimum_cost"] is None and answer["states"] == 0
            continue
        words = fibers[syndrome]
        minimum = min(words.values())
        assert answer["status"] == "exact" and answer["states"] == len(words)
        assert answer["minimum_cost"] == minimum == words[answer["correction"]]
        assert answer["multiplicity"] == sum(v == minimum for v in words.values())


def test_every_three_by_three_or_smaller_system_against_full_fibers():
    for m, n in product(range(4), repeat=2):
        for rows in product(range(1 << n), repeat=m):
            for costs in (None, [0]*n, [4, 1, 0][:n]):
                _check_fibers(rows, n, costs)


def test_weighted_choice_can_have_more_nonzero_sites_and_uses_one_solve(monkeypatch):
    matrix = BinaryMatrix((3, 5), 3)
    original = BinaryMatrix.solve
    calls = []

    def solve(checks, syndrome):
        calls.append(syndrome)
        return original(checks, syndrome)

    monkeypatch.setattr(BinaryMatrix, "solve", solve)
    selected = decode_affine_syndrome(matrix, 3, costs=[7, 1, 1])
    assert calls == [3]
    assert selected["correction"] == 6 and selected["minimum_cost"] == 2
    assert decode_affine_syndrome(matrix, 3)["correction"] == 1
    assert decode_affine_syndrome(matrix, 3, costs=[0]*3)["multiplicity"] == 2


def test_cost_and_state_caps_admit_the_boundary_before_any_exponential_shift(monkeypatch):
    assert walsh_work(3, 2) == 22
    assert admit_walsh(3, 2, max_variables=3, max_states=4, max_work=22) == 4
    for cap in ({"max_variables": 2}, {"max_states": 3}, {"max_work": 21}):
        with pytest.raises(WalshLimitExceeded):
            affine_weights([1, 1, 1], [1, 2, 3], 2, **cap)
    with pytest.raises(WalshLimitExceeded):
        walsh_work(0, 1 << 80)
    with pytest.raises(WalshLimitExceeded):
        affine_weights([], [], 1 << 80)
    with pytest.raises(WalshLimitExceeded):
        affine_weights([], range(1 << 100), 2)

    def forbidden(*args):
        raise AssertionError("constructed an unadmitted kernel")

    monkeypatch.setattr(BinaryMatrix, "nullspace", forbidden)
    with pytest.raises(WalshLimitExceeded, match="max_states"):
        decode_affine_syndrome(BinaryMatrix((), 4096), 0)
    with pytest.raises(WalshLimitExceeded, match="max_axis"):
        decode_affine_syndrome(BinaryMatrix((), 1 << 80), 0)
    assert decode_affine_syndrome(BinaryMatrix((1, 1), 20), 1, max_states=0)["status"] == "inconsistent"


def test_linear_payload_and_total_work_are_separate_from_state_ceiling():
    checks = BinaryMatrix((9,), 4)
    result = decode_affine_syndrome(checks, 1)
    tight = dict(max_work=result["work"], max_axis=4, max_states=8, max_bits=result["payload_bits"])
    assert decode_affine_syndrome(checks, 1, **tight) == result
    for key, value in tight.items():
        with pytest.raises(WalshLimitExceeded):
            decode_affine_syndrome(checks, 1, **{key: value-1})


@pytest.mark.parametrize("offset,signatures,d,costs", [
    ([True], [1], 1, None), ([2], [1], 1, None), ([1], [True], 1, None), ([0], [-1], 1, None),
    ([1], [2], 1, None), ([1], [], 0, None), ([0], [0], False, None), ([0], [0], -1, None),
    ([1], [0], 2, [True]), ([0], [0], 0, [1.0]), ([1], [0], 1, [-1]),
    ([0], [0], 2, [2**63]), ([1], [0], 2, []), (b"\0", [1], 1, None),
])
def test_invalid_affine_data(offset, signatures, d, costs):
    with pytest.raises(ValueError):
        affine_weights(offset, signatures, d, costs=costs)


def test_invalid_binary_queries_do_not_become_inconsistency_results():
    matrix = BinaryMatrix((1, 1), 1)
    for bad in (True, -1, 4):
        with pytest.raises(ValueError):
            decode_affine_syndrome(matrix, bad)
    for costs in ([0, 1], [-1], [0.5]):
        with pytest.raises(ValueError):
            decode_affine_syndrome(matrix, 1, costs=costs)
    with pytest.raises(TypeError):
        decode_affine_syndrome(SparseBinaryMatrix.from_packed(matrix), 0)
