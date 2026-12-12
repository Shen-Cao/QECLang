"""Independent finite verification of the order-63 CSS candidate using only Python.

Every syndrome column is odd, so a closed pure word has even weight. A
closed word of weight 2r splits into two r-subsets with equal syndromes.
It suffices to test that equal syndromes imply equal classes modulo the
same-sector stabilizers for each r from one to four.

Every nonempty half translates to one containing site zero in either
block. Normalize each anchored half by rotating its syndrome to the least
odd rotation, rotating the physical blocks along with it. Retain *every*
minimizing orientation. This handles periodic syndromes: two unanchored
halves of equal syndrome can always use a common normalizing rotation,
and both corresponding images occur among the anchored comparisons.
Zero-syndrome halves are checked directly. Translation covariance of the
ordered checks is verified before using this reduction.

Finally a nontrivial mixed CSS logical must contain a nontrivial pure
component on a subset of its support. The two pure-sector exclusions
therefore rule out every nontrivial Pauli through weight nine.
"""
from itertools import combinations
import json
from math import comb, gcd


ORDER = 63
A = (0, 33, 35, 57, 62)
B = (0, 3, 15, 23, 50)
Z = 0x1020210000000000000700000821
X_PARTNER = 0x18b6518557419


class LogicalFound(ValueError):
    def __init__(self, word):
        self.word = word
        super().__init__(f"nontrivial closed support of weight {word.bit_count()}: {hex(word)}")


def literal_checks(order, a, b):
    """Use native row offsets in the VV and CC blocks of each check matrix."""
    def rows(first, second):
        return tuple(sum(1 << ((r + j) % order) for j in first)
                     | sum(1 << (order + (r - j) % order) for j in second)
                     for r in range(order))

    if order < 1 or any(len(set(seed)) != len(seed) or any(not 0 <= j < order for j in seed)
                        for seed in (a, b)):
        raise ValueError("expected distinct cyclic offsets")
    return rows(a, b), rows(b, a)


def _reduce(word, basis):
    while word:
        pivot = basis.get(word.bit_length())
        if pivot is None:
            break
        word ^= pivot
    return word


def _basis(rows):
    basis = {}
    for row in rows:
        residue = _reduce(row, basis)
        if residue:
            basis[residue.bit_length()] = residue
    return basis


def _syndrome(word, rows):
    return sum(((word & row).bit_count() % 2) << i for i, row in enumerate(rows))


def _rotate(word, shift, order, mask):
    lo, hi = word & mask, word >> order
    left = ((lo >> shift) | (lo << (order - shift))) & mask
    right = ((hi >> shift) | (hi << (order - shift))) & mask
    return left | (right << order)


def _normal(syndrome, order, mask):
    """Least rotation with bit zero set, and all shifts attaining it."""
    doubled = (syndrome << order) | syndrome
    minimum, shifts = mask + 1, 0
    while syndrome:
        bit = syndrome & -syndrome
        candidate = (doubled >> (bit.bit_length() - 1)) & mask
        if candidate < minimum:
            minimum, shifts = candidate, bit
        elif candidate == minimum:
            shifts |= bit
        syndrome ^= bit
    return minimum, shifts


def _layer(order, columns, basis, r):
    mask = (1 << order) - 1
    bits = [1 << i for i in range(2 * order)]
    first = {}
    visited = periodic = zero = boundaries = 0
    for anchor in (0, order):
        # The second pass omits site 0, so halves containing both anchors
        # occur only in the first pass.
        sites = [i for i in range(1, 2 * order) if i != anchor]
        for tail in combinations(sites, r - 1):
            visited += 1
            word, syndrome = bits[anchor], columns[anchor]
            for i in tail:
                word |= bits[i]
                syndrome ^= columns[i]
            if not syndrome:
                zero += 1
                if _reduce(word, basis):
                    raise LogicalFound(word)
                continue
            key, shifts = _normal(syndrome, order, mask)
            if shifts & (shifts - 1):
                periodic += 1
            while shifts:
                bit = shifts & -shifts
                image = _rotate(word, bit.bit_length() - 1, order, mask)
                delta = first.setdefault(key, image) ^ image
                if delta:
                    if _reduce(delta, basis):
                        raise LogicalFound(delta)
                    boundaries += 1
                shifts ^= bit
    if visited != comb(2 * order, r) - comb(2 * order - 2, r):
        raise ArithmeticError("anchored support traversal is incomplete")
    return dict(half_weight=r, anchored_halves=visited, syndrome_orbits=len(first),
                periodic_halves=periodic, zero_syndrome_halves=zero,
                stabilizer_differences=boundaries)


