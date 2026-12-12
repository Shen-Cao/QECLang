"""Group single supports by simultaneous divisibility by all irreducible powers."""
from itertools import combinations

from qeclang.algebra.polynomial import WorkLimitExceeded, factor_squarefree, poly_mul
from .model import admit, check_groups, histogram_bits


def _prepare(spec, budget, limits):
    order = spec.order
    multiplicity = order & -order
    odd = order // multiplicity
    # Each power p^i contributes i deg(p) bits plus a guard bit. At most
    # order guards occur, since the distinct factor degrees sum to odd.
    remaining = limits.max_bits - histogram_bits(spec, limits)
    width_bound = order*(multiplicity + 1)//2 + order
    workspace = max(4*odd*odd + 4*odd, (order+5)*width_bound + 2*order*(order+1))
    if workspace > remaining:
        raise WorkLimitExceeded("polynomial factor and remainder tables exceed max_bits")
    factors = factor_squarefree((1 << odd) | 1, max_degree=limits.max_order, budget=budget).factors
    budget.charge(order * len(factors) * multiplicity)
    columns = [0]*order
    shift = guard = low = 0
    slots = []
    for factor in factors:
        power = 1
        for _ in range(multiplicity):
            power = poly_mul(power, factor, budget=budget)
            degree = power.bit_length() - 1
            leading = 1 << degree
            slots.append((shift + degree, factor))
            guard |= leading << shift
            low |= 1 << shift
            residue = 1
            for site in range(order):
                columns[site] |= residue << shift
                residue <<= 1
                if residue & leading:
                    residue ^= power
            shift += degree + 1
    return columns, slots, guard, low, (remaining - workspace)//shift


def _signatures(weight, population, columns, guard, low, capacity, limits):
    groups = {}
    choices = combinations(range(1, len(columns)), weight-1) if weight else ((),)
    fixed = columns[0] if weight else 0
    for tail in choices:
        residues = fixed
        for site in tail:
            residues ^= columns[site]
        # In each field, set the guard and subtract one. Only zero
        # residues lose the guard, and no borrow can cross a field.
        signature = guard & ~((guard | residues) - low)
        if signature not in groups:
            if len(groups) >= limits.max_groups:
                raise WorkLimitExceeded("seed histogram exceeds max_groups")
            if len(groups) >= capacity:
                raise WorkLimitExceeded("packed residue signatures exceed max_bits")
        groups[signature] = groups.get(signature, 0) + 1
    if sum(groups.values()) != population:
        raise ArithmeticError("unexpected fixed-weight traversal size")
    return groups


def _decode(histogram, slots, budget):
    counts = {}
    budget.charge(len(histogram)*len(slots))
    for signature, amount in histogram.items():
        polynomial = 1
        for bit, factor in slots:
            if signature >> bit & 1:
                polynomial = poly_mul(polynomial, factor, budget=budget)
        if polynomial in counts:
            raise ArithmeticError("nonunique polynomial factor signature")
        counts[polynomial] = amount
    return counts


def factor_counts(spec, budget, limits):
    """Compute the three anchored histograms with no full support-pair loop."""
    populations = admit(spec, budget, limits)
    columns, slots, guard, low, capacity = _prepare(spec, budget, limits)
    tables = {}
    for weight, count in populations.items():
        table = _signatures(weight, count, columns, guard, low, capacity, limits)
        tables[weight] = table
        capacity -= len(table)
    left, right = tables[spec.weight_a], tables[spec.weight_b]
    check_groups(left, right, budget, limits)
    pairs = {}
    for a, count_a in left.items():
        for b, count_b in right.items():
            common = a & b
            if common not in pairs:
                if len(pairs) >= limits.max_groups:
                    raise WorkLimitExceeded("pair histogram exceeds max_groups")
                if len(pairs) >= capacity:
                    raise WorkLimitExceeded("pair signatures exceed max_bits")
            pairs[common] = pairs.get(common, 0) + count_a*count_b
    decoded = {w: _decode(t, slots, budget) for w, t in tables.items()}
    return decoded[spec.weight_a], decoded[spec.weight_b], _decode(pairs, slots, budget)
