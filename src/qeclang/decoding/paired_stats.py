"""Fixed-sample inference for two failure indicators on the same IID errors."""
from decimal import Context, Decimal, localcontext
from math import inf, isfinite, nextafter

from .simulation import wilson_interval


def _discordant_interval(count, n, cutoff):
    """Invert the two one-sided Bernoulli Chernoff bounds in log space."""
    # Keep endpoints outside the acceptance set when converting to binary64.
    if count == 0:
        hi = 1 - (-cutoff / n).exp()
        return 0.0, min(1.0, nextafter(float(hi), inf))
    if count == n:
        lo = (-cutoff / n).exp()
        return max(0.0, nextafter(float(lo), -inf)), 1.0
    fraction = Decimal(count) / n
    log_p, log_complement = fraction.ln(), (1-fraction).ln()

    def endpoint(outside):
        inside = fraction
        for _ in range(72):
            middle = (inside + outside) / 2
            if middle in (inside, outside):
                break
            divergence = count * (log_p - middle.ln()) + (n-count) * (log_complement - (1-middle).ln())
            if divergence <= cutoff:
                inside = middle
            else:
                outside = middle
        return outside

    return (max(0.0, nextafter(float(endpoint(Decimal(0))), -inf)),
            min(1.0, nextafter(float(endpoint(Decimal(1))), inf)))


def paired_failure_statistics(n00, n01, n10, n11, *, confidence=0.95):
    """Summarize paired failures; the first indicator belongs to the source.

    P(target fails) - P(source fails) = P(01) - P(10). Each discordant
    cell count has a binomial marginal across independent paired trials.
    Assigning (1-confidence)/4 to each of the four one-sided tails yields
    a simultaneous rectangle by the union bound. Its projected difference
    interval allows arbitrary dependence between arms on a given trial.
    """
    counts = {'n00': n00, 'n01': n01, 'n10': n10, 'n11': n11}
    if any(type(value) is not int or value < 0 for value in counts.values()):
        raise ValueError('paired counts must be nonnegative integers')
    n = sum(counts.values())
    if not 1 <= n <= 2**53-1:
        raise ValueError('paired inference requires a positive sample size representable in binary64')
    if type(confidence) not in (int, float) or not isfinite(confidence) or not 0 < confidence < 1:
        raise ValueError('confidence must be finite and strictly between zero and one')
    with localcontext(Context(prec=50)):
        cutoff = (4 / (1 - Decimal(confidence))).ln()
        low01, high01 = _discordant_interval(n01, n, cutoff)
        low10, high10 = _discordant_interval(n10, n, cutoff)

    def marginal(failures):
        return {'failures': failures, 'failure_rate': failures/n,
                'confidence_interval': list(wilson_interval(failures, n, confidence))}

    return {'joint_counts': counts, 'trials': n, 'confidence': confidence,
            'source': marginal(n10+n11), 'target': marginal(n01+n11),
            'difference_target_minus_source': (n01-n10)/n,
            'difference_interval': [low01-high10, high01-low10],
            'difference_interval_method': 'simultaneous_discordant_binomial_chernoff',
            'marginal_interval_method': 'wilson_score'}