def verify_sector(order, same, opposite, through):
    """Check the lower bound and return coverage counts, or raise on a logical."""
    if type(through) is not int or not 0 <= through <= 2 * order:
        raise ValueError("invalid exclusion depth")
    mask = (1 << order) - 1
    for rows in (same, opposite):
        if len(rows) != order or any(row < 0 or row.bit_length() > 2 * order
                                     or _rotate(row, 1, order, mask) != rows[i - 1]
                                     for i, row in enumerate(rows)):
            raise ValueError("cyclic check translation failed")
    columns = [_syndrome(1 << i, opposite) for i in range(2 * order)]
    if any(col.bit_count() % 2 == 0 for col in columns):
        raise ValueError("odd syndrome columns are required")
    basis = _basis(same)
    layers = [_layer(order, columns, basis, r) for r in range(1, through // 2 + 1)]
    return dict(rank=len(basis), column_weights=sorted({col.bit_count() for col in columns}),
                excluded_through=through, layers=layers)


def _exchange(word, order):
    return sum(1 << ((1 - i // order) * order + (-i) % order)
               for i in range(2 * order) if word >> i & 1)


def _witness(word, partner, same, opposite):
    syndrome, dual_syndrome = _syndrome(word, opposite), _syndrome(partner, same)
    overlap = (word & partner).bit_count()
    if any(v < 0 or v.bit_length() > 2 * len(same) for v in (word, partner)):
        raise ValueError("operator outside the physical width")
    if syndrome or dual_syndrome or not overlap % 2:
        raise ValueError("witness fails closure or odd overlap")
    if not _reduce(word, _basis(same)) or not _reduce(partner, _basis(opposite)):
        raise ValueError("witness belongs to a stabilizer span")
    return dict(operator=hex(word), dual=hex(partner), weight=word.bit_count(),
                dual_weight=partner.bit_count(), overlap=overlap, syndrome=hex(syndrome),
                dual_syndrome=hex(dual_syndrome))


def affine_population():
    """Count distinct ordered native images of the fixed pair, independently of the census."""
    units = [u for u in range(ORDER) if gcd(u, ORDER) == 1]
    anchored = set()
    for unit in units:
        images = []
        for seed in (A, B):
            images.append([tuple(sorted(unit*(i-j) % ORDER for i in seed)) for j in seed])
        anchored.update((a, b) for a in images[0] for b in images[1])
    # Every transformation fixing this anchored pair is among the maps just
    # tested. If these images are all distinct then the stabilizer is trivial.
    if len(anchored) != len(units)*len(A)*len(B):
        raise ValueError("anchored affine images are not all distinct")
    return dict(units=len(units), anchored=len(anchored), unrestricted=len(units)*ORDER**2)


def verify():
    """Recheck both sector minima for the fixed presentation from the literal data."""
    hx, hz = literal_checks(ORDER, A, B)
    if any((x & z).bit_count() % 2 for x in hx for z in hz):
        raise ValueError("noncommuting check rows")
    wz = _witness(Z, X_PARTNER, hz, hx)
    wx = _witness(_exchange(Z, ORDER), _exchange(X_PARTNER, ORDER), hx, hz)
    if wx["weight"] != 10 or wz["weight"] != 10:
        raise ValueError("expected weight-ten witnesses")
    x = verify_sector(ORDER, hx, hz, 9)
    z = verify_sector(ORDER, hz, hx, 9)
    k = 2 * ORDER - x["rank"] - z["rank"]
    if (x["rank"], z["rank"], k) != (48, 48, 30):
        raise ValueError("unexpected stabilizer ranks")
    return dict(status="verified", order=ORDER, a=list(A), b=list(B), n=2 * ORDER, orbit=affine_population(),
                k=k, rank_x=x["rank"], rank_z=z["rank"], d_x=10, d_z=10, distance=10,
                x={**x, "witness": wx}, z={**z, "witness": wz})


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
