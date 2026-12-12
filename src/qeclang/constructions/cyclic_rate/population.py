"""Translate exact common gcds into k counts and a cover by realizable divisors."""
from collections import Counter

from qeclang.algebra.polynomial import poly_mod


def _scale(count, order, *weights):
    numerator, denominator = count, 1
    for weight in weights:
        if weight:
            numerator *= order
            denominator *= weight
    total, rem = divmod(numerator, denominator)
    if rem:
        raise ArithmeticError("cyclic translation count is not integral")
    return {"anchored": count, "total": total}


def _eligible_domains(spec, classes, budget):
    # A proper monic divisor has lower degree and is encountered first.
    minimal = []
    for polynomial in sorted(classes):
        if 2*(polynomial.bit_length()-1) < spec.min_k:
            continue
        budget.charge(len(minimal))
        if all(poly_mod(polynomial, d, budget=budget) for d in minimal):
            minimal.append(polynomial)
    domains = []
    for d in minimal:
        budget.charge(len(classes))
        count = sum(c for g, c in classes.items() if not poly_mod(g, d, budget=budget))
        domains.append({"divisor": hex(d), **_scale(count, spec.order, spec.weight_a, spec.weight_b)})
    return domains


def summarize(spec, left, right, pairs, budget):
    order = spec.order
    weights = spec.weight_a, spec.weight_b
    budget.charge(sum(len(v)*(1+len(v).bit_length()) for v in (left, right, pairs)))
    first = sum(left.values())
    second = sum(right.values())
    if first * second != sum(pairs.values()):
        raise ArithmeticError("pair counts do not partition the support product")
    dimensions = Counter()
    classes = []
    for g, count in sorted(pairs.items()):
        k = 2*(g.bit_length()-1)
        classes.append(dict(gcd=hex(g), k=k, **_scale(count, order, *weights)))
        dimensions[k] += count
    histogram = [dict(k=k, **_scale(v, order, *weights)) for k, v in sorted(dimensions.items())]
    eligible = sum(count for k, count in dimensions.items() if k >= spec.min_k)

    def seeds(counts, weight):
        return [dict(gcd=hex(g), **_scale(c, order, weight)) for g, c in sorted(counts.items())]

    return dict(supports_examined=first if spec.weight_a == spec.weight_b else first+second,
                products=len(left)*len(right), total_pairs=_scale(first*second, order, *weights)["total"],
                anchored_pairs=first*second, eligible_pairs=_scale(eligible, order, *weights)["total"],
                eligible_anchored_pairs=eligible, seed_a=seeds(left, spec.weight_a),
                seed_b=seeds(right, spec.weight_b), classes=classes, histogram=histogram,
                domains=_eligible_domains(spec, pairs, budget))
