from fractions import Fraction
from random import Random

import pytest

from qeclang.analysis.posterior_envelope import analyze_envelope, envelope_decision
from qeclang.decoding.simplex import simplex_spectra
from qeclang.decoding.walsh import WalshLimitExceeded


def _direct(spectra, a, d):
    scores = [sum(c*a**i*(d-a)**(len(row)-1-i) for i, c in enumerate(row)) for row in spectra]
    return [i for i, x in enumerate(scores) if x == max(scores)] if max(scores) else []


def test_two_changes_and_a_losing_pair_intersection():
    data = simplex_spectra(3, [1, 3, 7, 9], 3)["spectra"]
    result = analyze_envelope(data)
    left = result["left"]
    assert result["status"] == "complete" and left["pair_count"] == 3
    assert left["regions"] == [[3], [4], [1, 5]]
    assert [c["at_crossing"] for c in left["switches"]] == [[3, 4], [1, 4, 5]]
    assert result["right"]["regions"] == [[7]]
    for cut in left["switches"]:
        low, high = (Fraction(*cut[k]) for k in ("lower", "upper"))
        assert 0 < high-low <= Fraction(1, 2**64)
    assert [envelope_decision(result, i, 10) for i in range(11)] == [
        _direct(data, i, 10) for i in range(11)]
    short = analyze_envelope(data, precision=1)
    assert short["status"] == "unresolved" and short["left"]["regions"] == []
    assert envelope_decision(short, 1, 4) is None
    assert envelope_decision(short, 3, 4) == [7]


def test_exact_dyadic_switch_and_permanent_ties_on_each_half():
    data = [[1, 0, 3], [0, 4, 0], [1, 0, 3]]
    for table, a in ((data, 1), ([row[::-1] for row in data], 3)):
        result = analyze_envelope(table)
        assert envelope_decision(result, a, 4) == [0, 1, 2]
        for i in range(17):
            assert envelope_decision(result, i, 16) == _direct(table, i, 16)


def test_unresolved_and_inside_a_bracket_are_not_guesses():
    result = analyze_envelope([[1, 0, 12], [0, 7, 0]])
    assert result["left"]["reason"] == "multiple_coefficient_sign_changes"
    assert envelope_decision(result, 1, 3) is None
    cut = analyze_envelope([[1, 0], [0, 2]], precision=4)
    assert envelope_decision(cut, 1, 3) is None
    assert envelope_decision(cut, 5, 16) == [0]
    assert envelope_decision(cut, 6, 16) == [1]


def test_exact_rational_probes_on_arbitrary_spectra():
    rng = Random(817)
    for _ in range(150):
        size = rng.randrange(1, 10)
        data = [[rng.randrange(8) for _ in range(size)] for _ in range(rng.randrange(1, 9))]
        for row in data:
            row[-1] += 1
        result = analyze_envelope(data)
        for i in range(21):
            labels = envelope_decision(result, i, 20)
            if labels is not None:
                assert labels == _direct(data, i, 20)


def test_caps_are_shared_by_the_two_halves():
    rows = simplex_spectra(3, [1, 3, 7, 9], 3)["spectra"]
    full = analyze_envelope(rows)
    options = dict(max_pairs=full["pairs"], max_bits=full["payload_bits"], max_work=full["work"])
    assert analyze_envelope(rows, **options) == full
    for key, value in options.items():
        with pytest.raises(WalshLimitExceeded, match=key):
            analyze_envelope(rows, **{key: value-1})
    for invalid in (-1, True, 1 << 63):
        with pytest.raises(ValueError):
            analyze_envelope(rows, max_pairs=invalid)
    for a, d in ((0, 0), (True, 1), (-1, 2), (3, 2), (0, 1 << 63)):
        with pytest.raises(ValueError):
            envelope_decision(full, a, d)
