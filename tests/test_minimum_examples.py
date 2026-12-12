from pathlib import Path

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.constructions.records import load
from qeclang.decoding import BranchDecoder
from qeclang.decoding.minimum_certificate import check_minimum_correction, make_minimum_correction
from qeclang.decoding.minimum_prices import propose_minimum_correction


@pytest.mark.parametrize("component,syndrome,expected", [
    ("x", 0x2b221c3f04cc08e1, 9),
    ("z", 0x25947d1070b02c66, 8),
    ("z", 0x12047144800a0ae8, 6),
])
def test_independent_certification_of_126_site_binary_search(component, syndrome, expected):
    code = load(Path(__file__).parents[1]/"examples/constructions/cyclic_126_30_10.json").lower()
    checks = code.hz if component == "x" else code.hx
    answer = BranchDecoder(checks, bound="coverage", max_weight=9, max_nodes=1024).decode(syndrome)
    assert answer.status == "found" and answer.weight == expected
    proof = propose_minimum_correction(checks, syndrome, answer.error, max_iterations=0)
    if component == "x":
        assert proof is None
        pytest.importorskip("scipy.optimize")
        proof = propose_minimum_correction(checks, syndrome, answer.error)
    assert check_minimum_correction(checks, syndrome, proof)
    assert proof["parity_rows"] == list(range(63))
    assert make_minimum_correction(checks, syndrome, answer.error, proof["prices"]) is None


def test_true_minimum_can_be_inconclusive_for_every_original_price_choice():
    # Only row zero is violated. Its price cannot exceed the load at site
    # zero. The last three columns sum to zero, ruling out a parity witness.
    checks = BinaryMatrix((1, 11, 12), 4)
    result = BranchDecoder(checks, max_weight=4).decode(1)
    assert result.weight == 2 and result.error == 3
    assert checks.matvec(14) == 0
    assert propose_minimum_correction(checks, 1, result.error) is None
