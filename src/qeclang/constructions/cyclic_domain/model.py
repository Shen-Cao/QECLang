"""Binary polynomial seed constraints and finite combinatorial admission."""
from dataclasses import dataclass, fields
import re

from qeclang.algebra.polynomial import WorkLimitExceeded, poly_mod


SPEC = "qeclang.cyclic_divisor_spec.v1"
COUNT = "qeclang.cyclic_divisor_count.v1"
CHOICE = "qeclang.cyclic_divisor_choice.v1"
_HEX = re.compile(r"0x[1-9a-f][0-9a-f]*")


@dataclass(frozen=True, slots=True)
class DivisorLimits:
    """Bound orders, per-seed weights, half tuples per weight and verification work.

    max_steps caps domain preparation or independent counting. max_chart_steps
    separately governs one exact polynomial chart. Both count operation groups,
    excluding Python overhead, JSON encoding and hashing.
    """
    max_order: int = 4096
    max_terms: int = 128
    max_half_tuples: int = 500_000
    max_steps: int = 10_000_000
    max_chart_steps: int = 10_000_000

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{field.name} must be a nonnegative bounded integer")


@dataclass(frozen=True, slots=True)
class CyclicDivisorSpec:
    """Require both Z-syndrome polynomials A* and B to vanish modulo divisor."""
    order: int
    divisor: int
    weight_a: int
    weight_b: int
    anchored: bool = True

    def __post_init__(self):
        if type(self.order) is not int or self.order < 1 or self.order.bit_length() > 63:
            raise ValueError("expected a positive bounded cyclic order")
        if (type(self.divisor) is not int or self.divisor <= 0 or not self.divisor & 1
                or self.divisor.bit_length() > self.order + 1):
            raise ValueError("expected a binary divisor with constant coefficient one and degree at most L")
        for weight in (self.weight_a, self.weight_b):
            if type(weight) is not int or not 0 <= weight <= self.order:
                raise ValueError("seed weight must lie between zero and the order")
        if type(self.anchored) is not bool:
            raise ValueError("anchored must be boolean")

    @property
    def dimension_floor(self):
        return 2 * (self.divisor.bit_length() - 1)

    def to_dict(self):
        return dict(schema=SPEC, order=self.order, divisor=hex(self.divisor),
                    weight_a=self.weight_a, weight_b=self.weight_b, anchored=self.anchored)

    @classmethod
    def from_dict(cls, data):
        if (type(data) is not dict or set(data) != {"schema", "order", "divisor", "weight_a",
                                                  "weight_b", "anchored"} or data["schema"] != SPEC):
            raise ValueError("invalid cyclic divisor specification")
        word, order = data["divisor"], data["order"]
        if (type(order) is not int or order < 1 or order.bit_length() > 63
                or type(word) is not str or len(word) > order//4 + 3 or not _HEX.fullmatch(word)):
            raise ValueError("divisor must be a positive canonical lowercase hexadecimal polynomial")
        return cls(order, int(word, 16), data["weight_a"], data["weight_b"], data["anchored"])


def validate_spec(spec, budget, limits):
    """Verify the modulus identity before any counting or monomial table allocation."""
    if not isinstance(spec, CyclicDivisorSpec) or not isinstance(limits, DivisorLimits):
        raise TypeError("expected CyclicDivisorSpec and DivisorLimits")
    if spec.order > limits.max_order:
        raise WorkLimitExceeded("cyclic order exceeds max_order")
    if max(spec.weight_a, spec.weight_b) > limits.max_terms:
        raise WorkLimitExceeded("seed weight exceeds max_terms")
    budget.charge(spec.order + 1)
    if poly_mod((1 << spec.order) | 1, spec.divisor, budget=budget):
        raise ValueError("specified polynomial does not divide x^L+1")


def _tuples(n, k, available, budget):
    count = 1
    for j in range(1, min(k, n-k) + 1):
        budget.charge()
        count = count * (n-j+1) // j
        if count > available:
            raise WorkLimitExceeded("support enumeration exceeds max_half_tuples")
    if count > available:
        raise WorkLimitExceeded("support enumeration exceeds max_half_tuples")
    return count


def split_size(order, weight, anchored, budget, limits):
    """Bound both sorted halves before constructing any combination iterator."""
    if order > limits.max_order or weight > limits.max_terms:
        raise WorkLimitExceeded("cyclic order or weight exceeds its allowance")
    start = int(anchored and weight > 0)
    n, free = order - start, weight - start
    h = free // 2
    t = free - h
    if not free:
        budget.charge()
        return start, h, t
    left = _tuples(n-t, h, limits.max_half_tuples, budget)
    right = _tuples(n-h, t, limits.max_half_tuples-left, budget)
    budget.charge((h+1)*left + (t+1)*right)
    return start, h, t
