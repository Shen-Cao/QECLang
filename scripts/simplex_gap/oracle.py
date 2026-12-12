"""Exhaustive binary checks on small simplex × repetition products.

One unit of max_words purchases one Gray index (including its affine
translate), support, or projected lift. Matrix setup is independently
bounded by the six allowed shapes, with at most 67 physical columns.
"""
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations, product
from math import comb

from qeclang.constructions import hypergraph_product, repetition_check
from qeclang.constructions.simplex import simplex_check


@dataclass
class _Budget:
    limit: int
    used: int = 0

    def reserve(self, amount):
        if amount > self.limit - self.used:
            raise ValueError("simplex oracle exceeds max_words")
        self.used += amount


def _solve(rows, width, rhs=0):
    """Gauss-Jordan row basis, kernel basis and one solution of Hx = rhs."""
    matrix = [word | (((rhs >> i) & 1) << width) for i, word in enumerate(rows)]
    pivots, free = [], []
    for j in range(width):
        i, bit = len(pivots), 1 << j
        hit = next((k for k in range(i, len(matrix)) if matrix[k] & bit), None)
        if hit is None:
            free.append(bit)
            continue
        matrix[i], matrix[hit] = matrix[hit], matrix[i]
        for k, row in enumerate(matrix):
            if k != i and row & bit:
                matrix[k] ^= matrix[i]
        pivots.append(bit)
    if any(matrix[len(pivots):]):
        raise ArithmeticError("infeasible affine syndrome")
    basis = [row & ((1 << width)-1) for row in matrix[:len(pivots)]]

    def solve(bit):
        return sum(p for p, row in zip(pivots, matrix) if row & bit)

    return basis, [bit | solve(bit) for bit in free], solve(1 << width)


def _reduce(word, basis):
    for row in basis:
        if word & (row & -row):
            word ^= row
    return word


def _span(basis, budget):
    count = 1 << len(basis)
    budget.reserve(count)
    word = 0
    yield word
    for j in range(1, count):
        word ^= basis[(j & -j).bit_length()-1]
        yield word


def _syndrome(matrix, word):
    return sum(((row & word).bit_count() & 1) << i for i, row in enumerate(matrix))


def _scan(kernel, stabilizers, offset, width, budget):
    """Sweep a kernel and its translate, updating a quotient tag in parallel."""
    tagged = [row | (_reduce(row, stabilizers) << width) for row in kernel]
    mask = (1 << width)-1
    distance = minimum = width + 1
    count, classes = 0, set()
    for value in _span(tagged, budget):
        word, tag = value & mask, value >> width
        if tag:
            distance = min(distance, word.bit_count())
        weight = (word ^ offset).bit_count()
        if weight < minimum:
            minimum, count = weight, 0
            classes.clear()
        if weight == minimum:
            count += 1
            classes.add(tag)
    return distance, minimum, count, len(classes)


def _first_logical(checks, stabilizers, width, budget):
    for weight in range(1, width+1):
        budget.reserve(comb(width, weight))
        found = False
        for support in combinations(range(width), weight):
            word = sum(1 << j for j in support)
            if not _syndrome(checks, word) and _reduce(word, stabilizers):
                found = True
        if found:
            return weight
    raise ArithmeticError("no X logical")


def _projected_scan(code, kernel, stabilizers, offset, target, n, b, budget):
    """Exhaust all lifts attaining the disjoint-block parity lower bound."""
    blocks = [((1 << b)-1) << (j*b) for j in range(n)]
    image, _, _ = _solve([_syndrome(blocks, row) for row in kernel], n)
    if (any(_syndrome(blocks, row) for row in stabilizers)
            or len(image) + len(stabilizers) != len(kernel)):
        raise ArithmeticError("projection does not separate logical classes")
    affine = _syndrome(blocks, offset)
    projected = list(_span(image, budget))

    def lifts(shift, syndrome):
        words = [v ^ shift for v in projected if syndrome or v]
        lower = min(v.bit_count() for v in words)
        best = [v for v in words if v.bit_count() == lower]
        budget.reserve(len(best) * b**lower)
        count = classes = 0
        for v in best:
            active = [i*b for i in range(n) if v & (1 << i)]
            prior = count
            for choice in product(range(b), repeat=lower):
                word = sum(1 << (base+j) for base, j in zip(active, choice, strict=True))
                if _syndrome(code.hx.rows, word) == syndrome:
                    count += 1
            classes += count > prior
        if not count:
            raise ArithmeticError("projected lower bound not attained")
        return lower, count, classes

    distance, _, _ = lifts(0, 0)
    return distance, *lifts(affine, target)


