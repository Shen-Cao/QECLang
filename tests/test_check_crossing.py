from importlib import import_module
import json
from pathlib import Path
import subprocess
import sys

import pytest

from qeclang.constructions import simplex_repetition


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture
def checker(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return import_module("simplex_gap.check_crossing")


@pytest.fixture(scope="module")
def replay(tmp_path_factory):
    result = subprocess.run(
        [sys.executable, "-I", "-S", str(SCRIPTS / "simplex_gap/check_crossing.py")],
        cwd=tmp_path_factory.mktemp("isolated"), capture_output=True, text=True, check=True,
        timeout=30,
    )
    return json.loads(result.stdout)


def test_isolated_physical_replay_matches_stabilizer_enumeration(checker, replay):
    hx, hz, labels = checker._product()
    code = simplex_repetition(3, 3).to_packed()
    assert tuple(hx) == code.hx.rows and tuple(hz) == code.hz.rows
    assert labels == [7, 7 << 3, 7 << 9]
    oracle = import_module("simplex_gap.posterior_oracle").posterior_oracle
    expected = oracle(3, [0, 2, 4, 6], 3, numerator=1, denominator=4)
    assert replay["status"] == "verified"
    assert replay["words"] == 131072 and replay["spectra"] == expected["spectra"]
    assert replay["masses_at_quarter"] == expected["masses"]
    assert replay["class_minima"] == expected["class_minima"]
    assert replay["lower"] == [1727181697681765, 10**16]
    assert replay["upper"] == [1727181697681766, 10**16]
    checks = replay["checks"]
    assert checks["minimum_labels"] == checks["map_below"] == [5]
    assert checks["map_at_crossing"] == [0, 5]
    assert checks["map_at_quarter"] == checks["map_above"] == [0]
    assert checks["at_zero"] == "impossible_observation"
    assert checks["map_at_half"] == list(range(8))


def test_cleared_mass_differences_as_polynomial_identities(checker, replay):
    # Equality at 30 distinct x determines a polynomial of degree at most 29.
    rows = replay["spectra"]
    for i in range(1, 8):
        coeff = checker._difference(rows[0], rows[i])
        assert len(coeff) == 30
        if i == 5:
            assert coeff == replay["checks"]["crossing_coefficients"]
        for x in range(30):
            values = checker._masses(rows, x, 1 + 2*x)
            assert sum(c*x**k for k, c in enumerate(coeff)) == values[0] - values[i]


@pytest.mark.parametrize("error", ["rank", "coset"])
def test_reject_wrong_physical_labels(checker, monkeypatch, error):
    hx, hz, labels = checker._product()
    labels[0] = labels[1] if error == "rank" else 1
    monkeypatch.setattr(checker, "_product", lambda: (hx, hz, labels))
    with pytest.raises(ArithmeticError, match=error):
        checker.verify()


@pytest.mark.parametrize("error", ["incomplete", "at zero", "dominance", "crossing signs"])
def test_reject_corrupted_spectra(checker, monkeypatch, replay, error):
    rows = [row[:] for row in replay["spectra"]]
    if error == "incomplete":
        rows[0][4] -= 1
    elif error == "at zero":
        rows[0][4] -= 1
        rows[0][0] += 1
    elif error == "dominance":
        rows[1] = rows[0]
    else:
        rows[5] = rows[0]
    monkeypatch.setattr(checker, "_spectra", lambda *_: rows)
    with pytest.raises(ArithmeticError, match=error):
        checker.verify()


@pytest.mark.parametrize("shift", [-1, 1])
def test_reject_brackets_entirely_on_one_side(checker, monkeypatch, replay, capsys, shift):
    monkeypatch.setattr(checker, "_spectra", lambda *_: replay["spectra"])
    monkeypatch.setattr(checker, "LOWER", checker.LOWER + shift)
    monkeypatch.setattr(checker, "UPPER", checker.UPPER + shift)
    assert checker.main([]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "invalid" and "bracket" in result["reason"]
