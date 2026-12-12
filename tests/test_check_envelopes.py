from importlib import import_module
import json
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture(scope="module")
def checker():
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(SCRIPTS))
        yield import_module("simplex_gap.check_envelopes")


@pytest.fixture(scope="module")
def replay(checker):
    return checker.verify()


def test_standalone_digest_matches_full_replay(replay, tmp_path):
    result = subprocess.run(
        [sys.executable, "-I", "-S", str(SCRIPTS / "simplex_gap/check_envelopes.py")],
        cwd=tmp_path, capture_output=True, text=True, check=True, timeout=30,
    )
    summary = json.loads(result.stdout)
    assert summary == {k: v for k, v in replay.items() if k not in ("decisions", "lower_switches")}
    assert summary["status"] == "verified"
    assert summary["decisions_sha256"] == (
        "b2ae68e13c25e6e480b1bc2ccc19eab4718e33360cb987f8ddbb57a3fe81c8c0"
    )
    assert summary["lower_pair_crossings"] == 824
    assert summary["lower_switch_counts"] == [3340, 750, 6]


def test_all_endpoints_reflections_and_switch_ties(replay):
    decisions, cuts = replay["decisions"], replay["lower_switches"]
    assert len(decisions) == len(cuts) == replay["syndromes"] == 4096
    assert replay["denominator"] == 2**64
    for s, row in enumerate(decisions):
        assert row["at_zero"] == ([0] if s == 0 else [])
        assert row["at_half"] == list(range(8))
        assert row["at_one"] == ([7] if s == 1170 else [])
        assert row["right"] == [sorted(7 ^ i for i in labels)
                                for labels in reversed(decisions[s ^ 1170]["left"])]
        assert len(cuts[s]) == len(row["left"])-1
        previous = 0
        for i, cut in enumerate(cuts[s]):
            assert previous < cut["lower"] < cut["upper"] < 2**63
            assert cut["upper"]-cut["lower"] == 1
            previous = cut["upper"]
            assert cut["ties"] == sorted(set(row["left"][i]) | set(row["left"][i+1]))
    assert [s for s, c in enumerate(cuts) if len(c) == 2] == [650, 657, 1161, 1188, 2196, 2210]
    assert decisions[650]["left"] == [[3], [4], [1, 5]]
    assert decisions[1560]["right"] == [[2, 6], [3], [4]]
    assert cuts[585][0]["ties"] == [1, 2, 3, 4, 5, 6]


def test_fixed_crossing_matches_independent_split(checker, replay):
    single = import_module("simplex_gap.check_crossing")
    hx, _, labels = checker._product()
    spectra = checker._spectra(labels + hx)
    assert [list(row) for row in spectra[8*85:8*86]] == single._spectra(hx, labels)
    assert replay["decisions"][85]["left"] == [[5], [0]]
    cut, = replay["lower_switches"][85]
    assert single.LOWER*2**64 < cut["lower"]*single.DENOMINATOR
    assert cut["upper"]*single.DENOMINATOR < single.UPPER*2**64


def test_reject_non_coset_logical_label(checker, monkeypatch, capsys):
    hx, hz, labels = checker._product()
    labels[0] = 1
    monkeypatch.setattr(checker, "_product", lambda: (hx, hz, labels))
    assert checker.main([]) == 2
    assert json.loads(capsys.readouterr().out) == dict(status="invalid", reason="wrong coset labels")


def test_reject_corrupted_complement_despite_preserved_totals(checker, monkeypatch):
    original = checker._spectra

    def swapped(rows):
        spectra = original(rows)
        spectra[0], spectra[1] = spectra[1], spectra[0]
        return spectra

    monkeypatch.setattr(checker, "_spectra", swapped)
    with pytest.raises(ArithmeticError, match="complement spectra"):
        checker.verify()


@pytest.mark.parametrize("delta", [(1, -2, 1), (0, 1), (0, 0), (-1, 1)])
def test_reject_invalid_orientations_and_sign_patterns(checker, delta):
    with pytest.raises(ArithmeticError, match="sign change"):
        checker._isolate(delta)


def test_require_strict_separate_brackets(checker):
    # A dyadic root would invalidate the strict endpoint check.
    with pytest.raises(ArithmeticError, match="strict dyadic"):
        checker._isolate((1, -2))
    # All three synthetic masses meet at p=1/5.
    fiber = [(a, b)+(0,)*28 for a, b in [(3, 0), (2, 4), (1, 8)]]
    coefficients = {row: checker._coefficients(row) for row in fiber}
    with pytest.raises(ArithmeticError, match="overlapping"):
        checker._lower(fiber, coefficients)


def test_original_masses_reject_misplaced_bracket(checker, monkeypatch):
    fiber = [(1,)+(0,)*29, (0, 4)+(0,)*28]
    monkeypatch.setattr(checker, "_isolate", lambda delta: (1, 2))
    with pytest.raises(ArithmeticError, match="incorrect pair bracket"):
        checker._lower(fiber, {row: checker._coefficients(row) for row in fiber})


def test_reject_wrong_probe_decision(checker):
    with pytest.raises(ArithmeticError, match="rational probe"):
        checker._probe([(1,)+(0,)*29, (0,)*29+(1,)], [[1]], [])
