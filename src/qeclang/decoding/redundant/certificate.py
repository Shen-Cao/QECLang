"""Transfer exact syndrome minima from verified redundant checks."""
from qeclang.algebra import BinaryMatrix
from qeclang.algebra.binary import set_bits
from qeclang.analysis.certificate_io import presentation_fingerprint
from ..minimum_certificate import (
    SCHEMA as DIRECT,
    MinimumLimitExceeded,
    admit_minimum_shape,
    check_minimum_correction,
    make_minimum_correction,
)


SCHEMA = "qeclang.redundant_minimum.v1"
_FIELDS = ("schema", "source", "syndrome", "combinations", "proof")


def expand_checks(checks, syndrome, combinations, *, max_axis=4096, max_bits=8_000_000,
                  max_indices=16_384):
    """Append nonzero distinct violated checks expressed in the original ordered rows."""
    if not isinstance(checks, BinaryMatrix):
        raise ValueError("expected a packed BinaryMatrix")
    if type(combinations) is not list or not combinations:
        raise ValueError("expected a nonempty list of redundant checks")
    if type(max_indices) is not int or not 0 <= max_indices < 2**63:
        raise ValueError("max_indices must be a bounded nonnegative integer")
    m, n = checks.shape
    admit_minimum_shape(m+len(combinations), n, max_axis=max_axis, max_bits=max_bits)
    if type(syndrome) is not int or syndrome < 0 or syndrome.bit_length() > m:
        raise ValueError("invalid original syndrome")
    remaining = max_indices
    for support in combinations:
        if type(support) is not list or not 2 <= len(support) <= m:
            raise ValueError("each combination must contain at least two original row indices")
        if len(support) > remaining:
            raise MinimumLimitExceeded("redundant checks exceed max_indices")
        remaining -= len(support)
    index_bits = (max_indices-remaining)*max(1, m.bit_length())
    if index_bits > max_bits:
        raise MinimumLimitExceeded("redundant check coefficients exceed max_bits")
    admit_minimum_shape(m+len(combinations), n, max_axis=max_axis, max_bits=max_bits-index_bits)
    seen = set(checks.rows)
    extra = []
    previous = None
    for support in combinations:
        word = label = 0
        prior = -1
        for i in support:
            if type(i) is not int or not prior < i < m:
                raise ValueError("expected increasing original row indices")
            word ^= checks.rows[i]
            label ^= (syndrome >> i) & 1
            prior = i
        if previous is not None and support <= previous:
            raise ValueError("combination lists must be strictly lexicographic")
        if not word or word in seen:
            raise ValueError("redundant row must be nonzero and distinct")
        if not label:
            raise ValueError("redundant row is not violated by the supplied syndrome")
        previous = support
        seen.add(word)
        extra.append(word)
    matrix = BinaryMatrix(checks.rows + tuple(extra), n)
    target = syndrome | (((1 << len(extra))-1) << m)
    return matrix, target


def _original_parity(parity, count, combinations):
    if parity is None:
        return None
    coefficients = 0
    for i in parity:
        if i < count:
            coefficients ^= 1 << i
        else:
            for original in combinations[i-count]:
                coefficients ^= 1 << original
    return list(set_bits(coefficients))


def compact_minimum(checks, syndrome, combinations, proof, *, max_axis=4096, max_bits=8_000_000,
                    max_indices=16_384):
    """Drop zero-price auxiliaries and express the parity witness on original checks.

    The expanded proof must already verify. A parity witness may refer to
    a row with zero price, so transfer its coefficients before dropping rows.
    """
    limits = dict(max_axis=max_axis, max_bits=max_bits)
    matrix, target = expand_checks(checks, syndrome, combinations, max_indices=max_indices, **limits)
    check_minimum_correction(matrix, target, proof, **limits)
    m = checks.nrows
    parity = _original_parity(proof["parity_rows"], m, combinations)
    prices = proof["prices"][:m]
    retained = []
    for coefficients, price in zip(combinations, proof["prices"][m:], strict=True):
        if price:
            retained.append(coefficients.copy())
            prices.append(price)
    if retained:
        matrix, target = expand_checks(checks, syndrome, retained, max_indices=max_indices, **limits)
    else:
        matrix, target = checks, syndrome
    inner = make_minimum_correction(matrix, target, int(proof["correction"], 16), prices,
                                    parity_rows=parity, **limits)
    if inner is None:
        raise ArithmeticError("dropping zero-priced rows lost a verified minimum")
    if not retained:
        return inner
    return {"schema": SCHEMA, "source": presentation_fingerprint(checks), "syndrome": hex(syndrome),
            "combinations": retained, "proof": inner}


def check_redundant_minimum(checks, syndrome, record, *, max_axis=4096, max_bits=8_000_000,
                            max_indices=16_384):
    """Verify either a direct minimum or an extension with explicit XOR equations."""
    limits = dict(max_axis=max_axis, max_bits=max_bits)
    if type(record) is not dict:
        raise ValueError("expected a minimum certificate")
    if record.get("schema") == DIRECT:
        return check_minimum_correction(checks, syndrome, record, **limits)
    if (len(record) != len(_FIELDS) or any(type(k) is not str or k not in _FIELDS for k in record)
            or type(record["schema"]) is not str or record["schema"] != SCHEMA):
        raise ValueError("invalid redundant minimum fields or schema")
    matrix, target = expand_checks(checks, syndrome, record["combinations"], max_indices=max_indices,
                                    **limits)
    if (type(record["source"]) is not str or record["source"] != presentation_fingerprint(checks)
            or type(record["syndrome"]) is not str or record["syndrome"] != hex(syndrome)):
        raise ValueError("redundant proof is bound to a different original matrix or syndrome")
    inner = record["proof"]
    check_minimum_correction(matrix, target, inner, **limits)
    if not all(inner["prices"][checks.nrows:]):
        raise ValueError("unused redundant rows must be removed")
    if any(i >= checks.nrows for i in inner["parity_rows"] or ()):
        raise ValueError("parity witness must use only the original rows")
    return True
