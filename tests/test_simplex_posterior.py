from fractions import Fraction
from itertools import product
from pathlib import Path

import pytest

from qeclang.algebra.binary import set_bits
from qeclang.constructions import simplex_repetition
from qeclang.decoding.simplex import admit_posterior, decode_simplex_posterior, decode_simplex_trellis
from qeclang.decoding.simplex import posterior
from qeclang.decoding.walsh import WalshLimitExceeded


def test_conditional_probabilities_and_representatives_against_entire_cosets(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/"scripts"))
    from simplex_gap.posterior_oracle import posterior_oracle

    m, b = 3, 3
    syndrome = [0, 2, 4, 6]
    code = simplex_repetition(m, b).to_packed()
    light = decode_simplex_trellis(m, syndrome, b)
    assert light["label"] == 5 and light["multiplicity"] == 1
    for a, d in ((1, 10), (1, 4), (2, 4), (5, 8)):
        settings = dict(numerator=a, denominator=d)
        result = decode_simplex_posterior(m, syndrome, b, **settings)
        expected = posterior_oracle(m, syndrome, b, **settings)
        masses = expected["masses"]
        total = sum(masses)
        assert result["masses"] == masses and result["class_minima"] == expected["class_minima"]
        assert result["class_minimizers"] == [p[i] for p, i in zip(expected["spectra"],
                                                                  expected["class_minima"], strict=True)]
        assert result["minimum_weight"] == light["minimum_weight"]
        assert result["minimum_labels"] == light["optimal_labels"]
        assert Fraction(*result["map_success"]) == Fraction(max(masses), total)
        assert Fraction(*result["best_minimum_success"]) == Fraction(masses[5], total)
        assert Fraction(*result["syndrome_probability"]) == Fraction(total, Fraction(a, d).denominator**code.n)
        chosen = sum(1 << i for i in result["correction"])
        assert chosen.bit_count() == expected["class_minima"][result["label"]]
        assert code.hx.matvec(chosen) == 85
        least = sum(1 << i for i in light["correction"])
        assert code.hz.contains(chosen ^ least) == (result["label"] == 5)
        if (a, d) == (1, 4):
            assert result["map_labels"] == [0] and result["correction_weight"] == 4
            assert result["strict_reversal"] and result["class_minimizers"][0] == 7
        if (a, d) == (1, 10):
            assert result["map_labels"] == [5] and not result["strict_reversal"]


@pytest.mark.parametrize("m,b", [(2, 3), (3, 2)])
def test_all_syndromes_with_uniform_and_pinned_priors(m, b):
    code = simplex_repetition(m, b).to_packed()
    full = code.hx.matvec((1 << code.n)-1)
    for sx, a in product(range(1 << code.hx.nrows), range(3)):
        result = decode_simplex_posterior(m, list(set_bits(sx)), b, numerator=a, denominator=2)
        if a == 1:
            assert result["masses"] == [1 << code.hz.nrows]*(1 << m)
            assert result["map_labels"] == list(range(1 << m))
            assert result["map_success"] == [1, 1 << m]
            assert result["correction_weight"] == result["minimum_weight"]
        elif sx == (full if a else 0):
            assert result["normalizer"] == 1 and result["map_success"] == [1, 1]
            word = sum(1 << i for i in result["correction"])
            actual = (1 << code.n)-1 if a else 0
            assert code.hz.contains(word ^ actual)
        else:
            assert result["status"] == "impossible_observation" and result["normalizer"] == 0
            assert result["map_success"] is result["best_minimum_success"] is result["strict_reversal"] is None
            assert result["correction"] is result["label"] is None


def test_admission_precedes_generated_columns_and_arithmetic(monkeypatch):
    options = dict(numerator=2, denominator=8)
    allowances = admit_posterior(3, 3, **options)
    assert allowances["denominator"] == 4
    assert allowances["states"] == 128 and allowances["work"] == 3072
    assert allowances["payload_bits"] == 29796
    exact = dict(max_sites=29, max_states=128, max_work=3072, max_mass_bits=59, max_bits=29796)
    assert decode_simplex_posterior(3, [], 3, **options, **exact)["status"] == "exact"
    monkeypatch.setattr(posterior, "_transfer", lambda *args: pytest.fail("started transfer"))
    for name, limit in exact.items():
        with pytest.raises(WalshLimitExceeded, match=name):
            decode_simplex_posterior(3, [], 3, **options, **{name: limit-1})
    with pytest.raises(WalshLimitExceeded, match="max_states"):
        decode_simplex_posterior(5, [], **options)
    with pytest.raises(WalshLimitExceeded, match="max_mass_bits"):
        decode_simplex_posterior(3, [], 200, numerator=1, denominator=2**60)
    for bad in (True, -1, 4097):
        with pytest.raises(ValueError):
            decode_simplex_posterior(3, [], 3, **options, max_mass_bits=bad)
