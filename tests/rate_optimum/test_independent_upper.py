"""Adversarial checks on the standalone fixed-order upper-bound audit."""
from collections import Counter
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path

import pytest


@pytest.fixture
def audit(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    return import_module("rate_optimum.independent_upper")


def test_direct_gcd_matches_ordinary_polynomial_division(audit):
    for left in range(1, 64, 2):
        for right in range(64):
            a, b = left, right
            while b:
                a, b = b, audit._rem(a, b)
            assert audit._gcd(left, right) == a


def test_census_recomputes_actual_remaining_pairs_without_input_counts(audit):
    words = ["0x2040010200081", "0x1001201041249", "0x208040240209"]
    fake_screen = dict(remaining_pairs=0, maximum=1,
                       groups=[dict(bound=dict(word=w, upper_bound=1), maps=[]) for w in words])
    result = audit.verify_data(fake_screen, [])
    assert result["status"] == "incomplete" and result["upper_bound"] is result["upper_bound_k28"] is None
    assert (result["eligible_anchored_pairs"], result["eligible_pairs"]) == (788000, 125102880)
    assert (result["common_anchored_pairs"], result["unchecked_anchored_pairs"]) == (737075, 50925)
    assert result["populations"][0] == dict(k=28, anchored=700200, unrestricted=111163752,
                                             upper_bound=None)


def test_rotation_images_checked_directly_and_stabilizer_refused(audit):
    s = sum(1 << i for i in (0, 1, 6, 28, 30))
    t = sum(1 << i for i in (0, 3, 15, 23, 50))
    p, q = 0x700000821, 0x204042000000
    assert p | (q << 63) == 0x1020210000000000000700000821
    # A nontrivial simultaneous unit, with independent recentering choices.
    x = sum(1 << ((5 * (i - 6)) % 63) for i in (0, 1, 6, 28, 30))
    y = sum(1 << ((5 * (i - 50)) % 63) for i in (0, 3, 15, 23, 50))
    signatures = {word: audit._gcd(audit.MODULUS, word) for word in (s, t, x, y)}
    pending = {s | (t << 63), x | (y << 63)}
    for a, b in ((t, s), (p ^ 1, q), (0, 0)):
        with pytest.raises(ValueError, match="closure, nonmembership or weight"):
            audit._cover(s, t, a, b, pending.copy(), signatures, Counter())
    weights = Counter()
    audit._cover(s, t, p, q, pending, signatures, weights)
    assert not pending and weights == {30: 10}


def test_bounded_file_input_and_canonical_word_controls(tmp_path, audit, monkeypatch):
    # Restrict the fixture to five actual supports with common gcd 0x4081.
    seeds = [0x80000004083, 0x800400083, 0x100000000400083, 0x80800000083, 0x100080000000083]
    assert all(audit._gcd(audit.MODULUS, s) == 0x4081 for s in seeds)
    monkeypatch.setattr(audit, "_catalog", lambda: {0x4081: seeds})
    screen = {"groups": [{"bound": {"word": "0x2040010200081"}}]}
    path = tmp_path / "optimum.json"
    path.write_text(json.dumps(dict(screen=screen, evidence=[])))
    result = audit.verify(path)
    assert result["status"] == "verified" and result["upper_bound"] == result["upper_bound_k28"] == 6
    assert result["sha256"] == {"optimum.json": sha256(path.read_bytes()).hexdigest()}
    (tmp_path / "screen.json").write_text(json.dumps(screen))
    assert audit.verify(tmp_path)["status"] == "verified"
    screen["groups"][0]["bound"]["word"] = "0x1"
    assert audit.verify_data(screen, [])["unchecked_anchored_pairs"] == 25
    for bad in ("0x0", "0x01", "0x8000000000000000", True):
        screen["groups"][0]["bound"]["word"] = bad
        with pytest.raises(ValueError):
            audit.verify_data(screen, [])
    path.write_text('{"screen": {}, "screen": {}}')
    with pytest.raises(ValueError, match="duplicate JSON"):
        audit.verify(path)
    monkeypatch.setattr(audit, "MAX_BYTES", 1)
    with pytest.raises(ValueError, match="byte limit"):
        audit.verify(tmp_path)


def test_seed_decoding_respects_the_syndrome_convention(audit):
    def block(sites):
        return {"entries": [[[[i] for i in sites]]]}

    s = audit._seed(block([0, 33, 35, 57, 62]), -1)
    assert list(audit._sites(s)) == [0, 1, 6, 28, 30]
    assert audit._witness(s, s, None) == (1, 1)
    assert audit._witness(s, audit._product(s, s), None) == (s, 1)
    for bad in ([0, 1, 2, 3, True], [0, 1, 2, 3, 63], [0, 1, 2, 3, 3], [1, 2, 3, 4, 5]):
        with pytest.raises(ValueError):
            audit._seed(block(bad), -1)
