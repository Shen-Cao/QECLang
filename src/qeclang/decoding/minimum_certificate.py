"""Exact minimum Hamming-weight certificates for binary syndrome corrections."""
from qeclang.algebra import BinaryMatrix
from qeclang.algebra.binary import set_bits
from qeclang.analysis.certificate_io import presentation_fingerprint


SCHEMA = "qeclang.minimum_correction.v1"
_FIELDS = ("schema", "source", "syndrome", "correction", "weight", "prices", "capacity", "parity_rows")


class MinimumLimitExceeded(ValueError):
    """A shape or payload budget prevented admission of a correction proof."""


def _count(value, name):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError(f"{name} must be a nonnegative bounded integer")
    return value


def admit_minimum_shape(m, n, *, max_axis=4096, max_bits=8_000_000):
    """Check the exact verifier's payload proxy before materializing a matrix."""
    if type(m) is not int or type(n) is not int or min(m, n) < 0:
        raise ValueError("expected nonnegative integer dimensions")
    if max(m, n) > _count(max_axis, "max_axis"):
        raise MinimumLimitExceeded("minimum correction exceeds max_axis")
    # Packed rows, syndrome, correction, parity mask, prices, parity indices
    # and column loads. Each column can receive up to m full 63-bit prices.
    payload = m*n + m + 2*n + (m+n)*(63+m.bit_length())
    if payload > _count(max_bits, "max_bits"):
        raise MinimumLimitExceeded("minimum correction exceeds max_bits")


def _shape(checks, max_axis, max_bits):
    if not isinstance(checks, BinaryMatrix):
        raise ValueError("expected a packed BinaryMatrix")
    admit_minimum_shape(*checks.shape, max_axis=max_axis, max_bits=max_bits)


def _solution(checks, syndrome, correction):
    for name, value, width in (("syndrome", syndrome, checks.nrows), ("correction", correction, checks.ncols)):
        if type(value) is not int or value < 0 or value.bit_length() > width:
            raise ValueError(f"{name} exceeds its binary width")
    if checks.matvec(correction) != syndrome:
        raise ValueError("correction does not realize the supplied syndrome")


def admit_minimum_input(checks, syndrome, correction, *, max_axis=4096, max_bits=8_000_000):
    """Validate a candidate and reserve the certificate payload before any search.

    The payload estimate excludes hashing, temporary integers, serialized
    bytes, and Python object overhead. Any proposer needs its own work limits.
    """
    _shape(checks, max_axis, max_bits)
    _solution(checks, syndrome, correction)


def _evidence(checks, syndrome, prices, parity_rows):
    m, n = checks.shape
    if type(prices) is not list or len(prices) != m:
        raise ValueError("one integer price per original check is required")
    prices = prices[:m]
    loads = [0]*n
    for i, (row, price) in enumerate(zip(checks.rows, prices, strict=True)):
        if not _count(price, "price"):
            continue
        if not (syndrome >> i) & 1:
            raise ValueError("satisfied rows must have zero price")
        for j in set_bits(row):
            loads[j] += price
    capacity = max(1, max(loads, default=0))
    if parity_rows is not None:
        if type(parity_rows) is not list or len(parity_rows) > m:
            raise ValueError("expected a bounded parity row list")
        parity_rows = parity_rows[:m]
        mask, previous = 0, -1
        for i in parity_rows:
            if type(i) is not int or not previous < i < m:
                raise ValueError("parity rows must be strictly increasing check indices")
            mask ^= checks.rows[i]
            previous = i
        if mask != (1 << n)-1:
            raise ValueError("parity rows do not sum to the all-ones word")
    return prices, capacity, parity_rows


def _sufficient(weight, prices, capacity, parity_rows):
    # Every feasible word must hit each violated row. Each selected site
    # pays at most capacity. Summing to all ones fixes the weight parity.
    if not weight or (weight == 1 and parity_rows is not None):
        return True
    smaller = weight - (2 if parity_rows is not None else 1)
    return sum(prices) > smaller*capacity


def make_minimum_correction(checks, syndrome, correction, prices, *, parity_rows=None,
                            max_axis=4096, max_bits=8_000_000):
    """Return a checked record, or None for valid but insufficient dual prices."""
    admit_minimum_input(checks, syndrome, correction, max_axis=max_axis, max_bits=max_bits)
    prices, capacity, parity_rows = _evidence(checks, syndrome, prices, parity_rows)
    weight = correction.bit_count()
    if not _sufficient(weight, prices, capacity, parity_rows):
        return None
    return dict(schema=SCHEMA, source=presentation_fingerprint(checks), syndrome=hex(syndrome),
                correction=hex(correction), weight=weight, prices=prices, capacity=capacity, parity_rows=parity_rows)


def check_minimum_correction(checks, syndrome, record, *, max_axis=4096, max_bits=8_000_000):
    """Recompute the syndrome, maximum column load, parity relation and strict cutoff."""
    _shape(checks, max_axis, max_bits)
    if (type(record) is not dict or len(record) != len(_FIELDS)
            or any(type(key) is not str or key not in _FIELDS for key in record)):
        raise ValueError("invalid minimum correction certificate fields")
    text = record["correction"]
    if type(text) is not str or len(text) > 2+max(1, (checks.ncols+3)//4):
        raise ValueError("invalid correction encoding or width")
    correction = int(text, 16)
    _solution(checks, syndrome, correction)
    binding = dict(schema=SCHEMA, source=presentation_fingerprint(checks), syndrome=hex(syndrome),
                   correction=hex(correction), weight=correction.bit_count())
    if any(type(record[k]) is not type(value) or record[k] != value for k, value in binding.items()):
        raise ValueError("certificate differs from the presentation, syndrome or correction weight")
    prices, capacity, parity_rows = _evidence(checks, syndrome, record["prices"], record["parity_rows"])
    if type(record["capacity"]) is not int or record["capacity"] != capacity:
        raise ValueError("capacity differs from the canonical maximum column load")
    if not _sufficient(binding["weight"], prices, capacity, parity_rows):
        raise ValueError("prices do not exclude all lighter solutions")
    return True


__all__ = ["SCHEMA", "MinimumLimitExceeded", "admit_minimum_shape", "admit_minimum_input",
           "make_minimum_correction", "check_minimum_correction"]
