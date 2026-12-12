"""Exact weight enumerators of Z-stabilizer classes on a simplex product."""
from qeclang.constructions.simplex_product import simplex_product_shape
from qeclang.decoding.walsh import WalshLimitExceeded
from .posterior import _transfer
from .product import _split
from .trellis import _valid_limits


def admit_spectra(m, length=None, *, max_sites=1_000_000, max_states=1_000_000,
                  max_work=100_000_000, max_bits=128_000_000, max_degree=512):
    """Bound the packed transfer and the unpacked coefficients before allocation.

    Work charges a unit per transfer cell and per output coefficient. The
    payload counts integer fields, excluding Python overhead and scratch space.
    """
    _valid_limits(max_sites, max_states, max_work, max_bits, 0)
    if type(max_degree) is not int or not 0 <= max_degree <= 4096:
        raise ValueError("max_degree must be an integer in 0..4096")
    if type(m) is not int or m < 2 or (length is not None and (type(length) is not int or length < 2)):
        raise ValueError("expected integer family parameters at least two")
    try:
        shape = simplex_product_shape(m, length, max_sites=max_sites)
    except ValueError as exc:
        raise WalshLimitExceeded("spectra product exceeds max_sites") from exc
    n, b, r, sites = (shape[k] for k in ("n", "length", "seed_rows", "n_qubits"))
    if n >= max_states.bit_length():
        raise WalshLimitExceeded("spectra state space exceeds max_states")
    if sites > max_degree:
        raise WalshLimitExceeded(f"spectra exceed max_degree (requires {sites})")
    states = 1 << n
    work = b*(n+1)*states + (n+1)*(sites+1)
    if work > max_work:
        raise WalshLimitExceeded(f"spectra exceed max_work (requires {work})")
    count_bits = n*b+1
    packed_bits = (sites+1)*count_bits
    cell = packed_bits + count_bits + sites.bit_length() + sites
    bits = 2*states*cell + n*n + b*r + (r+1)*packed_bits + (n+1)*packed_bits
    if bits > max_bits:
        raise WalshLimitExceeded(f"spectra exceed max_bits (requires {bits})")
    return dict(shape=shape, states=states, work=work, payload_bits=bits,
                count_bits=count_bits, packed_bits=packed_bits)


def simplex_spectra(m, syndrome, length=None, *, max_sites=1_000_000, max_states=1_000_000,
                    max_work=100_000_000, max_bits=128_000_000, max_degree=512):
    """Count physical words by logical label and Hamming weight at one syndrome.

    Each partial VV assignment fixes the CC bits at every completed cut.
    Thus even before the last slice there are at most 2**(n*b) paths.
    Evaluating at base 2**(n*b+1) keeps every coefficient in its own digit
    throughout the integer transfer, with no carries between weights.
    """
    policy = admit_spectra(m, length, max_sites=max_sites, max_states=max_states,
                           max_work=max_work, max_bits=max_bits, max_degree=max_degree)
    shape = policy["shape"]
    sites = shape["n_qubits"]
    slices, _, _ = _split(syndrome, shape)
    width = policy["count_bits"]
    base = 1 << width
    # The posterior kernel uses numerator for a flip and denominator minus
    # numerator for a stay. Here those two factors are the base and one.
    final = _transfer(dict(policy, numerator=base, denominator=base+1), slices)
    class_size = 1 << shape["z_checks"]
    mask = base-1
    spectra, minima, minimizers = [], [], []
    for packed, cost, count, _ in final:
        row = []
        for _ in range(sites+1):
            row.append(packed & mask)
            packed >>= width
        if packed or sum(row) != class_size:
            raise ArithmeticError("invalid spectrum degree or class size")
        minimum = next(w for w, value in enumerate(row) if value)
        if minimum != cost or row[minimum] != count:
            raise ArithmeticError("spectrum disagrees with minimum weight or multiplicity")
        spectra.append(row)
        minima.append(minimum)
        minimizers.append(count)
    return dict(schema="qeclang.simplex_spectra.v1", m=m, length=shape["length"], n=sites,
                syndrome=list(syndrome), spectra=spectra, class_minima=minima,
                class_minimizers=minimizers, states=policy["states"], work=policy["work"],
                payload_bits=policy["payload_bits"])
