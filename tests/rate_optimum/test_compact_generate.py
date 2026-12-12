"""Standalone generation and physical validation of short order-63 logicals."""
from importlib import import_module
import json
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


@pytest.fixture
def generator(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return import_module("rate_optimum.compact_generate")


@pytest.mark.parametrize("s,t", [
    (0x1000A11, 0x404083),       # A right-only solution needs the second root.
    (0x40040080021, 0x800185),   # A weight-eight word needs the deeper pass.
    (0x800185, 0x800185),
])
def test_words_are_logical_on_literal_physical_rows(generator, s, t):
    p, q, nodes = generator.find_word(s, t)
    assert generator.find_word(s, t, max_nodes=nodes) == (p, q, nodes)
    with pytest.raises(generator.SearchLimitExceeded):
        generator.find_word(s, t, max_nodes=nodes - 1)
    physical = generator.common.code
    a = tuple(-i % 63 for i in generator.ring._sites(s))
    b = tuple(generator.ring._sites(t))
    hx, hz = physical.literal_checks(63, a, b)
    word = p | (q << 63)
    assert word.bit_count() in (2, 4, 6, 8)
    assert physical._syndrome(word, hx) == 0
    assert physical._reduce(word, physical._basis(hz))
    if s == 0x1000A11:
        assert not p and q & 1
    if s == 0x40040080021:
        assert word.bit_count() == 8


def test_rebuild_one_orbit_and_refuse_an_invalid_candidate(generator, monkeypatch):
    s, t = 0x40040080021, 0x800185
    orbit = {key for key, _ in generator.common.images(s, t)}
    assert min(orbit) == s | (t << 63)
    ring = generator.ring
    signatures = {seed: ring._gcd(ring.MODULUS, seed) for seed in (s, t)}

    def catalogue(masks):
        assert masks == [0x208040240209, 0x2040010200081]
        return orbit.copy(), signatures

    monkeypatch.setattr(generator.common, "residues", catalogue)
    stats = {}
    table = generator.generate(stats=stats)
    p, q, nodes = generator.find_word(s, t)
    assert stats["pairs"] == len(orbit) and stats["nodes"] == stats["peak_nodes"] == nodes
    assert table["operators"] == [list(ring._sites(p | (q << 63)))]
    with pytest.raises(generator.SearchLimitExceeded):
        generator.generate(max_nodes=nodes-1)
    monkeypatch.setattr(generator, "find_word", lambda *args, **kwargs: (1, 0, 1))
    with pytest.raises(ArithmeticError, match="candidate"):
        generator.generate()


def test_isolated_generation_has_no_dependency_on_the_original_search(tmp_path):
    cmd = [sys.executable, "-I", "-S", str(SCRIPTS / "rate_optimum" / "compact_generate.py")]
    result = subprocess.run(cmd, cwd=tmp_path, capture_output=True, text=True, check=True, timeout=120)
    table = json.loads(result.stdout)
    assert result.stdout == json.dumps(table, separators=(",", ":"), sort_keys=True) + "\n"
    assert table["schema"] == "qeclang.order63_compact.v1"
    assert table["common"] == ["0x208040240209", "0x2040010200081"]
    assert len(table["operators"]) == 239
    for sites in table["operators"]:
        assert len(sites) in (2, 4, 6, 8) and sites == sorted(set(sites))
        assert 0 <= sites[0] and sites[-1] < 126
    refused = subprocess.run([*cmd, "--max-nodes", "0"], cwd=tmp_path,
                             capture_output=True, text=True, timeout=30)
    assert refused.returncode == 2 and not refused.stdout
    assert json.loads(refused.stderr)["status"] == "budget_exhausted"


def test_exhausted_tree_is_distinct_from_an_exhausted_allowance(generator):
    code = generator.common.code
    s = sum(1 << (-j % 63) for j in code.A)
    t = sum(1 << j for j in code.B)
    with pytest.raises(ValueError, match="no closed word"):
        generator.find_word(s, t, max_nodes=1_000_000)
    for cap in (True, -1, 2**63):
        with pytest.raises(ValueError, match="max_nodes"):
            generator.find_word(s, t, max_nodes=cap)
    with pytest.raises(ValueError, match="weight five"):
        generator.find_word(0, t)