def _prices(basis, sample, n, b, full, budget):
    """Enumerate every first-slice pattern of a violated combined row."""
    first = sum(1 << (i*b) for i in range(n))
    rows = basis if full else _solve([row & first for row in basis], n*b)[0]
    masks = {row & first for row in _span(rows, budget) if (row & sample).bit_count() & 1}
    least = min(v.bit_count() for v in masks)
    lines = [v for v in masks if v.bit_count() == least]
    loads = [sum((v >> (i*b)) & 1 for v in lines) for i in range(n)]
    for v in lines:
        extended = v * ((1 << b)-1)
        if _reduce(extended, basis) or not (extended & sample).bit_count() & 1:
            raise ArithmeticError("invalid repeated price row")
    ratio = Fraction(len(lines), max(loads))
    if ratio != Fraction(n, least):
        raise ArithmeticError("primal and dual price bounds differ")
    return dict(row_method="full_span" if full else "projected_span",
                violated_projections=len(masks), projected_weight=least, line_count=len(lines),
                capacity=max(loads), price_ratio=[ratio.numerator, ratio.denominator])


def oracle(m, length, *, max_words=1_000_000):
    """Check the small products without using analytical parameter or gap formulas."""
    if type(m) is not int or m not in (2, 3, 4) or type(length) is not int or length not in (2, 3):
        raise ValueError("expected m in 2..4 and repetition length in 2..3")
    # The seed has n-m rows and n columns, so even the first sweep visits at least 2**m states.
    if type(max_words) is not int or not 1 << m <= max_words < 2**63:
        raise ValueError("max_words must be a bounded integer covering at least the seed kernel")
    budget = _Budget(max_words)
    a = simplex_check(m)
    n, b = a.ncols, length
    code = hypergraph_product(a, repetition_check(b))
    original, linear, solution = _solve(a.rows, n, (1 << a.nrows)-1)
    seed = _scan(linear, [], solution, n, budget)
    target = sum(1 << (i*b) for i in range(a.nrows))
    sample = sum(((solution >> i) & 1) << (i*b) for i in range(n))
    if _syndrome(code.hx.rows, sample) != target:
        raise ArithmeticError("first-slice syndrome mismatch")
    hx, zs, offset = _solve(code.hx.rows, code.n, target)
    hz, xs, _ = _solve(code.hz.rows, code.n)
    prices = _prices(hx, sample, n, b, m < 4, budget)
    if m < 4:
        dx = _scan(xs, hx, 0, code.n, budget)[0]
        x_method = "kernel"
    else:
        dx = _first_logical(code.hz.rows, hx, code.n, budget)
        x_method = "weight_layers"
    if 1 << len(zs) <= max_words - budget.used:
        dz, weight, count, classes = _scan(zs, hz, offset, code.n, budget)
        z_method = "kernel"
    else:
        dz, weight, count, classes = _projected_scan(code, zs, hz, offset, target, n, b, budget)
        z_method = "projected_lifts"
    numerator, denominator = prices["price_ratio"]
    return dict(schema="qeclang.simplex_gap_oracle.v1", m=m, length=b, n=code.n, k=code.n-len(hx)-len(hz),
                rank_x=len(hx), rank_z=len(hz), d_x=dx, d_z=dz, minimum_weight=weight,
                multiplicity=count, logical_classes=classes, x_method=x_method, z_method=z_method,
                parity_available=not _reduce((1 << code.n)-1, hx), words=budget.used,
                obstruction_even_with_parity=numerator <= (weight-2)*denominator,
                seed=dict(n=n, rank=len(original), distance=seed[0], minimum_weight=seed[1], multiplicity=seed[2]),
                **prices)
