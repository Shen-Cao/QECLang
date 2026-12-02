"""Independent literal physical-support search for the odd-order two-term feedback cohort."""
from itertools import combinations


MAX_WEIGHT = 6
MAX_CANDIDATES = 750_000
MAX_SPAN = 1 << 18


def supports(manifest):
    order, = manifest["orders"]
    if type(order) is not int or order not in (13, 17, 19):
        raise ValueError("feedback oracle expects a fixed cohort order")
    result = []
    for name in ("a", "b"):
        matrix = manifest[name]
        if matrix["shape"] != [1, 1]:
            raise ValueError("feedback oracle expects scalar cyclic seeds")
        terms = matrix["entries"][0][0]
        if len(terms) != 2 or any(len(t) != 1 or type(t[0]) is not int or not 0 <= t[0] < order for t in terms):
            raise ValueError("feedback oracle expects two in-range exponents per seed")
        a, b = (term[0] for term in terms)
        if a >= b:
            raise ValueError("oracle requires canonical distinct exponents")
        result.append((a, b))
    return order, tuple(result)


def sector(rows, opposite_rows, order, *, through, candidate_limit):
    span, xors = {0}, 0
    for row in rows:
        if row not in span:
            if len(span) * 2 > MAX_SPAN:
                raise ValueError("explicit row-space limit exceeded")
            xors += len(span)
            span |= {word ^ row for word in span}
    sites = range(2 * order)
    columns = tuple(sum(((r >> i) & 1) << j for j, r in enumerate(opposite_rows)) for i in sites)
    witness = (1 << order) - 1
    if any((witness & r).bit_count() % 2 for r in opposite_rows) or witness in span:
        raise ValueError("whole first block failed its zero-syndrome logical check")
    tested, lower, status = 0, 1, "weight_limit"
    for weight in range(1, through + 1):
        for support in combinations(sites, weight):
            if tested == candidate_limit:
                status = "candidate_limit"
                break
            tested += 1
            signature = 0
            for i in support:
                signature ^= columns[i]
            if not signature:
                word = sum(1 << i for i in support)
                if word not in span:
                    witness, status = word, "exact"
                    break
        if status != "weight_limit":
            break
        lower = weight + 1
    return {"lower": lower, "upper": witness.bit_count(), "witness": hex(witness), "status": status,
            "rank": len(span).bit_length() - 1, "span_xors": xors, "candidates": tested}


def literal_distance(manifest, *, through=MAX_WEIGHT, candidate_limit=MAX_CANDIDATES):
    if (type(through) is not int or not 0 <= through <= MAX_WEIGHT or type(candidate_limit) is not int
            or not 0 <= candidate_limit <= MAX_CANDIDATES):
        raise ValueError("literal oracle exceeds the fixed search limits")
    order, (a, b) = supports(manifest)

    def rows(left, right):
        return [sum(1 << ((i + t) % order) for t in left)
                | sum(1 << (order + (i - t) % order) for t in right) for i in range(order)]

    x, z = rows(a, b), rows(b, a)
    if any((rx & rz).bit_count() % 2 for rx in x for rz in z):
        raise ValueError("literal X and Z checks do not commute")
    result = {name: sector(rows, opposite, order, through=through, candidate_limit=candidate_limit)
              for name, rows, opposite in (("x", x, z), ("z", z, x))}
    return {"k": 2 * order - sum(s["rank"] for s in result.values()), "sectors": result,
            "pauli": [min(s[key] for s in result.values()) for key in ("lower", "upper")]}
