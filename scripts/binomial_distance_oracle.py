"""Literal CSS rows, finite stabilizer spans and physical supports for the small binomial census."""
from itertools import combinations


def literal_binary_css(order, a, b):
    if (type(order) is not int or not 2 <= order <= 18
            or any(len(s) != 2 or not all(type(i) is int and 0 <= i < order for i in s)
                   or s[0] >= s[1] for s in (a, b))):
        raise ValueError("census requires two canonical distinct terms in each seed and order 2..18")

    def rows(left, right):
        return [sum(1 << ((i + x) % order) for x in left)
                | sum(1 << (order + (i - x) % order) for x in right) for i in range(order)]

    hx, hz = rows(a, b), rows(b, a)
    if any((x & z).bit_count() % 2 for x in hx for z in hz):
        raise ArithmeticError("literal CSS checks failed commutation")
    n, limit = 2 * order, 750_000
    through = n if order <= 8 else 6
    result = {}
    for label, same, opposite in (("x", hx, hz), ("z", hz, hx)):
        span, xors = {0}, 0
        for row in same:
            if row not in span:
                xors += len(span)
                span |= {word ^ row for word in span}
        columns = [sum(((row >> j) & 1) << i for i, row in enumerate(opposite)) for j in range(n)]
        tested, lower, logical = 0, 1, None
        for w in range(1, through + 1):
            for sites in combinations(range(n), w):
                if tested == limit:
                    break
                tested += 1
                syndrome = 0
                for j in sites:
                    syndrome ^= columns[j]
                if syndrome == 0:
                    word = sum(1 << j for j in sites)
                    if word not in span:
                        logical = word
                        break
            else:
                lower = w + 1
                continue
            break
        result[label] = {"rank": len(span).bit_length() - 1, "span_xors": xors,
                         "status": "exact" if logical is not None else "incomplete", "lower": lower,
                         "upper": logical.bit_count() if logical is not None else None,
                         "witness": hex(logical) if logical is not None else None, "candidates": tested}
    return {"method": "literal_rows_explicit_stabilizer_spans", "n": n, "k": n-result["x"]["rank"]-result["z"]["rank"],
            "sectors": result, "candidate_limit": limit, "weight_limit": through}
