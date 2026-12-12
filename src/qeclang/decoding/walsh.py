"""Exact integer costs on a binary affine space via the Walsh–Hadamard transform."""
from qeclang.algebra import BinaryMatrix
from qeclang.algebra.binary import set_bits


class WalshLimitExceeded(ValueError):
    """The requested affine space or linear algebra exceeds a caller allowance."""


def _natural(value, name):
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    return value


def _limit(value, name):
    if _natural(value, name) >= 2**63:
        raise ValueError(f"{name} must be a bounded integer")
    return value


def walsh_work(n, dimension):
    """Count two units per input, plus dimension+2 per transform state.

    Charge validation and signed grouping, table initialization, two
    arithmetic operations per butterfly and recovery of the integer costs.
    This proxy excludes Python overhead and integer bit complexity.
    """
    _natural(n, "n")
    if _natural(dimension, "dimension") >= 63:
        raise WalshLimitExceeded("Walsh table exceeds every supported max_states")
    return 2*n + (dimension+2)*(1 << dimension)


def admit_walsh(n, dimension, *, max_variables=1_000_000, max_states=1_000_000, max_work=20_000_000):
    """Return the admitted number of labels before allocating input or transform buffers."""
    if _natural(n, "n") > _limit(max_variables, "max_variables"):
        raise WalshLimitExceeded("affine input exceeds max_variables")
    if _natural(dimension, "dimension") >= _limit(max_states, "max_states").bit_length():
        raise WalshLimitExceeded("Walsh table exceeds max_states")
    if walsh_work(n, dimension) > _limit(max_work, "max_work"):
        raise WalshLimitExceeded("Walsh transform exceeds max_work")
    return 1 << dimension


def _validate_costs(costs, n):
    if costs is not None:
        if type(costs) not in (tuple, list) or len(costs) != n:
            raise ValueError("expected one integer cost per variable")
        for value in costs:
            _limit(value, "site cost")


def affine_weights(offset, signatures, dimension, *, costs=None, max_variables=1_000_000,
                   max_states=1_000_000, max_work=20_000_000):
    """Return costs in numeric label order, including ties and repeated labels.

    At site i the bit is offset[i] XOR parity(label AND signatures[i]).
    Group signed site costs by signature and transform the resulting table.
    Each output is (sum of costs minus the transformed value) divided by
    two. All intermediate operations are exact, including for large totals.
    For N=2**dimension this uses O(n + N*dimension) arithmetic and O(N)
    additional integers. See walsh_work for the deterministic work units.
    """
    if type(offset) not in (tuple, list, bytearray) or type(signatures) not in (tuple, list, range):
        raise ValueError("expected binary offset and integer signature sequences")
    n = len(offset)
    size = admit_walsh(n, dimension, max_variables=max_variables, max_states=max_states, max_work=max_work)
    try:
        length = len(signatures)
    except OverflowError as error:
        raise WalshLimitExceeded("signature count exceeds max_variables") from error
    if n != length:
        raise ValueError("offset and signature counts differ")
    _validate_costs(costs, n)
    for bit, label in zip(offset, signatures, strict=True):
        if type(bit) is not int or bit not in (0, 1):
            raise ValueError("offset must contain binary integers")
        if _natural(label, "signature") >= size:
            raise ValueError("signature exceeds the label dimension")
    table = [0]*size
    total = 0
    for i, (bit, label) in enumerate(zip(offset, signatures, strict=True)):
        cost = 1 if costs is None else costs[i]
        total += cost
        table[label] += -cost if bit else cost
    step = 1
    while step < size:
        for start in range(0, size, 2*step):
            for i in range(start, start+step):
                left, right = table[i], table[i+step]
                table[i], table[i+step] = left+right, left-right
        step *= 2
    for i, value in enumerate(table):
        table[i] = (total-value)//2
    return tuple(table)


def decode_affine_syndrome(checks, syndrome, *, costs=None, max_axis=4096, max_bits=8_000_000,
                           max_states=1_000_000, max_work=20_000_000):
    """Minimize additive site costs over a complete packed syndrome fiber.

    Solve once for an offset. The transpose of a complete nullspace basis
    supplies the signatures, so distinct labels correspond to distinct
    feasible words. The first minimizing label wins. On inconsistency,
    dimension still reports the kernel dimension and multiplicity is zero.

    Packed input, elimination, nullspace, signatures and offset have a
    separate bit allowance from the transform table's state limit. Work
    charges two elimination passes, basis construction and reconstruction,
    the transform and three scans for the minimum, label and multiplicity.
    """
    if not isinstance(checks, BinaryMatrix):
        raise TypeError("expected a packed BinaryMatrix")
    m, n = checks.shape
    if max(m, n) > _limit(max_axis, "max_axis"):
        raise WalshLimitExceeded("binary dimensions exceed max_axis")
    _limit(max_states, "max_states")
    if _natural(syndrome, "syndrome").bit_length() > m:
        raise ValueError("syndrome exceeds its binary width")
    bits = 3*m*(n+1) + n
    if bits > _limit(max_bits, "max_bits"):
        raise WalshLimitExceeded("packed elimination exceeds max_bits")
    setup = (2*m+1)*(2*n+1) + n
    if setup > _limit(max_work, "max_work"):
        raise WalshLimitExceeded("packed elimination exceeds max_work")
    _validate_costs(costs, n)
    dimension = n-checks.rank()
    result = dict(status="inconsistent", method="integer_walsh", dimension=dimension,
                  minimum_cost=None, correction=None, multiplicity=0, states=0, work=setup, payload_bits=bits)
    try:
        offset = checks.solve(syndrome)
    except ValueError:
        return result

    size = admit_walsh(n, dimension, max_variables=max_axis, max_states=max_states, max_work=max_work-setup)
    bits = max(bits, 2*m*n + 2*dimension*n + 10*n + m)
    if bits > max_bits:
        raise WalshLimitExceeded("packed kernel and signatures exceed max_bits")
    work = setup + 2*n*(dimension+1) + m + dimension + walsh_work(n, dimension) + 3*size
    if work > max_work:
        raise WalshLimitExceeded("affine decoding exceeds max_work")
    kernel = checks.nullspace()
    bits0 = bytearray((offset >> j) & 1 for j in range(n))
    weights = affine_weights(bits0, kernel.T.rows, dimension, costs=costs, max_variables=max_axis,
                             max_states=max_states, max_work=max_work-setup)
    minimum = min(weights)
    word = offset
    for index in set_bits(weights.index(minimum)):
        word ^= kernel.rows[index]
    actual = word.bit_count() if costs is None else sum(costs[i] for i in set_bits(word))
    if checks.matvec(word) != syndrome or actual != minimum:
        raise ArithmeticError("selected word failed the original syndrome or cost check")
    return {**result, "status": "exact", "minimum_cost": minimum, "correction": word,
            "multiplicity": weights.count(minimum), "states": size, "work": work, "payload_bits": bits}


__all__ = ["WalshLimitExceeded", "walsh_work", "admit_walsh", "affine_weights", "decode_affine_syndrome"]
