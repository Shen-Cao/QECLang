from itertools import product
from pathlib import Path

import pytest

from qeclang.algebra import BinaryMatrix, SparseBinaryMatrix
from qeclang.constructions.records import load
from qeclang.decoding import BranchDecoder, BranchDecodingLimitExceeded


def test_sparse_admission_precedes_allocation(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("matrix lowered before admission")

    checks = SparseBinaryMatrix(((0, 2), (1,)), 3)
    payload = 2*2*3 + (2+1)*(2*3 + 2 + 2*2)
    decoder = BranchDecoder(checks, max_weight=2, max_bits=payload)
    assert decoder.configuration["payload_bits"] == payload
    assert decoder.decode(3).weight == 2
    monkeypatch.setattr(SparseBinaryMatrix, "to_packed", forbidden)
    for field, cap in (("max_checks", 1), ("max_edges", 2), ("max_variables", 2),
                       ("max_bits", payload-1)):
        with pytest.raises(BranchDecodingLimitExceeded, match=field):
            BranchDecoder(checks, max_weight=2, **{field: cap})
    with pytest.raises(BranchDecodingLimitExceeded, match="max_variables"):
        BranchDecoder(SparseBinaryMatrix(((),), 10**30), max_weight=1)


def test_no_search_recursion_and_zero_degree_refusal():
    width = 1060
    code = BinaryMatrix.identity(width)
    result = BranchDecoder(code, max_weight=width, max_nodes=width+1).decode((1 << width)-1)
    assert result.weight == width and result.nodes == width+1
    empty = BranchDecoder(BinaryMatrix.zeros(2, width), max_weight=width, max_nodes=1)
    assert empty.decode(1).status == "weight_limit"
    assert empty.decode(0).error == 0


def test_six_flip_example_requires_a_completed_pass():
    path = Path(__file__).parents[1]/"examples/constructions/cyclic_126_30_10.json"
    code = load(path).lower()
    sx = 0x12047144800a0ae8
    z = 0x500480000000000000000c000000000
    assert code.hx.matvec(z) == sx
    assert BranchDecoder(code.hx, max_weight=5).decode(sx).status == "weight_limit"
    solution = BranchDecoder(code.hx, max_weight=6).decode(sx)
    assert solution.error == z and solution.weight == 6
    for cap in (0, 1, solution.nodes-1):
        result = BranchDecoder(code.hx, max_weight=6, max_nodes=cap).decode(sx)
        assert result.status == "budget_exhausted" and result.nodes == cap and result.error is None


def test_conditioned_minima_for_every_hard_prior_and_syndrome():
    checks = BinaryMatrix((0b10011, 0b10101, 0b11001), 5)
    for pins in product((0, 1, None), repeat=checks.ncols):
        mask = sum(1 << i for i, p in enumerate(pins) if p is not None)
        value = sum(1 << i for i, p in enumerate(pins) if p == 1)
        for radius in (0, 3, 5):
            decoder = BranchDecoder(checks, max_weight=radius)
            for syndrome in range(8):
                candidates = [e for e in range(32) if e & mask == value and e.bit_count() <= radius
                              and checks.matvec(e) == syndrome]
                result = decoder.decode(syndrome, fixed_mask=mask, fixed_value=value)
                if not candidates:
                    assert result.status == "weight_limit"
                else:
                    assert result.error in candidates and result.weight == min(map(int.bit_count, candidates))


@pytest.mark.parametrize("mask,value", [(3, 4), (-1, 0), (32, 0), (3, True)])
def test_invalid_pins_fail_even_without_nodes(mask, value):
    decoder = BranchDecoder(BinaryMatrix.identity(5), max_weight=4, max_nodes=0)
    with pytest.raises(ValueError):
        decoder.decode(1, fixed_mask=mask, fixed_value=value)
