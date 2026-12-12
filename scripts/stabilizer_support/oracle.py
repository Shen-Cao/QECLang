"""Signed group closure and direct Pauli-coordinate checks on small projectors."""
from collections import Counter
from itertools import combinations

from benchmark_binomial_distance import require
from cyclic_quotient.physical_oracle import paper_rows, xor_basis
from qeclang.codes import CSSCode, Pauli, StabilizerCode


def _summarize(n, k, words):
    minimum = min(map(int.bit_count, words), default=None)
    light = [v for v in words if v.bit_count() == minimum]
    counts = Counter(light)
    overlaps = Counter((a & b).bit_count() for a, b in combinations(light, 2))
    return {"n": n, "k": k, "minimum_weight": minimum, "multiplicity": len(light),
            "supports": [[hex(v), c] for v, c in sorted(counts.items())],
            "intersections": [[i, c] for i, c in sorted(overlaps.items())]}


def signed_group(code):
    require(code.n <= 9, "literal signed closure exceeds the small physical cohort")
    signed = code.to_stabilizer() if isinstance(code, CSSCode) else code
    group = {Pauli(0, 0)}
    for generator in signed.generators:
        group |= {p * generator for p in group}
    require(len(group) == 1 << (code.n-code.k) and all(p.is_hermitian for p in group),
            "literal signed group size or phase differs")
    return group


def full_profile(code):
    group = signed_group(code)
    return _summarize(code.n, code.k, [p.x | p.z for p in group if p.weight])


def local_transform(code):
    """Apply alternating single-site H and S gates, Z on site zero, then reverse sites."""
    signed = code.to_stabilizer() if isinstance(code, CSSCode) else code
    generators = []
    for word in signed.generators:
        x = z = 0
        phase = word.phase
        for i in range(code.n):
            a, b = (word.x >> i) & 1, (word.z >> i) & 1
            if i % 2:
                phase += a
                b ^= a
            else:
                phase += 2*a*b
                a, b = b, a
            if not i:
                phase += 2*a
            x |= a << (code.n-1-i)
            z |= b << (code.n-1-i)
        generators.append(Pauli(x, z, phase))
    return StabilizerCode(code.n, tuple(generators))


def rotated_sectors(code):
    """Rotate the unnormalized projector by a non-Clifford product, in exact arithmetic.

    On each site use Rz Rx with cosines 3/5 and 5/13. In I,X,Y,Z order
    the columns below are the images of the Pauli letters, scaled by 65.
    """
    require(code.n <= 5, "Pauli-coordinate rotation is limited to five sites")
    columns = ((65, 0, 0, 0), (0, 39, 52, 0), (0, -20, 15, 60), (0, 48, -36, 25))
    terms, before = Counter(), Counter()
    for p in signed_group(code):
        before[p.x | p.z] += 1
        minus = (p.phase - (p.x & p.z).bit_count()) % 4 == 2
        partial = {(): -1 if minus else 1}
        for i in range(code.n):
            x, z = (p.x >> i) & 1, (p.z >> i) & 1
            image = columns[(0, 1, 3, 2)[x+2*z]]
            partial = {(*letters, j): coeff*c for letters, coeff in partial.items()
                       for j, c in enumerate(image) if c}
        terms.update(partial)
    after = Counter()
    for letters, coefficient in terms.items():
        mask = sum(1 << i for i, letter in enumerate(letters) if letter)
        after[mask] += coefficient**2
    require(after == {mask: value*65**(2*code.n) for mask, value in before.items()},
            "product rotation changed a support's squared coefficient sum")
    return {"support_sectors": len(before), "nonzero_coefficients": sum(c != 0 for c in terms.values())}


def _a3_minimum(rows):
    require(len(xor_basis(rows[:21])) == len(xor_basis(rows)) == 21, "unexpected A3 check rank")
    light = []

    def visit(i, word):
        if i == 21:
            if word and word.bit_count() <= 8:
                light.append(word)
            return
        visit(i+1, word)
        visit(i+1, word ^ rows[i])

    visit(0, 0)
    require(sorted(light) == sorted(rows) and all(v.bit_count() == 8 for v in light),
            "raw A3 rows differ from the full set of pure minimum stabilizers")
    return light


def a3_profile(code, first_columns):
    """Check every pure span word and compare the minimum operators to the raw rows."""
    hx, hz = paper_rows(24, *first_columns)
    require((code.hx.rows, code.hz.rows) == (hx, hz), "A3 first columns differ from ordered physical rows")
    x, z = _a3_minimum(hx), _a3_minimum(hz)
    # A mixed minimum of weight eight requires identical, minimum X and Z supports.
    require(set(x).isdisjoint(z), "A3 has a mixed minimum")
    return _summarize(48, 6, x+z)
