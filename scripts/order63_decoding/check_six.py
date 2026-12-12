"""Verify the trial-1799 residual and all minimum-weight corrections.

For a support of size w, the first floor(w/2) sites form its prefix.
Sweep the smallest suffix site r. The table contains exactly the prefixes
ending before r, indexed by syndrome. Matching a suffix against this table
therefore visits each valid support once, including ties and degeneracies.

At n=126, all layers through six visit 946,372 halves per sector and keep
at most 302,621 prefixes at once. The bounds below count entries, excluding
Python object overhead. This checks the supplied OSD0 result against the
physical syndrome. It does not execute the iterative decoder.
"""
from itertools import combinations
import json
from math import comb
from random import Random


L = 63
N = 2 * L
A = (0, 33, 35, 57, 62)
B = (0, 3, 15, 23, 50)
SEED = 2_097_611
TRIAL = 1799
PROBABILITY = 0.05
X_ERROR = (1 << 39) | (1 << 107)
Z_ERROR = X_ERROR | (1 << 38) | (1 << 110) | (1 << 120) | (1 << 122)
OSD_Z = 0x124401C000081800008338100011D88
RESIDUAL_Z = 0x424081C000081800008334100011D88
DUAL_X = 0x8EB138B01EC87
MAX_PREFIXES = 302_621
MAX_VISITS = 946_372
MAX_SOLUTIONS = 4096


def _rows(first, second):
    return tuple(sum(1 << ((r + i) % L) for i in first)
                 | sum(1 << (L + (r - j) % L) for j in second) for r in range(L))


def _syndrome(rows, word):
    return sum(((row & word).bit_count() % 2) << i for i, row in enumerate(rows))


def _reduce(word, pivots):
    while word and word.bit_length() in pivots:
        word ^= pivots[word.bit_length()]
    return word


def _basis(rows):
    pivots = {}
    for row in rows:
        reduced = _reduce(row, pivots)
        if reduced:
            pivots[reduced.bit_length()] = reduced
    return pivots


def _halves(columns, fixed, available, extra):
    for tail in combinations(available, extra):
        syndrome, mask = columns[fixed], 1 << fixed
        for i in tail:
            syndrome ^= columns[i]
            mask |= 1 << i
        yield syndrome, mask


def _layer(columns, target, left, right):
    n = len(columns)
    table = {} if left else {0: 0}
    added, queried = int(left == 0), 0
    winners = []
    for r in range(left, n - right + 1):
        if left:
            for key, prefix in _halves(columns, r - 1, range(r - 1), left - 1):
                added += 1
                # Singleton buckets need just one integer. Keep every
                # colliding prefix when the input has dependent columns.
                old = table.get(key)
                if old is None:
                    table[key] = prefix
                elif type(old) is int:
                    table[key] = [old, prefix]
                else:
                    old.append(prefix)
        for key, suffix in _halves(columns, r, range(r + 1, n), right - 1):
            queried += 1
            matches = table.get(target ^ key)
            if matches is not None:
                for prefix in (matches,) if type(matches) is int else matches:
                    if len(winners) == MAX_SOLUTIONS:
                        raise ValueError("minimum solution output exceeds the fixed limit")
                    winners.append(prefix | suffix)
    if (added, queried) != (comb(n - right, left), comb(n - left, right)):
        raise ArithmeticError("incomplete prefix or suffix enumeration")
    return winners


def binary_minima(n, rows, target, *, through=6):
    """Return all lightest binary solutions, or an empty list if none fit the bound."""
    if (type(n) is not int or not 0 <= n <= N or type(through) is not int or not 0 <= through <= 6
            or type(rows) not in (list, tuple) or len(rows) > L
            or any(type(row) is not int or row < 0 or row.bit_length() > n for row in rows)
            or type(target) is not int or target < 0 or target.bit_length() > len(rows)):
        raise ValueError("invalid bounded binary system")
    columns = tuple(_syndrome(rows, 1 << i) for i in range(n))
    peak = visits = 0
    solutions = [] if target else [0]
    for w in range(1, min(n, through) + 1):
        if solutions:
            break
        left, right = w // 2, (w + 1) // 2
        prefixes = comb(n - right, left)
        peak = max(peak, prefixes)
        visits += prefixes + comb(n - left, right)
        if peak > MAX_PREFIXES or visits > MAX_VISITS:
            raise ValueError("binary search exceeds the fixed prefix or visit limit")
        solutions = _layer(columns, target, left, right)
        if any(word.bit_count() != w or _syndrome(rows, word) != target for word in solutions):
            raise ArithmeticError("invalid syndrome match")
    return sorted(solutions), dict(half_visits=visits, peak_prefixes=peak)


