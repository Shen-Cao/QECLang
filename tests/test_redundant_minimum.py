from copy import deepcopy
from dataclasses import replace
from itertools import combinations, product
import os
from pathlib import Path
import subprocess

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.decoding.minimum_certificate import (
    MinimumLimitExceeded, check_minimum_correction, make_minimum_correction,
)
from qeclang.decoding.redundant.certificate import (
    SCHEMA, check_redundant_minimum, compact_minimum, expand_checks,
)
from qeclang.interop.minimum import MinimumReplayLimits, render_minimum_literal, verify_minimum_literal


PROJ = Path(__file__).parents[1]/"formal"
GAP = BinaryMatrix((1, 11, 12), 4)


def _extension():
    # Both extra checks are violated. Only the first row gets a positive price.
    combinations = [[0, 1], [0, 2]]
    expanded, target = expand_checks(GAP, 1, combinations)
    original = make_minimum_correction(expanded, target, 3, [1, 0, 0, 1, 0])
    return combinations, original


def test_gap_and_detached_compaction():
    coefficients, proof = _extension()
    assert make_minimum_correction(GAP, 1, 3, [1, 0, 0]) is None
    result = compact_minimum(GAP, 1, coefficients, proof)
    assert result["combinations"] == [[0, 1]] and result["proof"]["prices"] == [1, 0, 0, 1]
    assert result["proof"]["syndrome"] == "0x9" and result["syndrome"] == "0x1"
    assert result["proof"]["weight"] == 2
    coefficients[0].clear()
    proof["prices"].clear()
    assert check_redundant_minimum(GAP, 1, result)
    assert render_minimum_literal(GAP, 1, result).count("Bits.nil") == 5
    with pytest.raises(MinimumLimitExceeded):
        render_minimum_literal(GAP, 1, result, limits=replace(MinimumReplayLimits(), max_indices=1))


def test_dropped_row_used_in_parity_is_expanded_before_renumbering():
    h = BinaryMatrix.identity(3)
    combinations = [[0, 1]]
    expanded, target = expand_checks(h, 1, combinations)
    proof = make_minimum_correction(expanded, target, 1, [0]*4, parity_rows=[2, 3])
    direct = compact_minimum(h, 1, combinations, proof)
    assert direct["parity_rows"] == [0, 1, 2]
    assert check_minimum_correction(h, 1, direct)
    assert check_redundant_minimum(h, 1, direct)


def test_valid_inner_proof_on_an_independent_equation_cannot_transfer():
    h = BinaryMatrix((1, 4), 3)
    assert h.matvec(1) == h.matvec(3) == 1
    forged = BinaryMatrix((1, 4, 2), 3)
    inner = make_minimum_correction(forged, 5, 3, [1, 0, 1])
    assert check_minimum_correction(forged, 5, inner)
    false = dict(schema=SCHEMA, source=presentation_fingerprint(h), syndrome="0x1",
                 combinations=[[0, 1]], proof=inner)
    with pytest.raises(ValueError):
        check_redundant_minimum(h, 1, false)
    with pytest.raises(ValueError):
        compact_minimum(h, 1, [[0, 1]], inner)


@pytest.mark.parametrize("change", [
    lambda r: r.update(extra=None), lambda r: r.update(source="9"*64),
    lambda r: r.update(syndrome="0x01"), lambda r: r.update(combinations=[[0, 2]]),
    lambda r: r["proof"].update(capacity=True), lambda r: r["proof"].update(prices=[2, 0, 0, 1]),
    lambda r: r.update(proof=deepcopy(r)), lambda r: r.update(schema="other"),
])
def test_reject_changed_or_nested_records(change):
    result = compact_minimum(GAP, 1, *_extension())
    change(result)
    with pytest.raises(ValueError):
        check_redundant_minimum(GAP, 1, result)


def test_noncompact_rows_and_derived_parity_are_rejected_on_import():
    coefficients, inner = _extension()
    untrimmed = dict(schema=SCHEMA, source=presentation_fingerprint(GAP), syndrome="0x1",
                     combinations=coefficients, proof=inner)
    with pytest.raises(ValueError, match="unused"):
        check_redundant_minimum(GAP, 1, untrimmed)
    h = BinaryMatrix.identity(4)
    extended, target = expand_checks(h, 3, [[0, 2]])
    proof = make_minimum_correction(extended, target, 3, [0, 0, 0, 0, 1], parity_rows=[1, 3, 4])
    result = compact_minimum(h, 3, [[0, 2]], proof)
    assert result["proof"]["parity_rows"] == [0, 1, 2, 3]
    assert check_redundant_minimum(h, 3, result)
    with pytest.raises(ValueError, match="parity"):
        check_redundant_minimum(h, 3, dict(result, proof=proof))


@pytest.mark.parametrize("coefficients", [
    [], [[0]], [[False, 1]], [[0, 3]], [[1, 0]], [[0, 0]], [[1, 2]],
    [[0, 1], [0, 1]], [[0, 2], [0, 1]], [(0, 1)], [[0, 1, 2, 3]],
])
def test_strict_derived_check_admission(coefficients):
    with pytest.raises(ValueError):
        expand_checks(GAP, 1, coefficients)


def test_reject_dependence_aliases_and_bound_all_coefficient_references():
    for rows in [(1, 1, 2), (1, 2, 3)]:
        with pytest.raises(ValueError, match="distinct"):
            expand_checks(BinaryMatrix(rows, 2), 1, [[0, 1]])
    for option, value in (("max_axis", 4), ("max_bits", 100), ("max_indices", 3)):
        with pytest.raises(MinimumLimitExceeded, match=option):
            expand_checks(GAP, 1, [[0, 1], [0, 2]], **{option: value})
    with pytest.raises(ValueError):
        expand_checks(GAP, True, [[0, 1]])


def test_syndrome_fibers_preserved_for_every_short_combination():
    for rows in product(range(8), repeat=3):
        h = BinaryMatrix(rows, 3)
        labels = [h.matvec(word) for word in range(8)]
        for indices in (*combinations(range(3), 2), (0, 1, 2)):
            word = 0
            for i in indices:
                word ^= rows[i]
            if not word or word in rows:
                continue
            for s in set(labels):
                if sum(s >> i & 1 for i in indices) % 2:
                    expanded, rhs = expand_checks(h, s, [list(indices)])
                    assert [expanded.matvec(e) == rhs for e in range(8)] == [v == s for v in labels]


@pytest.mark.skipif(os.getenv("QECLANG_TEST_LEAN") != "1", reason="optional Lean integration")
def test_kernel_transfers_only_the_claimed_row_combination(tmp_path):
    result = compact_minimum(GAP, 1, *_extension())
    checked = verify_minimum_literal(GAP, 1, result, project=PROJ)
    assert checked["minimum_weight"] == 2 and checked["checks"] == 3
    literal = render_minimum_literal(GAP, 1, result)
    assert "theorem optimal : IsMinimum (checks rows) target candidate" in literal
    forged = literal.replace("[[0, 1]]", "[[0, 2]]")
    assert literal != forged
    path = tmp_path/"WrongRows.lean"
    path.write_text(forged)
    bad = subprocess.run(["lake", "env", "lean", str(path)], cwd=PROJ, timeout=60,
                         capture_output=True, text=True)
    assert bad.returncode and "decide" in bad.stdout
