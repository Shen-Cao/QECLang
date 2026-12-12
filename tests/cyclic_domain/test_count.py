"""Direct physical-support oracles for the independent cyclic divisor reader."""
from itertools import combinations
from math import comb

import pytest

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded, poly_mod
from qeclang.constructions.cyclic_domain import count
from qeclang.constructions.cyclic_domain.model import DivisorLimits


def _read(order, divisor, weight, anchored, support=None, **caps):
    limits = DivisorLimits(**caps)
    budget = ArithmeticBudget(limits.max_steps)
    return count.count_and_rank(order, divisor, weight, anchored, support, budget, limits)


def test_all_small_divisors_and_weights_match_literal_polynomial_division():
    for order in range(1, 9):
        modulus = (1 << order) | 1
        for divisor in range(1, modulus + 1, 2):
            if poly_mod(modulus, divisor):
                continue
            for weight in range(order + 1):
                valid = [sites for sites in combinations(range(order), weight)
                         if not poly_mod(sum(1 << site for site in sites), divisor)]
                for anchored in (False, True):
                    expected = [sites for sites in valid if not anchored or not weight or sites[0] == 0]
                    assert _read(order, divisor, weight, anchored) == (len(expected), None)
                    for rank, sites in enumerate(expected):
                        assert _read(order, divisor, weight, anchored, sites) == (len(expected), rank)


def test_a2_ranks_use_syndrome_exponents_and_anchor_condition():
    sizes = {}
    for anchored, size in ((True, 30), (False, 378)):
        sizes[anchored], rank = _read(63, 0x7c39, 5, anchored, (0, 1, 14, 16, 22))
        assert (sizes[anchored], rank) == (size, 1)
        assert _read(63, 0x7c39, 5, anchored, (0, 3, 13, 20, 42)) == (size, 4)
    assert sizes[True] * 63 == sizes[False] * 5


def test_zero_free_sites_need_no_half_tables(monkeypatch):
    def forbidden(*args):
        pytest.fail("allocated a residue table for a fully fixed support")

    monkeypatch.setattr(count, "_powers", forbidden)
    for anchored in (False, True):
        assert _read(4096, 3, 0, anchored, (), max_half_tuples=0) == (1, 0)
    assert _read(4096, 1, 1, True, (0,), max_half_tuples=0) == (1, 0)
    assert _read(4096, 3, 1, True, max_half_tuples=0) == (0, None)
    with pytest.raises(ValueError, match="divisible"):
        _read(4096, 3, 1, True, (0,))


def test_full_support_with_repeated_roots_has_only_one_split():
    support = tuple(range(128))
    for anchored in (False, True):
        assert _read(128, (1 << 128) - 1, 128, anchored, support, max_half_tuples=2) == (1, 0)
        assert _read(128, (1 << 128) + 1, 128, anchored, max_half_tuples=2) == (0, None)


@pytest.mark.parametrize("bad", [(0, 1), (1, 2, 3), (0, 4, 4), (0, 3, 2), (0, 1, 6),
                                  (0, True, 5), (0, 1.0, 4), [0, 1, 5]])
def test_invalid_support_shape_and_anchor_are_rejected(bad):
    with pytest.raises(ValueError):
        _read(6, 1, 3, True, bad)


def test_nonmembers_never_receive_a_rank_even_in_a_nonempty_domain():
    assert _read(6, 5, 2, True, (0, 4)) == (2, 1)
    with pytest.raises(ValueError, match="divisible"):
        _read(6, 5, 2, True, (0, 3))


def test_half_count_and_shared_arithmetic_ceiling_are_separate(monkeypatch):
    sites = (0, 1, 2, 3, 4, 5)
    halves = 2 * comb(10, 3)
    policy = DivisorLimits(max_half_tuples=halves)
    budget = ArithmeticBudget()
    budget.charge(11)
    assert count.count_and_rank(13, 1, 6, False, sites, budget, policy) == (comb(13, 6), 0)
    remaining = budget.used - 11
    assert _read(13, 1, 6, False, sites, max_steps=remaining) == (comb(13, 6), 0)
    with pytest.raises(WorkLimitExceeded):
        _read(13, 1, 6, False, sites, max_steps=remaining - 1)

    def forbidden(*args):
        pytest.fail("counting began before half tuple admission")

    monkeypatch.setattr(count, "_powers", forbidden)
    for caps in (dict(max_terms=5), dict(max_order=12), dict(max_half_tuples=halves - 1), dict(max_steps=1)):
        with pytest.raises(WorkLimitExceeded):
            _read(13, 1, 6, False, sites, **caps)
