"""Verify all MAP decisions for the 29-qubit product under iid Z noise.

Run with python -I -S scripts/simplex_gap/check_envelopes.py. Only the
standard library and the physical definitions in check_crossing are needed.
"""
import argparse
from functools import cache
from hashlib import sha256
from itertools import combinations, pairwise
import json
from math import comb
from pathlib import Path
import sys

if __package__:
    from .check_crossing import N, _masses, _parities, _product, _rank, _require
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from check_crossing import N, _masses, _parities, _product, _rank, _require


SYNDROMES = 1 << 12
CLASSES = 8
DENOMINATOR = 1 << 64


def _spectra(rows):
    """Append one physical site at a time. Low three bits index the label."""
    # The weight generating function for each state is evaluated in base
    # 2**30. Even the total number of partial words is at most 2**29.
    packed = [1] + [0]*((1 << len(rows))-1)
    for site in range(N):
        column = _parities(rows, 1 << site)
        packed = [stay + (packed[state ^ column] << 30)
                  for state, stay in enumerate(packed)]
    mask = (1 << 30)-1
    return [tuple((word >> (30*w)) & mask for w in range(N+1)) for word in packed]


def _coefficients(row):
    # x = p/(1-2p) maps (0,1/2) increasingly onto (0,infinity).
    # Clearing (1+2x)**N gives the sum of row[j] x**j (1+x)**(N-j).
    return tuple(sum(row[j]*comb(N-j, k-j) for j in range(k+1)) for k in range(N+1))


@cache
def _isolate(delta):
    """Return consecutive numerators strictly bracketing the sole root in p."""
    # Lexicographic order puts the positive low-degree terms first. Dividing
    # by x to the last positive degree gives a strictly decreasing function
    # on x > 0. Its limits have opposite signs.
    signs = [c > 0 for c in delta if c]
    _require(signs and signs[0] and not signs[-1] and signs == sorted(signs, reverse=True),
             "expected a single sign change")

    def value(a):
        # Homogeneous Horner evaluation at x = a/(D-2a).
        result, power = 0, 1
        for coefficient in delta:
            result = result*(DENOMINATOR-2*a) + coefficient*power
            power *= a
        return result

    lo, hi = 0, DENOMINATOR//2
    while hi-lo > 1:
        mid = (lo+hi)//2
        if value(mid) > 0:
            lo = mid
        else:
            hi = mid
    _require(0 < lo < hi < DENOMINATOR//2 and value(lo) > 0 > value(hi),
             "missing strict dyadic root bracket")
    return lo, hi


def _winners(masses):
    best = max(masses)
    return [i for i, mass in enumerate(masses) if mass == best] if best else []


def _lower(fiber, coefficients):
    groups = {}
    for label, row in enumerate(fiber):
        groups.setdefault(coefficients[row], []).append(label)
    # Distinct polynomials with coefficientwise dominance are strictly
    # ordered for every x > 0, even at crossings of other candidates.
    candidates = []
    for candidate in sorted(groups, reverse=True):
        if all(any(i > j for i, j in zip(candidate, other, strict=True)) for other in candidates):
            candidates.append(candidate)

    events = []
    for first, second in combinations(candidates, 2):
        delta = tuple(i-j for i, j in zip(first, second, strict=True))
        lo, hi = _isolate(delta)
        events.append((lo, hi, groups[first], groups[second]))

    # The first nonzero difference determines each pair's order near zero.
    # Re-evaluate all eight original masses on both sides of every root.
    # No other pair can tie inside its bracket, so a change of winners there
    # implies exactly the union of those winning groups at the root.
    regions, switches = [groups[candidates[0]]], []
    events.sort()
    _require(all(a[1] < b[0] for a, b in pairwise(events)), "overlapping root brackets")
    for lo, hi, first, second in events:
        low = _masses(fiber, lo, DENOMINATOR)
        high = _masses(fiber, hi, DENOMINATOR)
        i, j = first[0], second[0]
        _require(low[i] > low[j] and high[i] < high[j], "incorrect pair bracket")
        before, after = _winners(low), _winners(high)
        _require(before == regions[-1], "unaccounted change of winners")
        if before != after:
            _require(before == first and after == second, "wrong switching groups")
            switches.append(dict(lower=lo, upper=hi, ties=sorted(before+after)))
            regions.append(after)
    _require(regions[-1] == groups[max(candidates, key=lambda g: g[::-1])],
             "incorrect order near half")
    return regions, switches, len(events)


