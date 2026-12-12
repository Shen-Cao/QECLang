"""Check the complete lexicographic indexing map independently on small supports."""
from dataclasses import FrozenInstanceError, replace
from itertools import combinations, product
from math import comb

import pytest

from qeclang.algebra.polynomial import WorkLimitExceeded, poly_mod
from qeclang.constructions.cyclic_domain import (
    CyclicDivisorDomain, CyclicDivisorSpec, DivisorLimits, build_cyclic_domain, index,
)
from qeclang.experiments.study import _candidate


def test_mixed_weights_and_arbitrary_periods_against_lexicographic_product():
    for order in range(1, 6):
        modulus = (1 << order) | 1
        for divisor in range(1, modulus+1, 2):
            if poly_mod(modulus, divisor):
                continue
            for anchored in (True, False):
                supports = [[s for s in combinations(range(order), weight)
                             if (not s or not anchored or s[0] == 0)
                             and not poly_mod(sum(1 << j for j in s), divisor)]
                            for weight in range(order+1)]
                for a, b in product(range(order+1), repeat=2):
                    domain = build_cyclic_domain(CyclicDivisorSpec(order, divisor, a, b, anchored))
                    assert domain.count_a == len(supports[a]) and domain.count_b == len(supports[b])
                    assert domain.size == len(supports[a])*len(supports[b])
                    for i, (left, right) in enumerate(product(supports[a], supports[b])):
                        lift = _candidate([(-j) % order for j in left], right, order)
                        assert domain.select(i) == lift
                        assert domain.rank(lift) == i


def test_index_shares_weight_table_and_detaches_summary():
    domain = build_cyclic_domain(CyclicDivisorSpec(101, 1, 5, 5))
    assert domain._a is domain._b and domain.size == comb(100, 4)**2
    for i in (0, 1, domain.size//2, domain.size-1):
        assert domain.rank(domain.select(i)) == i
    data = domain.summary()
    data["spec"]["order"] = 7
    assert domain.spec.order == 101
    with pytest.raises(FrozenInstanceError):
        domain.steps = 0
    with pytest.raises(TypeError):
        CyclicDivisorDomain()


@pytest.mark.parametrize("a,b", [((0,), (0, 2)), ((1, 2), (0, 2)), ((0, 5), (0, 2)), ((0, 4), (0, 3))])
def test_rank_rejects_nonmembers(a, b):
    domain = build_cyclic_domain(CyclicDivisorSpec(6, 5, 2, 2))
    with pytest.raises(ValueError):
        domain.rank(_candidate(a, b, 6))
    for value in (-1, True, domain.size, 0.5):
        with pytest.raises(ValueError):
            domain.select(value)


def test_half_budget_stops_before_combinations(monkeypatch):
    def forbidden(*args):
        pytest.fail("entered half enumeration before size admission")

    spec = CyclicDivisorSpec(63, 0x7c39, 5, 5)
    tuples = 2*comb(60, 2)
    limits = DivisorLimits(max_half_tuples=tuples)
    domain = build_cyclic_domain(spec, limits=limits)
    assert domain.size == 900
    monkeypatch.setattr(index, "combinations", forbidden)
    for policy in (replace(limits, max_terms=4), replace(limits, max_order=62),
                   replace(limits, max_half_tuples=tuples-1), replace(limits, max_steps=domain.steps-1)):
        with pytest.raises(WorkLimitExceeded):
            build_cyclic_domain(spec, limits=policy)
    with pytest.raises(WorkLimitExceeded):
        build_cyclic_domain(CyclicDivisorSpec(4096, 1, 127, 127))
    with pytest.raises(ValueError, match="divide"):
        build_cyclic_domain(CyclicDivisorSpec(7, 0x7, 3, 3))


def test_zero_eligible_and_zero_weight_are_different():
    for anchored in (False, True):
        spec = CyclicDivisorSpec(8, 0x101, 0, 0, anchored)
        free = build_cyclic_domain(spec, limits=DivisorLimits(max_half_tuples=0))
        assert free.size == 1 and free.rank(free.select(0)) == 0
        no_pair = build_cyclic_domain(replace(spec, weight_b=1))
        assert no_pair.count_a == 1 and no_pair.count_b == no_pair.size == 0
        with pytest.raises(ValueError):
            no_pair.select(0)
