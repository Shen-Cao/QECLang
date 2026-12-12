"""Literal divisibility, single-support enumeration and ordered binary rank checks."""
from itertools import combinations, product
from math import comb

from benchmark_binomial_distance import require
from cyclic_quotient.physical_oracle import paper_rows


def remainder(word, divisor):
    while word and word.bit_length() >= divisor.bit_length():
        word ^= divisor << (word.bit_length() - divisor.bit_length())
    return word


def small_specs(order):
    """Visit every monic factor and both site-zero conventions at an order <= 6."""
    require(1 <= order <= 6, "small support census exceeds order six")
    for g in range(1, 2 << order, 2):
        if remainder((1 << order) | 1, g):
            continue
        for anchored in (False, True):
            sets = []
            for w in range(order + 1):
                legal = [s for s in combinations(range(order), w) if (not anchored or not s or s[0] == 0)
                         and remainder(sum(1 << x for x in s), g) == 0]
                sets.append(legal)
            for i, j in product(range(order + 1), repeat=2):
                yield (order, g, i, j, anchored), sets[i], sets[j]


def published_index(order, divisor, left, right):
    """Count every anchored single support literally. Never form the pair population."""
    w = len(left)
    require(w == len(right) and w in (4, 5) and 0 < order <= 450, "outside the published support census")
    population = comb(order-1, w-1)
    require(population <= 15_000_000, "published support population exceeds the oracle cap")
    residues = [remainder(1 << i, divisor) for i in range(order)]
    count, positions = 0, {}
    for tail in combinations(range(1, order), w-1):
        total = residues[0] ^ residues[tail[0]] ^ residues[tail[1]] ^ residues[tail[2]]
        if w == 5:
            total ^= residues[tail[3]]
        if total:
            continue
        support = (0, *tail)
        if support in (left, right):
            positions[support] = count
        count += 1
    require(left in positions and right in positions, "published support failed literal divisibility")
    return {"single_supports_visited": population, "count": count, "rank_s": positions[left],
            "rank_t": positions[right], "index": positions[left]*count+positions[right]}


def physical(lift, order, left, right):
    code = lift.lower(max_sites=1024, max_bits=1_400_000, max_blocks=4)
    require((code.hx.rows, code.hz.rows) == paper_rows(order, left, right),
            "native checks do not reproduce literal first columns")
    rx, rz = code.hx.rank(), code.hz.rank()
    return {"rank_x": rx, "rank_z": rz, "n": code.n, "k": code.n-rx-rz}
