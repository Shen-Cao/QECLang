"""Exact sufficient tests for MAP classes throughout 0 < p < 1/2."""
from fractions import Fraction
from hashlib import sha256
import json

from qeclang.decoding.walsh import WalshLimitExceeded


def _admit(spectra, precision, max_work, max_bits):
    if type(precision) is not int or not 1 <= precision <= 256:
        raise ValueError("precision must lie in 1..256")
    for limit in (max_work, max_bits):
        if type(limit) is not int or not 0 <= limit < 2**63:
            raise ValueError("expected bounded nonnegative integer limits")
    if type(spectra) is not list or not spectra or type(spectra[0]) is not list or not spectra[0]:
        raise ValueError("expected a nonempty list of coefficient lists")
    classes, width = len(spectra), len(spectra[0])
    if width > 4097:
        raise WalshLimitExceeded("posterior polynomial degree exceeds 4096")
    # Triangular additions, pairwise dominance scans and one root isolation.
    work = width*(classes*(width+1) + classes*classes + 2*precision + 4)
    if work > max_work:
        raise WalshLimitExceeded(f"posterior comparison exceeds max_work (requires {work})")
    bound = 1
    for row in spectra:
        if type(row) is not list or len(row) != width:
            raise ValueError("all spectra must have the same degree allowance")
        for count in row:
            if type(count) is not int or not 0 <= count or count.bit_length() > 4096:
                raise ValueError("counts must be nonnegative integers of at most 4096 bits")
            bound = max(bound, count.bit_length())
        if not any(row):
            raise ValueError("each class must contain at least one word")
    # Binomial expansion grows each coefficient by at most width * 2**degree.
    digits = bound + width + width.bit_length()
    payload = (classes+1)*width*digits + 4*(digits + precision*width)
    if payload > max_bits:
        raise WalshLimitExceeded(f"posterior comparison exceeds max_bits (requires {payload})")
    return width-1, work, payload


def _transform(row):
    """Coefficients of sum_w row[w] x^w (1+x)^(N-w), x = p/(1-2p)."""
    result = []
    for i, count in enumerate(row):
        result.append(count)
        for j in range(i, 0, -1):
            result[j] += result[j-1]
    return tuple(result)


def _winners(scores):
    high = max(scores)
    return [i for i, value in enumerate(scores) if value == high] if high else []


def _frontier(spectra):
    groups = {}
    for label, row in enumerate(spectra):
        groups.setdefault(_transform(row), []).append(label)
    possible, dominated = [], []
    for row, labels in groups.items():
        for other, better in groups.items():
            if other != row and all(a <= b for a, b in zip(row, other, strict=True)):
                dominated.append({"labels": labels, "by": better[0]})
                break
        else:
            possible.append((row, labels))
    return possible, dominated


def _at(coefficients, a, d):
    """Evaluate the sign at p=a/d using an integer homogeneous polynomial."""
    x, y = a, d-2*a
    power, value = 1, 0
    for c in reversed(coefficients):
        value = value*x + power*c
        power *= y
    return value


def _fraction(value, scale):
    f = Fraction(value, scale)
    return [f.numerator, f.denominator]


def _isolate(coefficients, precision):
    scale = 1 << precision
    left, right = 0, scale//2
    while right-left > 1:
        middle = (left+right)//2
        sign = _at(coefficients, middle, scale)
        if sign == 0:
            left = right = middle
        elif sign < 0:
            left = middle
        else:
            right = middle
    return {"lower": _fraction(left, scale), "upper": _fraction(right, scale),
            "exact_dyadic": left == right}


def analyze_crossing(spectra, *, precision=64, max_work=100_000_000, max_bits=128_000_000):
    """Certify the full open half-interval when dominance or one sign switch suffices.

    Input rows count words by weight under the same IID binary channel.
    Equal rows represent permanent ties. A componentwise larger transformed
    vector wins strictly throughout the open interval. With two surviving
    groups, one negative-to-positive coefficient switch proves a unique
    crossing. Otherwise no decision regions are claimed. Endpoints are
    evaluated independently, with [] for an impossible observation.
    """
    degree, work, payload = _admit(spectra, precision, max_work, max_bits)
    frontier, dominated = _frontier(spectra)
    digest = sha256(json.dumps(spectra, separators=(",", ":")).encode("ascii")).hexdigest()
    result = dict(schema="qeclang.posterior_crossing.v1", status="unresolved", degree=degree,
                  spectra_sha256=digest, classes=len(spectra), precision=precision,
                  at_zero=_winners([row[0] for row in spectra]), at_half=_winners(list(map(sum, spectra))),
                  interval="0<p<1/2", frontier=[labels for _, labels in frontier], dominated=dominated,
                  lower_labels=None, upper_labels=None, crossing=None, work=work, payload_bits=payload)
    if len(frontier) == 1:
        labels = frontier[0][1]
        return {**result, "status": "constant", "lower_labels": labels, "upper_labels": labels.copy()}
    if len(frontier) != 2:
        return result
    (first, low), (second, high) = frontier
    diff = [b-a for a, b in zip(first, second, strict=True)]
    if next(c for c in diff if c) > 0:
        low, high = high, low
        diff = [-c for c in diff]
    last_negative = max(i for i, c in enumerate(diff) if c < 0)
    if any(c > 0 for c in diff[:last_negative]):
        return result
    # Divide by x**last_negative. The negative terms are nondecreasing
    # and every positive term increases strictly, with a unique zero.
    cut = _isolate(diff, precision)
    cut.update(at_crossing=sorted(low+high), coefficients=diff, last_negative=last_negative)
    return {**result, "status": "single_crossing", "lower_labels": low, "upper_labels": high,
            "crossing": cut}
