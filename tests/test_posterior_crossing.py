from fractions import Fraction
from importlib import import_module
from itertools import product
from math import comb
from pathlib import Path
from random import Random

import pytest

from qeclang.analysis import posterior_crossing as crossing
from qeclang.decoding.simplex import simplex_spectra
from qeclang.decoding.walsh import WalshLimitExceeded


def _winners(rows, p):
    values = [sum(c*p**i*(1-p)**(len(row)-1-i) for i, c in enumerate(row)) for row in rows]
    return [i for i, v in enumerate(values) if v == max(values)] if max(values) else []


def test_exact_crossing_and_boundaries_with_identical_rows():
    spectra = [[1, 0, 3], [0, 4, 0], [1, 0, 3], [0, 4, 0], [0, 1, 0]]
    report = crossing.analyze_crossing(spectra)
    assert report["status"] == "single_crossing"
    assert report["at_zero"] == report["lower_labels"] == [0, 2]
    assert report["upper_labels"] == [1, 3]
    assert report["at_half"] == [0, 1, 2, 3]
    cut = report["crossing"]
    assert cut["exact_dyadic"] and cut["upper"] == cut["lower"] == [1, 4]
    assert cut["at_crossing"] == _winners(spectra, Fraction(1, 4))


def test_permanent_tie_is_distinct_from_endpoint_ties():
    rows = [[0, 1, 1], [0, 0, 2], [0, 1, 1]]
    report = crossing.analyze_crossing(rows)
    assert report["at_zero"] == [] and report["at_half"] == [0, 1, 2]
    assert report["lower_labels"] == report["upper_labels"] == [0, 2]
    assert report["status"] == "constant" and report["crossing"] is None


def test_multiple_changes_leave_open_result():
    for rows in ([[1, 0, 12], [0, 7, 0]], simplex_spectra(3, [1, 3, 7, 9], 3)["spectra"]):
        report = crossing.analyze_crossing(rows)
        assert report["status"] == "unresolved"
        assert report["lower_labels"] is report["upper_labels"] is report["crossing"] is None
    assert [_winners(rows, p) for p in [Fraction(1, 10), Fraction(1, 4), Fraction(4, 9)]] == [[3], [4], [1, 5]]


def test_exact_transform_and_all_certified_regions_against_direct_masses():
    rng = Random(15292)
    counts = set()
    for degree, labels in product(range(7), range(1, 5)):
        for _ in range(12):
            rows = [[rng.randrange(8) for _ in range(degree+1)] for _ in range(labels)]
            for row in rows:
                row[-1] += 1
                assert crossing._transform(row) == tuple(
                    sum(row[i]*comb(degree-i, j-i) for i in range(j+1)) for j in range(degree+1))
            report = crossing.analyze_crossing(rows, precision=17)
            counts.add(report["status"])
            if report["status"] == "unresolved":
                continue
            cut = report["crossing"]
            if cut:
                low, high = Fraction(*cut["lower"]), Fraction(*cut["upper"])
                assert 0 <= low <= high <= Fraction(1, 2) and high-low <= Fraction(1, 2**17)
                if low == high:
                    assert _winners(rows, low) == cut["at_crossing"]
                else:
                    if low:
                        assert _winners(rows, low) == report["lower_labels"]
                    if high < Fraction(1, 2):
                        assert _winners(rows, high) == report["upper_labels"]
            for i in range(1, 7):
                p = Fraction(i, 14)
                if not cut or p < low:
                    assert _winners(rows, p) == report["lower_labels"]
                elif p > high:
                    assert _winners(rows, p) == report["upper_labels"]
    assert counts == {"constant", "single_crossing", "unresolved"}


@pytest.mark.parametrize("bad", [[], [None], [[]], [[0]], [[True]], [[1, 2], [1]], [[1 << 4096]], [[-1]], [[.2]]])
def test_reject_invalid_spectrum_shapes_and_values(bad):
    with pytest.raises(ValueError):
        crossing.analyze_crossing(bad)


def test_actual_crossing_and_budget_controls(monkeypatch):
    spectra = simplex_spectra(3, [0, 2, 4, 6], 3)["spectra"]
    report = crossing.analyze_crossing(spectra)
    cut = report["crossing"]
    assert cut["last_negative"] == 8
    assert Fraction(1727181697681765, 10**16) < Fraction(*cut["lower"])
    assert Fraction(*cut["upper"]) < Fraction(1727181697681766, 10**16)
    assert crossing.analyze_crossing(spectra, max_work=report["work"], max_bits=report["payload_bits"]) == report
    monkeypatch.setattr(crossing, "_frontier", lambda rows: pytest.fail("admission bypassed"))
    with pytest.raises(WalshLimitExceeded, match="max_bits"):
        crossing.analyze_crossing(spectra, max_bits=report["payload_bits"]-1)
    with pytest.raises(WalshLimitExceeded, match="max_work"):
        crossing.analyze_crossing(spectra, max_work=report["work"]-1)
    for value in (True, -1, 0, 257):
        with pytest.raises(ValueError):
            crossing.analyze_crossing(spectra, precision=value)


def test_independent_convolution_census_and_modified_coefficient(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"scripts"))
    study = import_module("simplex_gap.crossing_benchmark")
    result = study.census(3, 2)
    assert result["counts"] == {"constant": 256}
    assert all(probe["compared"] == 256 and not probe["strict_reversals"] for probe in result["probes"].values())
    original = study.simplex_spectra

    def changed(*args):
        data = original(*args)
        data["spectra"][0][0] += 1
        return data

    monkeypatch.setattr(study, "simplex_spectra", changed)
    with pytest.raises(ArithmeticError, match="coefficient mismatch"):
        study.census(3, 2)
