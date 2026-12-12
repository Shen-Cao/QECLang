"""Exact minimum-weight product Z decoding across an open repetition chain."""
from qeclang.constructions.simplex import simplex_supports
from qeclang.constructions.simplex_product import simplex_product_shape
from qeclang.decoding.walsh import WalshLimitExceeded
from .product import _check_word, _split


def _valid_limits(max_sites, max_states, max_work, max_bits, max_count_bits):
    for value in (max_sites, max_states, max_work, max_bits, max_count_bits):
        if type(value) is not int or not 0 <= value < 2**63:
            raise ValueError("trellis limits must be nonnegative bounded integers")
    if max_count_bits > 4096:
        raise ValueError("max_count_bits must not exceed 4096")


def admit_trellis(m, length=None, *, max_sites=1_000_000, max_states=1_000_000,
                   max_work=100_000_000, max_bits=64_000_000, max_count_bits=4096):
    """Preflight both live layers, path masks, tie counts and logical-label sets."""
    _valid_limits(max_sites, max_states, max_work, max_bits, max_count_bits)
    if type(m) is not int or m < 2 or (length is not None and (type(length) is not int or length < 2)):
        raise ValueError("expected integer family parameters at least two")
    try:
        shape = simplex_product_shape(m, length, max_sites=max_sites)
    except ValueError as exc:
        raise WalshLimitExceeded("trellis product exceeds max_sites") from exc
    n, r, b, sites = (shape[k] for k in ("n", "seed_rows", "length", "n_qubits"))
    if r >= max_states.bit_length():
        raise WalshLimitExceeded("trellis state space exceeds max_states")
    states = 1 << r
    work = b*(n+1)*states
    if work > max_work:
        raise WalshLimitExceeded(f"trellis exceeds max_work (requires {work})")
    if not max_count_bits:
        raise WalshLimitExceeded("trellis needs at least one bit in max_count_bits")
    # Each VV assignment determines at most one outgoing CC mask at each cut.
    width = min(max_count_bits, n*b+1)
    cell = sites + sites.bit_length() + width + (n+1)
    bits = 2*states*cell + n*r + b*r + m*(n+1)
    if bits > max_bits:
        raise WalshLimitExceeded(f"trellis exceeds max_bits (requires {bits})")
    return dict(shape=shape, states=states, work=work, payload_bits=bits, count_bits=width)


def _columns(shape):
    n = shape["n"]
    columns = [0]*n
    for row, support in enumerate(simplex_supports(shape["m"], max_sites=n)):
        for i in support:
            columns[i] |= 1 << row
    return columns


def _swaps(m, n):
    """Masks of logical labels with the given basis bit clear."""
    return {q-1: (q, sum(((1 << q)-1) << i for i in range(0, n+1, 2*q)))
            for q in (1 << j for j in range(m))}


def _advance(layer, column, bit, swap, count_bits):
    """Process one VV bit by comparing skip and take for every partial syndrome.

    Each cell holds weight, path count, a set of logical labels as a bit
    mask, and a representative in sweep order. The paths in the two
    branches are disjoint but their labels may overlap.
    """
    updated = [None]*len(layer)
    for mask, skip in enumerate(layer):
        take = layer[mask ^ column]
        if take is None or (skip is not None and skip[0] < take[0]+1):
            updated[mask] = skip
            continue
        cost, count, labels, path = take
        if swap is not None:
            q, low = swap
            labels = ((labels & low) << q) | ((labels >> q) & low)
        if skip is None or cost+1 < skip[0]:
            updated[mask] = (cost+1, count, labels, path | bit)
        else:
            count += skip[1]
            if count.bit_length() > count_bits:
                raise WalshLimitExceeded("trellis multiplicity exceeds max_count_bits")
            updated[mask] = (skip[0], count, labels | skip[2], skip[3])
    return updated


def _physical(path, n, r, b):
    support = []
    while path:
        bit = path & -path
        j, i = divmod(bit.bit_length()-1, n+r)
        if i < n:
            support.append(i*b+j)
        else:
            if j == b-1:
                raise ArithmeticError("CC bit after the last slice")
            support.append(n*b + (i-n)*(b-1) + j)
        path ^= bit
    return sorted(support)


def _edges(layer, target, shift):
    updated = [None]*len(layer)
    for state, cell in enumerate(layer):
        if cell is not None:
            outgoing = state ^ target
            cost, count, labels, path = cell
            updated[outgoing] = (cost + outgoing.bit_count(), count, labels, path | (outgoing << shift))
    return updated


def decode_simplex_trellis(m, syndrome, length=None, *, max_sites=1_000_000, max_states=1_000_000,
                           max_work=100_000_000, max_bits=64_000_000, max_count_bits=4096):
    """Compute a minimum and every tied logical class on any admitted syndrome.

    The state is the r-bit incoming CC mask. During one slice each selected
    VV site toggles its seed column. The slice syndrome then determines
    the outgoing edge mask. No edge leaves the final slice.
    """
    policy = admit_trellis(m, length, max_sites=max_sites, max_states=max_states,
                           max_work=max_work, max_bits=max_bits, max_count_bits=max_count_bits)
    shape = policy["shape"]
    n, r, b = shape["n"], shape["seed_rows"], shape["length"]
    slices, _, _ = _split(syndrome, shape)
    columns = _columns(shape)
    swaps = _swaps(m, n)
    layer = [None]*policy["states"]
    layer[0] = (0, 1, 1, 0)
    for j in range(b):
        base = j*(n+r)
        target = sum(1 << i for i in slices.get(j, ()))
        for i, column in enumerate(columns):
            layer = _advance(layer, column, 1 << (base+i), swaps.get(i), policy["count_bits"])
        if j+1 < b:
            layer = _edges(layer, target, base+n)
    if layer[target] is None:
        raise ArithmeticError("full-row-rank product has an unreachable syndrome")
    distance, count, mask, path = layer[target]
    chosen = _physical(path, n, r, b)
    selected = _check_word(shape, syndrome, chosen)
    if len(chosen) != distance or not (mask >> selected) & 1 or mask.bit_count() > count:
        raise ArithmeticError("invalid minimum path, weight or logical class")
    return dict(schema="qeclang.simplex_trellis.v1", status="exact", method="chain_trellis",
                m=m, length=b, n=shape["n_qubits"], minimum_weight=distance,
                lower_bound=distance, upper_bound=distance, correction=chosen,
                label=selected, optimal_labels=[i for i in range(n+1) if mask >> i & 1],
                multiplicity=count, logical_classes=mask.bit_count(), states=policy["states"],
                work=policy["work"], payload_bits=policy["payload_bits"])
