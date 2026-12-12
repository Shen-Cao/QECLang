"""Exact minimum-weight decoding for the ordered simplex path checks."""
from qeclang.constructions.simplex import _admit, _triples
from qeclang.decoding.walsh import admit_walsh, affine_weights


def _length(m, max_sites):
    if type(max_sites) is not int or not 0 <= max_sites < 2**63:
        raise ValueError("max_sites must be a bounded nonnegative integer")
    if type(m) is not int:
        raise ValueError("m must be an integer")
    _admit(m, max_sites)
    return (1 << m)-1


def solve_offset(m, syndrome, *, max_sites=1_000_000):
    """Solve Au = syndrome with zero values on the power-of-two labels.

    The syndrome lists violated row indices in increasing order. Each path
    starts at a fresh power of two. Its edge difference belongs to a lower
    layer, so the known endpoint determines the next endpoint by one XOR.
    """
    n = _length(m, max_sites)
    if type(syndrome) not in (list, tuple) or len(syndrome) > n-m:
        raise ValueError("expected a list or tuple of violated seed row indices")
    prior = -1
    for index in syndrome:
        if type(index) is not int or not prior < index < n-m:
            raise ValueError("violated seed row indices must be in range and strictly increasing")
        prior = index

    offset = bytearray(n)
    violations = iter(syndrome)
    next_row = next(violations, None)
    tail = -1
    for i, (difference, left, right) in enumerate(_triples(m)):
        start, end = (right, left) if right == tail else (left, right)
        if start != tail and start & (start+1):
            raise ArithmeticError("simplex path must start on a power-of-two label")
        offset[end] = offset[start] ^ offset[difference] ^ (next_row == i)
        if next_row == i:
            next_row = next(violations, None)
        tail = end
    return offset


def decode_simplex_seed(m, syndrome, *, max_sites=1_000_000, max_states=1_000_000, max_work=20_000_000):
    """Return the weight of every solution and the first minimizing correction.

    Label a adds the linear evaluation j ↦ parity(a & (j+1)) to the offset.
    The site and state limits bound the linear scans and result lengths.
    The work limit applies to the Walsh transform and its input and output.
    """
    n = _length(m, max_sites)
    policy = dict(max_variables=max_sites, max_states=max_states, max_work=max_work)
    admit_walsh(n, m, **policy)
    offset = solve_offset(m, syndrome, max_sites=max_sites)
    costs = affine_weights(offset, range(1, n+1), m, **policy)
    minimum = min(costs)
    labels = [label for label, cost in enumerate(costs) if cost == minimum]
    chosen = labels[0]
    correction = [i for i, bit in enumerate(offset) if bit ^ ((chosen & (i+1)).bit_count() & 1)]
    return dict(schema="qeclang.simplex_seed_decode.v1", status="exact", m=m, n=n,
                offset_support=[i for i, bit in enumerate(offset) if bit],
                costs=list(costs), minimum_weight=minimum, minimizing_labels=labels,
                correction=correction, multiplicity=len(labels))


__all__ = ["solve_offset", "decode_simplex_seed"]
