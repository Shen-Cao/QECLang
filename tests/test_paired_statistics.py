from itertools import product
from math import comb, exp, log
from decimal import Context, Decimal, localcontext

import pytest

from qeclang.decoding.paired_stats import paired_failure_statistics as summarize


def test_counts_orient_the_difference_and_transpose_the_interval():
    result = summarize(16, 8, 2, 4)
    assert result['source']['failures'] == 6 and result['target']['failures'] == 12
    assert result['difference_target_minus_source'] == pytest.approx(0.2)
    swapped = summarize(16, 2, 8, 4)
    lo, hi = result['difference_interval']
    assert swapped['difference_interval'] == pytest.approx([-hi, -lo])
    assert lo <= 0.2 <= hi


def test_interval_depends_on_joint_outcomes_even_at_equal_marginals():
    aligned = summarize(500, 0, 0, 500)
    disjoint = summarize(0, 500, 500, 0)
    assert aligned['source'] == disjoint['source'] and aligned['target'] == disjoint['target']
    lo, hi = aligned['difference_interval']
    assert hi == pytest.approx(1 - exp(-log(4/0.05)/1000)) and lo == -hi
    assert disjoint['difference_interval'][1] > hi
    assert summarize(0, 6, 0, 0)['difference_interval'][1] == 1


@pytest.mark.parametrize('probabilities', [(0.6, 0.3, 0.1), (0.5, 0.49, 0.01), (0.0, 0.0, 1.0)])
def test_small_sample_paired_coverage_against_multinomial_oracle(probabilities):
    same, target_only, source_only = probabilities
    effect = target_only - source_only
    n, confidence, coverage = 10, 0.9, 0.0
    for b, c in product(range(n+1), repeat=2):
        if b+c > n:
            continue
        a = n-b-c
        lo, hi = summarize(a, b, c, 0, confidence=confidence)['difference_interval']
        if lo <= effect <= hi:
            coverage += comb(n, a)*comb(n-a, b)*same**a*target_only**b*source_only**c
    assert confidence <= coverage <= 1 + 1e-12


@pytest.mark.parametrize('counts,confidence', [((0, 0, 0, 0), .95), ((True, 0, 0, 0), .95),
                                               ((0, -1, 0, 3), .95), ((1, 0, 0, 0), 1.0)])
def test_invalid_counts_and_confidence_are_rejected(counts, confidence):
    with pytest.raises(ValueError):
        summarize(*counts, confidence=confidence)


def test_discordant_interval_rounds_outward_at_large_sample_sizes():
    from qeclang.decoding.paired_stats import _discordant_interval
    n = 2**53 - 1
    k = n//2
    with localcontext(Context(prec=60)):
        cutoff = Decimal(80).ln()
        p = Decimal(k) / n
        for endpoint in _discordant_interval(k, n, cutoff):
            q = Decimal.from_float(endpoint)
            deviance = k * (p/q).ln() + (n-k) * ((1-p)/(1-q)).ln()
            assert deviance >= cutoff
