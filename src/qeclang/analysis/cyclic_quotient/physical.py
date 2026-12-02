"""Bounded original-site inputs and literal CSS generator incidence checks."""
from dataclasses import fields

from qeclang.algebra.binary import set_bits
from qeclang.algebra.polynomial import WorkLimitExceeded
from .words import decode_word


PAULI_SCHEMA = "qeclang.sparse_pauli.v1"
SECTORS = ("x", "z")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def keys(value, names):
    return type(value) is dict and len(value) == len(names) and all(k in value for k in names)


def canonical_coordinate(text, modulus, order):
    word = decode_word(text, order-1)
    require(word.bit_length() < modulus.bit_length(), "quotient word is not the canonical remainder")
    return word


def coordinate_pair(value, sector_chart, order):
    require(type(value) is list and len(value) == 2, "expected two quotient coordinate words")
    return tuple(canonical_coordinate(v, sector_chart.g, order) for v in value)


def metadata(receipt, limits):
    """Check the shape of historical producer data without using it as reader policy."""
    hint = receipt["limits"]
    require(keys(hint, tuple(f.name for f in fields(limits))) and
            all(type(v) is int and 0 <= v < 2**63 for v in hint.values()), "invalid historical quotient policy")
    require(type(receipt["steps"]) is int and 0 <= receipt["steps"] <= hint["max_steps"],
            "invalid historical quotient step count")


def refusal(receipt, absent):
    require(receipt["status"] in ("invalid_record", "unsupported", "budget_exhausted")
            and type(receipt["reason"]) is str and bool(receipt["reason"])
            and all(receipt[k] is None for k in absent), "refused quotient receipt carries a partial claim")
    value = receipt["source"]
    require(value is None or type(value) is str and len(value) == 64 and
            all(c in "0123456789abcdef" for c in value), "invalid source fingerprint")


def site_blocks(sites, order, budget):
    """Validate original ascending global labels before any physical bit shift."""
    left = right = 0
    previous = -1
    for site in sites:
        budget.charge()
        require(type(site) is int and previous < site < 2*order,
                "physical sites must be distinct sorted integers in range")
        previous = site
        if site < order:
            left |= 1 << site
        else:
            right |= 1 << (site-order)
    return left, right


def admitted_paulis(error, correction, order, limits, budget):
    """Return detached canonical inputs and the four packed residual blocks."""
    words = (error,) if correction is None else (error, correction)
    total = 0
    sizes = []
    for word in words:
        require(keys(word, ("schema", *SECTORS)) and word["schema"] == PAULI_SCHEMA
                and all(type(word[s]) is list for s in SECTORS), "expected a canonical sparse Pauli")
        shape = tuple(len(word[s]) for s in SECTORS)
        sizes.append(shape)
        total += sum(shape)
    if total > limits.max_input_sites:
        raise WorkLimitExceeded("error and correction exceed max_input_sites")
    blocks = {s: (0, 0) for s in SECTORS}
    snapshots = []
    for word, shape in zip(words, sizes):
        snapshot = {"schema": PAULI_SCHEMA}
        for sector, size in zip(SECTORS, shape):
            sites = word[sector][:size]
            require(len(sites) == len(word[sector]) == size, "Pauli length changed during admission")
            u, v = site_blocks(sites, order, budget)
            left, right = blocks[sector]
            blocks[sector] = left ^ u, right ^ v
            snapshot[sector] = sites
        snapshots.append(snapshot)
    return snapshots[0], None if correction is None else snapshots[1], blocks


def weight(blocks):
    x, z = blocks["x"], blocks["z"]
    return (x[0] | z[0]).bit_count() + (x[1] | z[1]).bit_count()


def row_offsets(lift):
    """Original VV/CC column offsets of each X row and each Z row."""
    a, b = (tuple(v[0] for v in seed.rows[0][0].terms) for seed in (lift.a, lift.b))
    return {"x": (a, tuple(-j for j in b)), "z": (b, tuple(-j for j in a))}


def syndrome_rows(blocks, offsets, order, budget):
    """Check rows hit an odd number of times, visiting only incident raw rows."""
    odd = set()
    for word, shifts in zip(blocks, offsets):
        for site in set_bits(word):
            budget.charge(1+len(shifts))
            for shift in shifts:
                check = (site-shift) % order
                if check in odd:
                    odd.remove(check)
                else:
                    odd.add(check)
    return odd


def expanded_boundary(multiplier, offsets, order, budget):
    """Physically XOR the declared original stabilizer rows in both site blocks."""
    result = [0, 0]
    for row in set_bits(multiplier):
        budget.charge(1+len(offsets[0])+len(offsets[1]))
        for block, shifts in enumerate(offsets):
            for shift in shifts:
                result[block] ^= 1 << ((row+shift) % order)
    return tuple(result)
