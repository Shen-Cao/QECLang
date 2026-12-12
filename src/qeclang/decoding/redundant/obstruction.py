"""Exact obstructions to minimum proofs from original rows and pairwise XORs."""
from math import fsum, isclose, isfinite
from numbers import Real

from qeclang.algebra.binary import set_bits
from qeclang.analysis.certificate_io import presentation_fingerprint
from ..minimum_certificate import MinimumLimitExceeded, _count, admit_minimum_input
from ..minimum_prices import _nearest


SCHEMA = "qeclang.pair_obstruction.v1"
_FIELDS = ("schema", "source", "syndrome", "correction", "weight", "charges", "capacity")


def _admit(checks, syndrome, correction, max_axis, max_bits, max_pairs):
    admit_minimum_input(checks, syndrome, correction, max_axis=max_axis, max_bits=max_bits)
    violated = syndrome.bit_count()
    pairs = violated * (checks.nrows-violated)
    if pairs > _count(max_pairs, "max_pairs"):
        raise MinimumLimitExceeded("opposite-syndrome pairs exceed max_pairs")
    return violated+pairs


def _demands(checks, syndrome):
    """Include every original violation and every opposite-labelled pair, even duplicates."""
    satisfied = ((1 << checks.nrows)-1) ^ syndrome
    for i in set_bits(syndrome):
        yield checks.rows[i]
    for i in set_bits(syndrome):
        for j in set_bits(satisfied):
            yield checks.rows[i] ^ checks.rows[j]


def _capacity(checks, syndrome, charges):
    return min(sum(charges[j] for j in set_bits(row)) for row in _demands(checks, syndrome))


def _binding(checks, syndrome, correction):
    return dict(schema=SCHEMA, source=presentation_fingerprint(checks), syndrome=hex(syndrome),
                correction=hex(correction), weight=correction.bit_count())


def check_pair_obstruction(checks, syndrome, correction, record, *, max_axis=4096, max_bits=8_000_000,
                           max_pairs=100_000):
    """Verify that no subset of original and pair rows can certify this weight by prices.

    For site charges x, every violated row costs at least C > 0. Any row
    prices with column loads at most B therefore satisfy
        C * sum(prices) <= B * sum(x) <= (weight-2) * B * C.
    This rules out the strict cutoff even with a parity proof. Whether the
    supplied correction actually minimizes weight is a separate question.
    """
    count = _admit(checks, syndrome, correction, max_axis, max_bits, max_pairs)
    if not count or correction.bit_count() < 2:
        raise ValueError("pair obstruction requires violated rows and weight at least two")
    if (type(record) is not dict or len(record) != len(_FIELDS)
            or any(type(key) is not str or key not in _FIELDS for key in record)):
        raise ValueError("invalid pair obstruction fields")
    fields = _binding(checks, syndrome, correction)
    if any(type(record[k]) is not type(v) or record[k] != v for k, v in fields.items()):
        raise ValueError("pair obstruction differs from the matrix, syndrome or correction")
    charges = record["charges"]
    if type(charges) is not list or len(charges) != checks.ncols:
        raise ValueError("expected one integer charge per physical site")
    charges = charges[:checks.ncols]
    for x in charges:
        _count(x, "site charge")
    capacity = _capacity(checks, syndrome, charges)
    if not capacity or type(record["capacity"]) is not int or record["capacity"] != capacity:
        raise ValueError("capacity must equal the positive minimum violated-row load")
    if sum(charges) > (fields["weight"]-2)*capacity:
        raise ValueError("site charges exceed the obstruction threshold")
    return True


def _propose(checks, syndrome, count, iterations, scale):
    try:
        import numpy as np
        from scipy.optimize import linprog
    except ImportError:
        return None
    n = checks.ncols
    matrix = np.zeros((count, n))
    for i, row in enumerate(_demands(checks, syndrome)):
        for j in set_bits(row):
            matrix[i, j] = -1
    try:
        result = linprog(np.ones(n), A_ub=matrix, b_ub=np.full(count, -1.0), bounds=(0., 1.),
                         method="highs-ds", options={"maxiter": iterations})
        if (result.success is not True or type(result.status) is not int or result.status != 0
                or type(result.nit) is not int or not 0 <= result.nit <= iterations):
            return None
        values = result.x
        if (not isinstance(values, np.ndarray) or values.shape != (n,) or values.dtype.kind not in "fiu"
                or not np.isfinite(values).all() or (values < -1e-8).any() or (values > 1+1e-8).any()
                or not isinstance(result.fun, Real) or isinstance(result.fun, bool) or not isfinite(result.fun)
                or not isclose(result.fun, fsum(values), abs_tol=1e-8, rel_tol=1e-8)
                or (matrix @ values > -1+1e-8).any()):
            return None
        charges = []
        for value in values:
            # HiGHS can return tiny negative values at an active zero bound.
            # Only the exact integer inequalities admit the clipped proposal.
            p, q = max(0., min(1., float(value))).as_integer_ratio()
            charges.append(_nearest(scale*p, q))
        return charges
    except (AttributeError, ArithmeticError, RuntimeError, TypeError, ValueError):
        return None


def propose_pair_obstruction(checks, syndrome, correction, *, max_axis=4096, max_bits=8_000_000,
                             max_pairs=100_000, max_entries=2_000_000, max_iterations=10_000, scale=1_000_000):
    """Minimize fractional site charges, then check a rounded certificate exactly.

    max_entries counts the dense LP matrix, objective and right-hand side,
    excluding solver internals. Missing SciPy, numerical refusal, absent
    demands and insufficient rounded charges all return None.
    """
    if _count(max_iterations, "max_iterations") >= 2**31:
        raise ValueError("max_iterations must fit a signed 32-bit integer")
    if not _count(scale, "scale"):
        raise ValueError("scale must be positive")
    _count(max_entries, "max_entries")
    count = _admit(checks, syndrome, correction, max_axis, max_bits, max_pairs)
    if (not count or correction.bit_count() <= 2 or not max_iterations
            or count*(checks.ncols+1)+checks.ncols > max_entries):
        return None
    charges = _propose(checks, syndrome, count, max_iterations, scale)
    if charges is None:
        return None
    capacity = _capacity(checks, syndrome, charges)
    if not capacity or sum(charges) > (correction.bit_count()-2)*capacity:
        return None
    record = {**_binding(checks, syndrome, correction), "charges": charges, "capacity": capacity}
    check_pair_obstruction(checks, syndrome, correction, record, max_axis=max_axis,
                           max_bits=max_bits, max_pairs=max_pairs)
    return record


__all__ = ["SCHEMA", "check_pair_obstruction", "propose_pair_obstruction"]
