"""Bounded coordinate admission for a scalar binomial over a finite abelian group."""
from dataclasses import dataclass

from qeclang.algebra.polynomial import WorkLimitExceeded


@dataclass(frozen=True)
class ProductSource:
    orders: tuple[int, ...]
    p: tuple[int, ...]
    q: tuple[int, ...]
    volume: int
    fingerprint: str


def product_parameters(orders, supports, work):
    """Return the two coordinate differences and group volume before fingerprinting.

    The caller has checked the number of factors and both support cardinalities.
    Charge one group per order and per input term coordinate. Tuple ordering
    fixes the sign of each difference before its coordinatewise reduction.
    """
    bits = work.limits.max_integer_bits
    max_volume = ((1 << bits) - 1) // 2
    volume = 1
    for order in orders:
        work.charge()
        if order.bit_length() > bits or volume > max_volume // order:
            raise WorkLimitExceeded("physical length exceeds max_integer_bits")
        volume *= order
    differences = []
    for terms in supports:
        left, right = terms
        for point in (left, right):
            for coordinate in point:
                work.charge()
                if coordinate.bit_length() > bits:
                    raise WorkLimitExceeded("binomial coordinate exceeds max_integer_bits")
        if right < left:
            left, right = right, left
        differences.append(tuple((b-a) % order for a, b, order in zip(left, right, orders)))
    return differences[0], differences[1], volume
