"""Propose integer check prices for exact minimum-weight correction certificates."""
from functools import cache
from math import fsum, isclose, isfinite, lcm
from numbers import Real

from qeclang.algebra.binary import set_bits
from .minimum_certificate import admit_minimum_input, make_minimum_correction


def _parity_rows(checks, max_bits):
    m, n = checks.shape
    target = (1 << n) - 1
    total = 0
    for row in checks.rows:
        total ^= row
    if total == target:
        return list(range(m))
    # Input, transpose, augmented system and elimination rows, plus masks.
    if n * (4*m + 3) + 2*m > max_bits:
        return None
    try:
        coefficients = checks.T.solve(target)
    except ValueError:
        return None
    return list(set_bits(coefficients))


def _nearest(numerator, denominator):
    """Round an exact nonnegative rational to nearest integer, ties to even."""
    whole, residue = divmod(numerator, denominator)
    twice = 2 * residue
    return whole + int(twice > denominator or (twice == denominator and whole % 2))


def _reciprocal(checks, violated, scale):
    hits = [0] * checks.ncols
    for i in violated:
        for j in set_bits(checks.rows[i]):
            hits[j] += 1
    # A known solution guarantees at least one site on each violated row.
    denominators = [max(hits[j] for j in set_bits(checks.rows[i])) for i in violated]
    unit = 1
    for count in denominators:
        unit = lcm(unit, count)
        if unit >= 2**63:
            unit = scale
            break
    return [_nearest(unit, count) for count in denominators]


def _linear_prices(checks, violated, max_entries, max_iterations, scale):
    """Ask HiGHS for one price per violated check under unit column loads."""
    n, size = checks.ncols, len(violated)
    if not max_iterations or n*size + n + size > max_entries:
        return None
    try:
        import numpy as np
        from scipy.optimize import linprog
    except ImportError:
        return None
    matrix = np.zeros((n, size))
    for k, i in enumerate(violated):
        for j in set_bits(checks.rows[i]):
            matrix[j, k] = 1
    try:
        result = linprog(-np.ones(size), A_ub=matrix, b_ub=np.ones(n), bounds=(0., 1.),
                         method="highs-ds", options={"maxiter": max_iterations})
        if (result.success is not True or type(result.status) is not int or result.status != 0
                or type(result.nit) is not int or not 0 <= result.nit <= max_iterations):
            return None
        values = result.x
        if (not isinstance(values, np.ndarray) or values.shape != (size,) or values.dtype.kind not in "fiu"
                or not np.isfinite(values).all() or (values < 0).any() or (values > 1).any()):
            return None
        # Reject inconsistent solver output. These tolerances never enter
        # the integer lower bound or the independent certificate checker.
        if (not isinstance(result.fun, Real) or isinstance(result.fun, bool) or not isfinite(result.fun)
                or not isclose(-result.fun, fsum(values), abs_tol=1e-8, rel_tol=1e-8)
                or (matrix @ values > 1 + 1e-8).any()):
            return None
        prices = []
        for value in values:
            numerator, denominator = float(value).as_integer_ratio()
            prices.append(_nearest(scale * numerator, denominator))
        return prices
    except (AttributeError, ArithmeticError, RuntimeError, TypeError, ValueError):
        return None


def propose_minimum_correction(checks, syndrome, correction, *, max_axis=4096, max_bits=8_000_000,
                               max_entries=2_000_000, max_iterations=10_000, scale=1_000_000):
    """Return exact price evidence for a supplied correction, or None if inconclusive.

    Uniform and reciprocal prices require only packed binary operations.
    The optional LP caps the input matrix, objective and right-hand-side
    entry count together. Solver internals and Python overhead are separate.
    Zero iterations or entries disable the LP. Missing SciPy, solver refusal
    and insufficient prices leave minimality unresolved.
    """
    if type(max_entries) is not int or not 0 <= max_entries < 2**63:
        raise ValueError("max_entries must be a nonnegative bounded integer")
    if type(max_iterations) is not int or not 0 <= max_iterations < 2**31:
        raise ValueError("max_iterations must fit a nonnegative signed 32-bit integer")
    if type(scale) is not int or not 1 <= scale < 2**63:
        raise ValueError("scale must be a positive bounded integer")
    policy = dict(max_axis=max_axis, max_bits=max_bits)
    admit_minimum_input(checks, syndrome, correction, **policy)
    if not syndrome:
        return make_minimum_correction(checks, syndrome, correction, [0] * checks.nrows, **policy)
    violated = tuple(set_bits(syndrome))

    @cache
    def parity():
        return _parity_rows(checks, max_bits)

    def prove(values):
        prices = [0] * checks.nrows
        for i, value in zip(violated, values, strict=True):
            prices[i] = value
        record = make_minimum_correction(checks, syndrome, correction, prices, **policy)
        if record is not None or parity() is None:
            return record
        return make_minimum_correction(checks, syndrome, correction, prices, parity_rows=parity(), **policy)

    proof = prove([1] * len(violated))
    if proof is None:
        proof = prove(_reciprocal(checks, violated, scale))
    if proof is not None:
        return proof
    proposed = _linear_prices(checks, violated, max_entries, max_iterations, scale)
    return None if proposed is None else prove(proposed)


__all__ = ["propose_minimum_correction"]
