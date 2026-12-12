"""Literal support pairs and a physical cyclic-row oracle for the focal cases."""
from collections import Counter
from itertools import combinations, product
from math import comb

from benchmark_binomial_distance import require
from cyclic_domain.oracle import remainder
from cyclic_quotient.physical_oracle import paper_rows
from qeclang.experiments.study import _candidate


def _gcd(x, y):
    while y:
        x, y = y, remainder(x, y)
    return x


def _supports(order, weight):
    for s in combinations(range(order), weight):
        yield s, _gcd((1 << order) | 1, sum(1 << j for j in s)), not s or s[0] == 0


def literal(spec):
    """Count every ordered support pair and check both native ranks."""
    n = spec.order
    require(n <= 6, "binary rate oracle exceeds order six")
    left, right = list(_supports(n, spec.weight_a)), list(_supports(n, spec.weight_b))
    total, anchored = Counter(), Counter()
    for (s, a, x), (t, b, y) in product(left, right):
        g = _gcd(a, b)
        lift = _candidate(tuple(sorted(-i % n for i in s)), t, n)
        code = lift.lower(max_sites=12, max_bits=180, max_blocks=4)
        require((code.hx.rows, code.hz.rows) == paper_rows(n, s, t), "native presentation differs from first columns")
        require(code.hx.rank() == code.hz.rank() == n-g.bit_length()+1, "native rank differs from exact common gcd")
        total[g] += 1
        if x and y:
            anchored[g] += 1

    def counts(terms):
        return Counter(g for _, g, _ in terms), Counter(g for _, g, anchored in terms if anchored)

    return counts(left), counts(right), (total, anchored)


def _row_generator(word, order, mask):
    """Recover the monic generator as the lowest-degree nonzero row in the cyclic span."""
    pivots = [0]*(order+1)
    for _ in range(order):
        row = word
        while row and pivots[row.bit_length()]:
            row ^= pivots[row.bit_length()]
        if not row:
            # A dependent next shift makes the span closed under all further shifts.
            break
        pivots[row.bit_length()] = row
        word = ((word << 1) & mask) | (word >> (order-1))
    return next(v for v in pivots if v)


def focal(spec):
    """Compute each seed orbit once and count its distinct anchored and unrestricted translates."""
    n, weight = spec.order, spec.weight_a
    require(weight == spec.weight_b and (n, weight) in ((24, 4), (63, 5)), "not a focal weight")
    mask = (1 << n)-1
    total, anchored = Counter(), Counter()
    for tail in combinations(range(1, n), weight-1):
        word = 1
        for site in tail:
            word |= 1 << site
        rotations, period = {word}, n
        for site in tail:
            image = (word >> site) | ((word << (n-site)) & mask)
            if image < word:
                break
            if image == word:
                period = min(period, site)
            rotations.add(image)
        else:
            generator = _row_generator(word, n, mask)
            anchored[generator] += len(rotations)
            total[generator] += period
    require(sum(anchored.values()) == comb(n-1, weight-1) and sum(total.values()) == comb(n, weight),
            "incomplete single-support orbit enumeration")

    def pairs(hist):
        result = Counter()
        for i, a in hist.items():
            for j, b in hist.items():
                result[_gcd(i, j)] += a*b
        return result

    seeds = total, anchored
    return seeds, seeds, (pairs(total), pairs(anchored))


def cover(classes, min_k):
    """Count the union by exact gcd, including overlaps and proper multiples."""
    eligible = [g for g in classes if 2*(g.bit_length()-1) >= min_k]
    minimal = [d for d in eligible if all(remainder(d, g) for g in eligible if g != d)]
    sizes, counts = Counter(), Counter()
    for g in eligible:
        domains = [d for d in minimal if not remainder(g, d)]
        require(domains, "an eligible gcd lies outside the proposed cover")
        for d in domains:
            sizes[d] += classes[g]
        counts["union"] += classes[g]
        if len(domains) > 1:
            counts["overlap"] += classes[g]
        if g not in minimal:
            counts["proper_multiples"] += classes[g]
    counts["domain_sum"] = sum(sizes.values())
    return sizes, counts
