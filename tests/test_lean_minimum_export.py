from dataclasses import replace
import os
from pathlib import Path
import subprocess

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.decoding.minimum_certificate import MinimumLimitExceeded, make_minimum_correction
from qeclang.interop.minimum import MinimumReplayLimits, render_minimum_literal, verify_minimum_literal


PROJECT = Path(__file__).parents[1]/"formal"
LEAN = pytest.mark.skipif(os.getenv("QECLANG_TEST_LEAN") != "1", reason="optional Lean integration")


def _fixture():
    checks = BinaryMatrix((1, 2, 1, 0), 2)
    proof = make_minimum_correction(checks, 2, 2, [0, 0, 0, 0], parity_rows=[1, 2])
    assert proof is not None
    return checks, 2, proof


def test_preserves_redundant_and_zero_price_rows_and_explicit_syndrome():
    literal = render_minimum_literal(*_fixture())
    assert "def rows : Demands 2" in literal
    assert literal.count("Bits.nil") == 5
    assert "target : List Bool := [false, true, false, false]" in literal
    assert "some [1, 2]" in literal
    assert "candidate : Bits 2 := (Bits.cons false (Bits.cons true Bits.nil))" in literal
    assert "weight candidate = 1" in literal and "1 ≤ weight other" in literal
    assert "native_decide" not in literal


def test_preflight_limits_and_invalid_price_records_fail_before_compilation():
    checks, s, proof = _fixture()

    def forbidden(*args, **kwargs):
        pytest.fail("called a compiler before admission")

    for field in ("max_axis", "max_bits", "max_work", "max_source_bytes"):
        limits = replace(MinimumReplayLimits(), **{field: 0})
        with pytest.raises(MinimumLimitExceeded, match=field):
            verify_minimum_literal(checks, s, proof, limits=limits, project=PROJECT, runner=forbidden)
    for mutation in ({"prices": [0, True, 0, 0]}, {"parity_rows": [0, 2]}, {"weight": 0},
                     {"capacity": "1\n#eval 1"}, {"correction": "0x1"}):
        with pytest.raises(ValueError):
            verify_minimum_literal(checks, s, {**proof, **mutation}, project=PROJECT, runner=forbidden)


@LEAN
@pytest.mark.parametrize("shape", ["empty", "zero_rows", "parity", "direct", "full"])
def test_kernel_verifies_explicit_minimum(shape):
    if shape == "parity":
        checks, s, proof = _fixture()
    else:
        checks, s = {"empty": (BinaryMatrix.zeros(0, 0), 0),
                     "zero_rows": (BinaryMatrix.zeros(0, 2), 0),
                     "full": (BinaryMatrix.identity(3), 7),
                     "direct": (BinaryMatrix.identity(3), 5)}[shape]
        prices = [(s >> i) & 1 for i in range(checks.nrows)]
        proof = make_minimum_correction(checks, s, s, prices)
    result = verify_minimum_literal(checks, s, proof, project=PROJECT)
    assert result["status"] == "lean_literal_verified" and result["minimum_weight"] == proof["weight"]


@LEAN
def test_kernel_rejects_a_relabelled_syndrome_and_a_false_parity_witness(tmp_path):
    text = render_minimum_literal(*_fixture())
    for before, after in (("[false, true, false, false]", "[true, false, false, false]"),
                          ("some [1, 2]", "some [0, 2]")):
        assert before in text
        path = tmp_path/"Altered.lean"
        path.write_text(text.replace(before, after))
        result = subprocess.run(["lake", "env", "lean", str(path)], cwd=PROJECT, text=True,
                                capture_output=True, check=False, timeout=60)
        assert result.returncode != 0 and "decide" in result.stdout
