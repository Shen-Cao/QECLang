"""Distance through weight three from literal ordered rows, without cyclic symmetry."""
from itertools import combinations
from math import comb

from benchmark_binomial_distance import require
from cyclic_quotient.physical_oracle import Sector, combine, eliminate, literal_rows, pack, paper_rows, sites, xor_basis


MAX_ORDER = 450
WHOLE_SPAN_ORDER = 6


def _syndrome_zero_words(own, other):
    """Visit each zero-syndrome support of size 1, 2 or 3 exactly once."""
    n = 2*len(own)
    if len(own) <= WHOLE_SPAN_ORDER:
        for w in (1, 2, 3):
            for choice in combinations(range(n), w):
                word = sum(1 << j for j in choice)
                if all((word & row).bit_count() % 2 == 0 for row in other):
                    yield word
        return

    columns = [0]*n
    for i, row in enumerate(other):
        for j in sites(row):
            columns[j] |= 1 << i
    index = {}
    for i, col in enumerate(columns):
        index.setdefault(col, []).append(i)
        if not col:
            yield 1 << i
    for i, j in combinations(range(n), 2):
        pair = columns[i] ^ columns[j]
        if not pair:
            yield (1 << i) | (1 << j)
        for k in index.get(pair, ()):
            if k > j:
                yield (1 << i) | (1 << j) | (1 << k)


def _sector(own, opposite):
    if len(own) <= WHOLE_SPAN_ORDER:
        span = {0}
        for row in own:
            span |= {r ^ row for r in span}
        rank = len(span).bit_length()-1
        stabilizer = span.__contains__
    else:
        pivots = xor_basis(own)
        rank = len(pivots)

        def stabilizer(word):
            return eliminate(pivots, word)[0] == 0

    counts = {"stabilizer": [0, 0, 0], "logical": [0, 0, 0]}
    best = None
    for word in _syndrome_zero_words(own, opposite):
        weight = word.bit_count()
        is_boundary = stabilizer(word)
        counts["stabilizer" if is_boundary else "logical"][weight-1] += 1
        if not is_boundary and (best is None or weight < best.bit_count()):
            best = word
    return {"rank": rank, **counts, "minimum_through_three": None if best is None else best.bit_count(),
            "first_minimizer": None if best is None else list(sites(best))}


def reference(order, a, b, *, published=None):
    """Use actual first-column data for the published cases and check its native convention."""
    require(1 <= order <= MAX_ORDER, "order exceeds finite physical comparison")
    hx, hz = literal_rows(order, a, b)
    if published:
        original = paper_rows(order, *published)
        require((hx, hz) == original, "paper's first columns disagree with the row-site convention")
        hx, hz = original
    require(all((x & z).bit_count() % 2 == 0 for x in hx for z in hz), "noncommuting physical rows")
    x, z = _sector(hx, hz), _sector(hz, hx)
    k = 2*order-x["rank"]-z["rank"]
    require(x["minimum_through_three"] == z["minimum_through_three"], "physical sector minima differ")
    require(k or x["minimum_through_three"] is None, "logical witness at k=0")
    return {"n": 2*order, "k": k, "x": x, "z": z,
            "method": "direct" if order <= WHOLE_SPAN_ORDER else "syndrome_index",
            "supports_per_sector": [comb(2*order, w) for w in (1, 2, 3)]}


def check_evidence(order, a, b, result):
    """Check actual Z generator sums and the attained upper by binary row reduction."""
    if not result["k"]:
        return None
    hx, hz = literal_rows(order, a, b)
    for w, layer in enumerate(result["proof"]["layers"], 1):
        for obligation in layer:
            word = pack(obligation["sites"], 2*order)
            multiplier = int(obligation["multiplier"], 16)
            require(word.bit_count() == w and multiplier.bit_length() <= order and combine(hz, multiplier) == word,
                    "stabilizer proof does not reconstruct its physical support")
    chart = result["chart_certificate"]["sectors"]["z"]
    witness = result["proof"]["witness"]
    if witness is None:
        word = int(chart["t_prime"], 16) | (int(chart["s_prime"], 16) << order)
    else:
        word = pack(witness["sites"], 2*order)
        space = Sector(order, hz, hx, chart, None)
        require(space.decode(word) == (0, witness["coordinates"]) and
                space.check_boundary(word, witness["coordinates"], witness["multiplier"]),
                "logical coordinates or boundary do not reconstruct the physical word")
    require(word.bit_count() == result["upper_bound"] and word.bit_length() <= 2*order and
            all((word & r).bit_count() % 2 == 0 for r in hx) and eliminate(xor_basis(hz), word)[0],
            "attained upper is not a physical logical of the claimed weight")
    return list(sites(word))
