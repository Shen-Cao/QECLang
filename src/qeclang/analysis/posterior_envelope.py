"""Certified MAP regions for all flip probabilities using ordered crossing events."""
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
import json

from qeclang.decoding.walsh import WalshLimitExceeded
from .posterior_crossing import _admit, _frontier, _isolate, _winners


def _ratio(value):
    return [value.numerator, value.denominator]


def _event(first, second, precision):
    """The first polynomial wins near zero by ascending-degree lexicographic order."""
    difference = [b-a for a, b in zip(first, second, strict=True)]
    last = max(i for i, c in enumerate(difference) if c < 0)
    if any(c > 0 for c in difference[:last]):
        return None
    cut = _isolate(difference, precision)
    return Fraction(*cut["lower"]), Fraction(*cut["upper"]), last


def _half(data, precision, *, reflect):
    frontier, dominated = data
    ordered = sorted(frontier, key=lambda pair: pair[0], reverse=True)
    groups = [labels for _, labels in ordered]
    summary = dict(variable="1-p" if reflect else "p", frontier=groups, dominated=dominated,
                   pair_count=len(groups)*(len(groups)-1)//2)

    def unresolved(reason):
        return dict(summary, status="unresolved", reason=reason, regions=[], switches=[])

    events = []
    for i, j in combinations(range(len(groups)), 2):
        cut = _event(ordered[i][0], ordered[j][0], precision)
        if cut is None:
            return unresolved("multiple_coefficient_sign_changes")
        events.append((*cut, i, j))
    events.sort()
    # An isolated pair can exchange places only when adjacent. Losing
    # pairs also need to be swapped to keep the later order correct.
    order = list(range(len(groups)))
    positions = order.copy()
    regions = [groups[0]]
    switches = []
    previous = None
    for low, high, last, i, j in events:
        if previous is not None and low <= previous:
            return unresolved("overlapping_root_brackets")
        previous = high
        left, right = positions[i], positions[j]
        if right != left+1:
            raise ArithmeticError("nonadjacent crossing in a strictly isolated event order")
        positions[i], positions[j] = right, left
        order[left], order[right] = j, i
        if left == 0:
            if reflect:
                low, high = 1-high, 1-low
            regions.append(groups[j])
            switches.append(dict(lower=_ratio(low), upper=_ratio(high), at_crossing=sorted(groups[i]+groups[j]),
                                 exact_dyadic=low == high, last_negative=last))
    if order != list(reversed(range(len(groups)))):
        raise ArithmeticError("incomplete pair crossing sweep")
    if reflect:
        regions.reverse()
        switches.reverse()
    return dict(summary, status="complete", regions=regions, switches=switches)


def analyze_envelope(spectra, *, precision=64, max_work=100_000_000, max_bits=128_000_000,
                     max_pairs=4096):
    """Certify exact maximizing label sets on (0,1/2) and (1/2,1).

    A separated bracket represents a unique root of the two adjacent
    winning polynomials. Extra sign changes, simultaneous roots or
    insufficient precision may leave a half unresolved. Never infer an
    interval decision from sampled probabilities. Endpoints and the
    central point are evaluated separately, including zero evidence.
    """
    if type(max_pairs) is not int or not 0 <= max_pairs < 2**63:
        raise ValueError("max_pairs must be a bounded nonnegative integer")
    degree, per_half, payload = _admit(spectra, precision, max_work, max_bits)
    if 2*per_half > max_work:
        raise WalshLimitExceeded("two coefficient frontiers exceed max_work")
    if 2*payload > max_bits:
        raise WalshLimitExceeded("two coefficient frontiers exceed max_bits")
    left = _frontier(spectra)
    right = _frontier([row[::-1] for row in spectra])
    pairs = sum(len(front)*(len(front)-1)//2 for front, _ in (left, right))
    if pairs > max_pairs:
        raise WalshLimitExceeded(f"surviving polynomial pairs exceed max_pairs (requires {pairs})")
    # Allow a full sign scan and dyadic bisection for every surviving pair.
    # The bound also covers sorting, permutation swaps and stored endpoints.
    work = 2*per_half + pairs*((2*precision+4)*(degree+1) + pairs.bit_length()+1)
    bits = 2*payload + pairs*(4*(precision+1) + 3*len(spectra).bit_length() + (degree+1).bit_length())
    if work > max_work:
        raise WalshLimitExceeded(f"posterior envelope exceeds max_work (requires {work})")
    if bits > max_bits:
        raise WalshLimitExceeded(f"posterior envelope exceeds max_bits (requires {bits})")
    halves = {"left": _half(left, precision, reflect=False), "right": _half(right, precision, reflect=True)}
    complete = all(info["status"] == "complete" for info in halves.values())
    return dict(schema="qeclang.posterior_envelope.v1", status="complete" if complete else "unresolved",
                degree=degree, classes=len(spectra), precision=precision, work=work, payload_bits=bits,
                pairs=pairs, spectra_sha256=sha256(json.dumps(spectra, separators=(",", ":")).encode()).hexdigest(),
                at_zero=_winners([row[0] for row in spectra]), at_half=_winners(list(map(sum, spectra))),
                at_one=_winners([row[-1] for row in spectra]), **halves)


def envelope_decision(envelope, numerator, denominator):
    """Query a computed envelope. Return None when the bracket does not resolve a point.

    An empty list means the observation has zero probability. This helper
    expects the result of analyze_envelope and does not validate stored data.
    """
    if (type(numerator) is not int or type(denominator) is not int
            or not 0 <= numerator <= denominator < 2**63 or not denominator):
        raise ValueError("expected a bounded rational probability in [0, 1]")
    p = Fraction(numerator, denominator)
    for point, key in ((0, "at_zero"), (Fraction(1, 2), "at_half"), (1, "at_one")):
        if p == point:
            return list(envelope[key])
    half = envelope["left" if 2*p < 1 else "right"]
    if half["status"] != "complete":
        return None
    for i, switch in enumerate(half["switches"]):
        low, high = Fraction(*switch["lower"]), Fraction(*switch["upper"])
        if low == high == p:
            return list(switch["at_crossing"])
        if p <= low:
            return list(half["regions"][i])
        if p < high:
            return None
    return list(half["regions"][-1])