def _sample():
    rng = Random(SEED)
    for _ in range(TRIAL + 1):
        labels = [rng.randrange(1, 4) if rng.random() < PROBABILITY else 0 for _ in range(N)]
    return tuple(sum(1 << i for i, label in enumerate(labels) if label & bit) for bit in (1, 2))


def _classify(corrections, error, bases):
    """Count the identity among the stabilizer residuals and separately as zero."""
    if not corrections:
        raise ValueError("no solution within the fixed weight ceiling")
    trivial = zero = 0
    weights = set()
    for x, z in corrections:
        weights.add((x | z).bit_count())
        a, b = x ^ error[0], z ^ error[1]
        zero += not (a or b)
        trivial += not (_reduce(a, bases[0]) or _reduce(b, bases[1]))
    if len(weights) != 1:
        raise ArithmeticError("minimizers have different weights")
    return dict(minimum_weight=weights.pop(), minimizing_corrections=len(corrections),
                stabilizer_residuals=trivial, zero_residuals=zero,
                logical_residuals=len(corrections) - trivial)


def _joint(z_words, hz, sz):
    """At the Z minimum, X must be contained in Z. Test every submask."""
    corrections, visits = [], 0
    for z in z_words:
        x = z
        while True:
            visits += 1
            if _syndrome(hz, x) == sz:
                if len(corrections) == MAX_SOLUTIONS:
                    raise ValueError("joint minimum solution output exceeds the fixed limit")
                corrections.append((x, z))
            if not x:
                break
            x = (x - 1) & z
    return corrections, visits


def verify():
    """Check the fixed trial directly, including uniqueness of the joint optimum."""
    if _sample() != (X_ERROR, Z_ERROR):
        raise ValueError("seeded error does not match the recorded sites")
    hx, hz = _rows(A, B), _rows(B, A)
    bases = _basis(hx), _basis(hz)
    if tuple(map(len, bases)) != (48, 48) or any(_syndrome(hx, row) for row in hz):
        raise ValueError("incorrect stabilizer ranks or commutation")
    sx, sz = _syndrome(hx, Z_ERROR), _syndrome(hz, X_ERROR)
    residual = Z_ERROR ^ OSD_Z
    overlap = (residual & DUAL_X).bit_count()
    if (OSD_Z.bit_length() > N or DUAL_X.bit_length() > N or OSD_Z.bit_count() != 24
            or residual != RESIDUAL_Z or residual.bit_count() != 24 or overlap != 9
            or _syndrome(hx, OSD_Z) != sx or _syndrome(hx, residual) or _syndrome(hz, DUAL_X)
            or not _reduce(residual, bases[1])):
        raise ValueError("recorded OSD0 correction or logical witness failed verification")

    xs, x_work = binary_minima(N, hz, sz)
    zs, z_work = binary_minima(N, hx, sx)
    joint, visits = _joint(zs, hz, sz)
    x_min = _classify([(x, 0) for x in xs], (X_ERROR, 0), bases)
    z_min = _classify([(0, z) for z in zs], (0, Z_ERROR), bases)
    both = _classify(joint, (X_ERROR, Z_ERROR), bases)
    if xs != [X_ERROR] or zs != [Z_ERROR] or joint != [(X_ERROR, Z_ERROR)]:
        raise ValueError("the recorded error is not the unique minimizer in each problem")
    return dict(status="verified", order=L, n=N, k=N - sum(map(len, bases)),
                trial_index=TRIAL, seed=SEED, probability=PROBABILITY,
                error=dict(x=hex(X_ERROR), z=hex(Z_ERROR)), syndrome=dict(sx=hex(sx), sz=hex(sz)),
                osd0=dict(correction=dict(x=hex(X_ERROR), z=hex(OSD_Z)), z_weight=OSD_Z.bit_count(),
                          residual_z=hex(residual), residual_weight=residual.bit_count(),
                          dual_x=hex(DUAL_X), overlap=overlap, outcome="logical_failure"),
                x={**x_min, **x_work}, z={**z_min, **z_work}, joint={**both, "submasks": visits})


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
