import json
from pathlib import Path
from random import Random

import pytest

from qeclang.algebra import BinaryMatrix, SparseBinaryMatrix
from qeclang.algebra.binary import set_bits
from qeclang.analysis.certificates import LogicalWitness, verify_css_logical
from qeclang.cli import main
from qeclang.constructions.records import load
from qeclang.decoding import BranchDecoder, BranchDecodingLimitExceeded, CSSBPBranchDecoder
from qeclang.decoding.coverage_bound import coverage_pruning
from qeclang.decoding.simulation import _sample_depolarizing_error


MANIFEST = Path(__file__).parents[1]/"examples/constructions/cyclic_126_30_10.json"
SX, SZ = 0x25947d1070b02c66, 0x2b221c3f04cc08e1


def test_dual_pruning_never_removes_a_site_of_any_feasible_completion():
    rng = Random(6203)
    # Include heterogeneous columns and check degrees above the highest price tier.
    for m in (3, 6, 12, 33):
        for _ in range(48):
            checks = BinaryMatrix(tuple(rng.randrange(256) for _ in range(m)), 8)
            columns = tuple(checks.matvec(1 << i) for i in range(8))
            degree = max(map(int.bit_count, columns))
            forbidden = rng.randrange(256)
            residual = rng.randrange(256) & ~forbidden
            syndrome = checks.matvec(residual)
            if not syndrome:
                continue
            available = 255 ^ forbidden
            for count in (residual.bit_count(), residual.bit_count()+1):
                pruned = coverage_pruning(checks.rows, columns, list(set_bits(syndrome)), forbidden,
                                          degree, count, list(set_bits(available)))
                assert pruned is not None
                for word in range(256):
                    if not word & forbidden and word.bit_count() <= count and checks.matvec(word) == syndrome:
                        assert not word & pruned


def test_coverage_workspace_admission_precedes_packing(monkeypatch):
    sparse = SparseBinaryMatrix.from_packed(load(MANIFEST).lower().hz)
    decoder = BranchDecoder(sparse, max_weight=9, max_bits=22309, bound="coverage")
    assert decoder.payload_bits == 22309 and decoder.configuration["bound"] == "coverage"
    legacy = BranchDecoder(sparse, max_weight=9)
    assert legacy.payload_bits == 19726 and "bound" not in legacy.configuration
    assert BranchDecoder(sparse, max_weight=9, bound="packing").configuration == legacy.configuration
    monkeypatch.setattr(SparseBinaryMatrix, "to_packed", lambda *a, **k: pytest.fail("packed before admission"))
    with pytest.raises(BranchDecodingLimitExceeded, match="max_bits"):
        BranchDecoder(sparse, max_weight=9, max_bits=22308, bound="coverage")
    with pytest.raises(ValueError, match="bound"):
        BranchDecoder(sparse, max_weight=9, bound="unknown")


def test_order63_stalled_sector_at_seven_percent():
    code = load(MANIFEST).lower()
    rng = Random(4021033)
    for _ in range(9):
        x, z = _sample_depolarizing_error(rng, code.n, .07)
    assert code.hx.matvec(z) == SX and code.hz.matvec(x) == SZ
    options = dict(max_iterations=30, max_weight=9, max_nodes=1024)
    prior = 2*.07/3
    original = CSSBPBranchDecoder(code, prior, prior, **options).decode(SX, SZ)
    revised = CSSBPBranchDecoder(code, prior, prior, bound="coverage", **options).decode(SX, SZ)
    assert original.x.baseline == revised.x.baseline and original.z == revised.z
    assert original.x.search.status == "budget_exhausted" and original.z.search is None
    assert verify_css_logical(code, LogicalWitness("x", x ^ original.x.error, 0x8b2b7f5bb20bb, 20))
    uncapped = BranchDecoder(code.hz, max_weight=9).decode(SZ)
    assert (uncapped.error, uncapped.nodes) == (x, 6180)
    assert revised.x.replaced and revised.x.search.nodes == 660
    assert (revised.x.error, revised.z.error) == (x, z)


def test_coverage_cli_keeps_packing_as_the_default(capsys):
    args = ["decode-syndrome", str(MANIFEST), "--sx", hex(SX), "--sz", hex(SZ),
            "--max-weight", "9", "--max-nodes", "1024"]
    assert main(args) == 2
    baseline = json.loads(capsys.readouterr().out)
    assert baseline["x"]["status"] == "budget_exhausted"
    assert main([*args, "--bound", "coverage"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["configuration"]["x"]["bound"] == "coverage"
    assert result["x"]["weight"] == 9 and result["z"]["weight"] == 8
    assert result["correction"]["weight"] == 12 and result["logical_success"] is None
