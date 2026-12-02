from itertools import product
from math import prod
from types import SimpleNamespace

import pytest

from qeclang.analysis.binomial_index import component_index


class Meter:
    def __init__(self, cap=100_000):
        self.cap = cap
        self.steps = 0

    def charge(self):
        if self.steps == self.cap:
            raise ValueError("arithmetic cap reached")
        self.steps += 1


def source(orders, p, q):
    return SimpleNamespace(orders=orders, p=p, q=q, volume=prod(orders))


def enumerated_index(orders, p, q):
    zero = (0,)*len(orders)
    seen, todo = {zero}, [zero]
    while todo:
        point = todo.pop()
        for generator in (p, q):
            nxt = tuple((x+y) % m for x, y, m in zip(point, generator, orders))
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return prod(orders)//len(seen)


@pytest.mark.parametrize("orders", [(2, 2), (2, 3), (2, 2, 2), (2, 3, 4), (1, 2, 1, 3)])
def test_maximal_minor_gcd_equals_direct_subgroup_enumeration(orders):
    vectors = list(product(*(range(m) for m in orders)))
    for p, q in product(vectors, repeat=2):
        expected = enumerated_index(orders, p, q)
        assert component_index(source(orders, p, q), Meter()) == expected
        # Signed coordinate differences give the same generated subgroup.
        assert component_index(source(orders, p, tuple(-x for x in q)), Meter()) == expected


def test_two_column_determinants_need_all_retained_diagonal_factors():
    assert component_index(source((2, 2), (1, 0), (0, 1)), Meter()) == 1
    assert component_index(source((2, 2, 7), (1, 0, 0), (0, 1, 0)), Meter()) == 7
    assert component_index(source((4, 6, 8), (0, 2, 0), (0, 4, 0)), Meter()) == 64


def test_zero_minors_are_charged_before_processing_and_can_exhaust_the_reader():
    r = 8
    data = source((2,)*r, (0,)*r, (0,)*r)
    limit = 2*r+r*(r-1)//2
    meter = Meter(limit)
    assert component_index(data, meter) == 2**r and meter.steps == limit
    short = Meter(limit-1)
    with pytest.raises(ValueError, match="arithmetic cap"):
        component_index(data, short)
    assert short.steps == limit-1
