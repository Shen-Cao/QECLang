"""Reproduce the single MAP transition for syndrome 85 of the 29-qubit product.

Run with python -I -S scripts/simplex_gap/check_crossing.py. No stored proof,
decoder output, installed package or floating-point arithmetic is required.
"""
import argparse
import json
from math import comb


N = 29
SYNDROME = (0, 2, 4, 6)
LOWER = 1_727_181_697_681_765
UPPER = 1_727_181_697_681_766
DENOMINATOR = 10**16


def _require(ok, reason):
    if not ok:
        raise ArithmeticError(reason)


def _product():
    # The ordered lines use nonzero binary labels 1..7. VV has three chain
    # vertices per label and CC has two chain edges per line.
    lines = ((1, 2, 3), (2, 4, 6), (3, 5, 6), (2, 5, 7))
    hx = []
    hz = [0b11 << (3*i + edge) for i in range(7) for edge in range(2)]
    for r, line in enumerate(lines):
        vertices = sum(1 << (3*(v-1)) for v in line)
        edge = 1 << (21 + 2*r)
        hx.extend((vertices | edge, (vertices << 1) | (3*edge), (vertices << 2) | (2*edge)))
        for v in line:
            hz[2*(v-1)] |= edge
            hz[2*(v-1)+1] |= edge << 1
    labels = [0b111 << (3*((1 << i)-1)) for i in range(3)]
    return hx, hz, labels


def _rank(rows):
    pivots = {}
    for row in rows:
        while row:
            index = row.bit_length()-1
            if index not in pivots:
                pivots[index] = row
                break
            row ^= pivots[index]
    return len(pivots)


def _parities(rows, word):
    return sum(((row & word).bit_count() % 2) << i for i, row in enumerate(rows))


def _spectra(hx, labels):
    # Each physical word has exactly one split. Join the two halves by
    # syndrome, without choosing representatives or generating cosets.
    target = sum(1 << i for i in SYNDROME)
    buckets = [[] for _ in range(1 << 12)]
    for lo in range(1 << 14):
        buckets[_parities(hx, lo)].append(lo)
    spectra = [[0]*(N+1) for _ in range(8)]
    for hi in range(0, 1 << N, 1 << 14):
        for lo in buckets[target ^ _parities(hx, hi)]:
            word = hi | lo
            spectra[_parities(labels, word)][word.bit_count()] += 1
    return spectra


def _difference(first, second):
    # x = p/(1-2p) maps (0,1/2) increasingly onto (0,infinity).
    # Multiplying the mass difference by (1+2x)^N gives the sum of
    # (first[j]-second[j]) x^j (1+x)^(N-j).
    return [sum((first[j]-second[j])*comb(N-j, k-j) for j in range(k+1))
            for k in range(N+1)]


def _masses(spectra, a, d):
    """Joint probabilities at p=a/d with the common factor d**(-N) omitted."""
    factors = [a**w * (d-a)**(N-w) for w in range(N+1)]
    return [sum(c*f for c, f in zip(row, factors, strict=True)) for row in spectra]


def verify():
    hx, hz, labels = _product()
    ranks = [_rank(hx), _rank(hz), _rank(hx + labels)]
    _require(ranks == [12, 14, 15], "wrong X, Z or augmented X rank")
    # The 14-dimensional Z span lies in the (29-15)-dimensional joint
    # kernel, hence they coincide. The labels separate exactly the cosets.
    _require(all(_parities(hx + labels, z) == 0 for z in hz), "incorrect coset labels")
    spectra = _spectra(hx, labels)
    _require([sum(row) for row in spectra] == [1 << 14]*8, "incomplete syndrome fiber")
    _require(_masses(spectra, 0, 1) == [0]*8, "syndrome possible at zero")
    _require(_masses(spectra, 1, 2) == [1 << 14]*8, "missing eight-way tie at half")

    dominated = [1, 2, 3, 4, 6, 7]
    for i in dominated:
        coeff = _difference(spectra[0], spectra[i])
        _require(min(coeff) >= 0 and max(coeff) > 0, f"no strict dominance over {i}")
    crossing = _difference(spectra[0], spectra[5])
    signs = [(c > 0) - (c < 0) for c in crossing]
    _require(signs == [0]*3 + [-1]*6 + [1]*18 + [0]*3, "wrong crossing signs")
    # Dividing by x^8 gives negative coefficients at powers -5..0 and
    # positive ones at 1..18. This is strictly increasing for x>0.
    # Direct evaluation in p brackets its unique zero by continuity.
    low = _masses(spectra, LOWER, DENOMINATOR)
    high = _masses(spectra, UPPER, DENOMINATOR)
    _require(0 < LOWER < UPPER < DENOMINATOR//2 and low[0] < low[5] and high[0] > high[5],
             "invalid strict crossing bracket")

    minima = [next(w for w, count in enumerate(row) if count) for row in spectra]
    light = [i for i, w in enumerate(minima) if w == min(minima)]
    quarter = _masses(spectra, 1, 4)
    _require(light == [5] and minima[5] == 3 and spectra[5][3] == 1 and minima[0] == 4
             and quarter[0] > max(quarter[1:]), "missing strict reversal at 1/4")
    checks = dict(ranks=ranks, dominated_by_zero=dominated, crossing_coefficients=crossing,
                  at_zero="impossible_observation", map_at_half=list(range(8)),
                  map_below=[5], map_at_crossing=[0, 5], map_above=[0],
                  map_at_quarter=[0], minimum_labels=light)
    return dict(status="verified", m=3, length=3, n=N, syndrome=list(SYNDROME),
                noise_model="iid_z", words=sum(map(sum, spectra)), spectra=spectra,
                lower=[LOWER, DENOMINATOR], upper=[UPPER, DENOMINATOR],
                class_minima=minima, masses_at_quarter=quarter, checks=checks)


def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        result = verify()
    except (ArithmeticError, ValueError) as exc:
        print(json.dumps(dict(status="invalid", reason=str(exc))))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
