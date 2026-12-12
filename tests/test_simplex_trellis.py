from itertools import product

import pytest

from qeclang.constructions import simplex_repetition
from qeclang.decoding.simplex import (
    admit_trellis, decode_simplex, decode_simplex_product, decode_simplex_trellis,
)
from qeclang.decoding.simplex import dispatch, trellis
from qeclang.decoding.walsh import WalshLimitExceeded


def test_tied_logical_labels_are_permuted_by_physical_basis_sites():
    for m in range(2, 7):
        size = 1 << m
        swaps = trellis._swaps(m, size-1)
        assert sorted(swaps) == [(1 << j)-1 for j in range(m)]
        for i, (q, low) in swaps.items():
            for label in range(size):
                word = 1 << label
                assert ((word & low) << q) | ((word >> q) & low) == 1 << (label ^ (i+1))


def test_reconstructed_witness_and_long_chain_count():
    b = 128
    syndrome = list(range(0, 2*b, 2))
    result = decode_simplex_trellis(3, syndrome, b)
    assert result["minimum_weight"] == b
    assert result["multiplicity"] > 2**128
    assert result["optimal_labels"] == [0, 2, 5, 7]
    assert result["label"] in result["optimal_labels"]
    code = simplex_repetition(3, b)
    word = sum(1 << i for i in result["correction"])
    assert word.bit_count() == b and code.hx.matvec(word) == sum(1 << j for j in syndrome)
    with pytest.raises(WalshLimitExceeded, match="max_count_bits"):
        decode_simplex_trellis(3, syndrome, b, max_count_bits=128)
    fallback = decode_simplex(3, syndrome, b, method="auto", max_count_bits=128)
    assert fallback.pop("trellis_status") == "budget_exhausted"
    assert "max_count_bits" in fallback.pop("trellis_reason")
    assert fallback == decode_simplex_product(3, syndrome, b)


def test_bounds_before_any_trellis_allocation(monkeypatch):
    costs = admit_trellis(4, 8)
    assert costs["states"] == 2048 and costs["work"] == 262144
    assert costs["payload_bits"] == 1401149
    monkeypatch.setattr(trellis, "_columns", lambda shape: pytest.fail("unadmitted trellis allocation"))
    for name, limit in (("max_sites", 197), ("max_states", 2048), ("max_work", 262144),
                        ("max_bits", costs["payload_bits"]), ("max_count_bits", 1)):
        with pytest.raises(WalshLimitExceeded, match=name):
            decode_simplex_trellis(4, [1, 3], 8, **{name: limit-1})
        with pytest.raises(ValueError):
            admit_trellis(4, 8, **{name: True})
    with pytest.raises(WalshLimitExceeded, match="max_states"):
        admit_trellis(18, 2)
    with pytest.raises(WalshLimitExceeded, match="max_sites"):
        admit_trellis(10**90)
    for args in ((True, 2), (4, False), (2, 1)):
        with pytest.raises(ValueError):
            admit_trellis(*args)


def test_auto_preserves_consumed_projection_work_and_rejects_contradictions(monkeypatch):
    before = decode_simplex_product(2, [0, 2], 3)
    cost = before["walsh_work"] + admit_trellis(2, 3)["work"]
    final = decode_simplex(2, [0, 2], 3, method="auto", max_work=cost)
    assert final["projection_work"] + final["work"] == cost
    assert final["multiplicity"] == 10 and final["logical_classes"] == 4
    failure = decode_simplex(2, [0, 2], 3, method="auto", max_work=cost-1)
    assert failure["trellis_status"] == "budget_exhausted" and failure["correction"] == before["correction"]
    monkeypatch.setattr(dispatch, "decode_simplex_trellis", lambda *a, **k: {"minimum_weight": 0})
    with pytest.raises(ArithmeticError, match="contradicts"):
        decode_simplex(2, [0, 2], 3, method="auto")


def test_projection_agreement_where_it_counts_the_whole_fiber():
    b = 8
    for level, labels in product((0, b-1), ([], [1, 2, 5], list(range(11)))):
        observed = [i*b+level for i in labels]
        exact = decode_simplex_trellis(4, observed, b)
        folded = decode_simplex(4, observed, b, method="auto")
        assert folded["trellis_status"] == "unneeded"
        assert folded["projected_labels"] == exact["optimal_labels"]
        for key in ("minimum_weight", "multiplicity", "logical_classes"):
            assert folded[key] == exact[key]