def _probe(fiber, regions, switches, reflected=False):
    for d in (10, 5, 4):
        _require(all(d*cut["upper"] < DENOMINATOR or d*cut["lower"] > DENOMINATOR
                     for cut in switches), "probe meets a switching bracket")
        i = sum(d*cut["upper"] < DENOMINATOR for cut in switches)
        a = d-1 if reflected else 1
        labels = regions[-1-i] if reflected else regions[i]
        _require(_winners(_masses(fiber, a, d)) == labels, "wrong rational probe decision")


def verify():
    """Return decisions in numeric syndrome order, with regions in increasing p."""
    hx, hz, labels = _product()
    rows = labels + hx
    _require((len(hx), len(hz), len(labels)) == (12, 14, 3)
             and all(0 < row < 1 << N for row in rows + hz), "wrong matrix dimensions")
    _require([_rank(hx), _rank(hz), _rank(rows)] == [12, 14, 15], "wrong physical ranks")
    _require(all(_parities(rows, z) == 0 for z in hz), "wrong coset labels")
    complement = _parities(rows, (1 << N)-1)
    sx, flip = divmod(complement, CLASSES)
    _require((sx, flip) == (1170, 7), "wrong complement")
    spectra = _spectra(rows)
    _require(len(spectra) == SYNDROMES*CLASSES and all(sum(row) == 1 << 14 for row in spectra),
             "incomplete physical cosets")
    _require(all(sum(column) == comb(N, w)
                 for w, column in enumerate(zip(*spectra, strict=True))), "wrong weight counts")
    _require(all(row[::-1] == spectra[state ^ complement] for state, row in enumerate(spectra)),
             "incorrect complement spectra")
    coefficients = {row: _coefficients(row) for row in set(spectra)}
    decisions, lower_switches = [], []
    pair_crossings = 0
    for s in range(SYNDROMES):
        fiber = spectra[CLASSES*s:CLASSES*(s+1)]
        left, switches, pairs = _lower(fiber, coefficients)
        pair_crossings += pairs
        _probe(fiber, left, switches)
        zero = _winners([row[0] for row in fiber])
        half = _winners([sum(row) for row in fiber])
        one = _winners([row[N] for row in fiber])
        _require(zero == ([0] if s == 0 else []) and half == list(range(CLASSES))
                 and one == ([flip] if s == sx else []), "wrong endpoint decisions")
        decisions.append(dict(left=left, at_zero=zero, at_half=half, at_one=one))
        lower_switches.append(switches)

    for s, decision in enumerate(decisions):
        # Complementing the error sends p to 1-p and reverses the order.
        partner = s ^ sx
        right = [sorted(i ^ flip for i in group) for group in reversed(decisions[partner]["left"])]
        _probe(spectra[CLASSES*s:CLASSES*(s+1)], right, lower_switches[partner], reflected=True)
        decision["right"] = right

    counts = [sum(len(cuts) == n for cuts in lower_switches) for n in range(3)]
    _require(counts == [3340, 750, 6], "wrong switch counts")
    encoded = json.dumps(decisions, sort_keys=True, separators=(",", ":")).encode("ascii")
    return dict(status="verified", m=3, length=3, n=N, noise_model="iid_z",
                syndromes=SYNDROMES, denominator=DENOMINATOR, lower_pair_crossings=pair_crossings,
                lower_switch_counts=counts, decisions_sha256=sha256(encoded).hexdigest(),
                decisions=decisions, lower_switches=lower_switches)


def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        result = verify()
    except (ArithmeticError, ValueError) as exc:
        print(json.dumps(dict(status="invalid", reason=str(exc))))
        return 2
    del result["decisions"], result["lower_switches"]
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
