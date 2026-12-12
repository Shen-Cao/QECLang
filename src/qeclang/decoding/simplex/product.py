"""Project binary Z syndromes and lift feasible corrections through the open chain."""
from math import prod

from qeclang.constructions.simplex import simplex_supports
from qeclang.constructions.simplex_product import simplex_product_shape
from qeclang.decoding.walsh import WalshLimitExceeded, admit_walsh, walsh_work
from .seed import decode_simplex_seed


def _split(indices, shape):
    if type(indices) not in (list, tuple) or len(indices) > shape["x_checks"]:
        raise ValueError("expected the ordered support of an X-check syndrome")
    slices, rows = {}, {}
    previous = -1
    for index in indices:
        if type(index) is not int or not previous < index < shape["x_checks"]:
            raise ValueError("syndrome indices must increase strictly within the X-check order")
        row, level = divmod(index, shape["length"])
        slices.setdefault(level, []).append(row)
        rows.setdefault(row, []).append(level)
        previous = index
    projection = [row for row, levels in rows.items() if len(levels) % 2]
    return slices, rows, projection


def _anchor(rows, projected_count, b):
    """Minimize CC weight for a projected VV word on one common slice.

    At anchor zero a row's edge bits are its prefix parities, inverted
    for an odd row. Moving the anchor from j to j+1 toggles just edge j
    on each odd row. Scan all anchor costs using these prefix changes.
    """
    changes = [0]*b
    cost = 0
    for levels in rows.values():
        odd = len(levels) % 2
        start = 0
        for i, level in enumerate(levels):
            if (i % 2) != odd:
                cost += level-start
            if odd:
                changes[level] += 1 if i % 2 == 0 else -1
            start = level
    best, price, active = 0, cost, 0
    for j in range(b-1):
        active += changes[j]
        cost += 2*active - projected_count
        if cost < price:
            best, price = j+1, cost
    return best, price


def _concentrate(projected, rows, anchor, n, b):
    support = [i*b+anchor for i in projected]
    for row, levels in rows.items():
        endpoints = sorted([*levels, anchor]) if len(levels) % 2 else levels
        offset = n*b + row*(b-1)
        for j in range(0, len(endpoints), 2):
            support.extend(range(offset+endpoints[j], offset+endpoints[j+1]))
    return support


def _check_word(shape, syndrome, correction):
    """Check the original ordered product rows using sparse incidence parity."""
    m, n, b = shape["m"], shape["n"], shape["length"]
    if (len(correction) != len(set(correction)) or
            any(not 0 <= site < shape["n_qubits"] for site in correction)):
        raise ArithmeticError("invalid physical correction support")
    sites = set(correction)
    labels = [0]*m
    for site in correction:
        if site < n*b:
            point = site//b + 1
            if point & (point-1) == 0:
                labels[point.bit_length()-1] ^= 1
    wanted = set(syndrome)
    for row, (x, y, z) in enumerate(simplex_supports(m, max_sites=n)):
        offset = n*b + row*(b-1)
        for j in range(b):
            observed = (x*b+j in sites) ^ (y*b+j in sites) ^ (z*b+j in sites)
            if j:
                observed ^= offset+j-1 in sites
            if j+1 < b:
                observed ^= offset+j in sites
            if observed != (row*b+j in wanted):
                raise ArithmeticError("lifted correction misses an ordered X check")
    return sum(flag << j for j, flag in enumerate(labels))


def decode_simplex_product(m, syndrome, length=None, *, max_sites=1_000_000,
                           max_states=1_000_000, max_work=100_000_000):
    """Decode a simplex–repetition Z error given sorted violated X-check indices.

    Sum VV slices to remove CC variables, then solve the projected simplex
    problem exactly. Lift a projected minimum at its cheapest slice and
    compare with independent minimum words on the individual slices.
    The smaller physical weight gives a verified upper bound.

    A correction with no CC sites costs at least the sum of slice minima.
    With a CC site it costs at least one more than the projected minimum,
    and w sites can then flip at most 3*w-1 checks. The minimum of these
    two lower bounds applies globally. Counts are reported only when the
    sum of slice minima meets the projected bound.

    max_sites guards product-sized scans and support storage. max_states
    is per transform, max_work covers all Walsh transforms in this call.
    Neither bounds Python object overhead or elapsed time.
    """
    if any(type(v) is not int or not 0 <= v < 2**63 for v in (max_sites, max_states, max_work)):
        raise ValueError("decoder limits must be bounded nonnegative integers")
    if type(m) is not int or (length is not None and type(length) is not int):
        raise ValueError("expected integer family parameters")
    shape = simplex_product_shape(m, length, max_sites=max_sites)
    n, b = shape["n"], shape["length"]
    options = dict(max_variables=max_sites, max_states=max_states, max_work=max_work)
    admit_walsh(n, m, **options)
    slices, rows, projection = _split(syndrome, shape)
    calls = 1 if len(slices) <= 1 else 1 + len(slices)
    work = calls*walsh_work(n, m)
    if work > max_work:
        raise WalshLimitExceeded(f"product transforms exceed max_work (requires {work})")
    policy = dict(max_sites=max_sites, max_states=max_states, max_work=max_work)
    folded = decode_simplex_seed(m, projection, **policy)
    w = folded["minimum_weight"]
    independent, ties = [], []
    for j, slice_syndrome in slices.items():
        solution = folded if calls == 1 else decode_simplex_seed(m, slice_syndrome, **policy)
        independent.extend(i*b+j for i in solution["correction"])
        ties.append(solution["multiplicity"])
    weight = len(independent)
    with_cc = max(w+1, (len(syndrome)+3)//3)
    lower = min(weight, with_cc)
    anchor, price = _anchor(rows, len(projection), b)
    if w+price < weight:
        chosen = _concentrate(folded["correction"], rows, anchor, n, b)
        method = "concentrated"
    else:
        chosen = sorted(independent)
        method = "independent_slices"
    upper = len(chosen)
    if w > weight or upper != min(w+price, weight) or lower > upper:
        raise ArithmeticError("incompatible physical lift costs")
    label = _check_word(shape, syndrome, chosen)
    count = prod(ties) if weight == w else None
    if count is not None and (count > folded["multiplicity"] or label not in folded["minimizing_labels"]):
        raise ArithmeticError("inconsistent minimum class count")
    return dict(schema="qeclang.simplex_product_decode.v1", m=m, length=b, n=shape["n_qubits"],
                status="exact" if lower == upper else "bounded", lower_bound=lower, upper_bound=upper,
                minimum_weight=upper if lower == upper else None, correction=chosen, label=label,
                projected_minimum=w, projected_labels=folded["minimizing_labels"],
                projected_multiplicity=folded["multiplicity"], projected_syndrome=projection,
                multiplicity=count, logical_classes=count, method=method, active_slices=len(slices),
                independent_weight=weight, concentrated_weight=w+price, anchor=anchor,
                positive_cc_lower=with_cc, transforms=calls, walsh_work=work)
