"""Independent checks of anchored support counts and pair multiplicities."""
from collections import Counter
from dataclasses import replace
from itertools import product
from math import comb

import pytest

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded, poly_gcd
from qeclang.constructions.cyclic_rate import recount as reader
from qeclang.constructions.cyclic_rate.model import CyclicRateSpec, RateLimits


def _read(spec, limits=RateLimits()):
    budget = ArithmeticBudget(limits.max_steps)
    result = reader.recount(spec, budget, limits)
    return result, budget.used


def test_all_small_weight_pairs_match_direct_cartesian_oracle_including_filtered_classes():
    for order in range(1, 9):
        f = (1 << order) | 1
        anchored = [[v for v in range(1 << order) if v.bit_count() == w and (not v or v & 1)]
                    for w in range(order + 1)]
        for a, b in product(range(order + 1), repeat=2):
            (left, right, pairs), _ = _read(CyclicRateSpec(order, a, b, min_k=2 * order))
            assert left == Counter(poly_gcd(f, x) for x in anchored[a])
            assert right == Counter(poly_gcd(f, y) for y in anchored[b])
            assert pairs == Counter(poly_gcd(poly_gcd(f, x), y)
                                    for x, y in product(anchored[a], anchored[b]))


def test_repeated_roots_persist_and_equal_weights_reuse_one_pass(monkeypatch):
    spec = CyclicRateSpec(8, 2, 2)
    word_visits = []
    gcd_calls = []
    visit, gcd = reader._words, reader._gcd

    def track_words(order, weight):
        word_visits.append((order, weight))
        return visit(order, weight)

    def track_gcd(x, y, budget):
        gcd_calls.append((x, y))
        return gcd(x, y, budget)

    monkeypatch.setattr(reader, "_words", track_words)
    monkeypatch.setattr(reader, "_gcd", track_gcd)
    (left, right, pairs), _ = _read(spec, RateLimits(max_supports=7, max_groups=3, max_products=9))
    assert left == right == {0x3: 4, 0x5: 2, 0x11: 1}
    assert pairs == {0x3: 40, 0x5: 8, 0x11: 1}
    assert word_visits == [(8, 2)]
    assert len(gcd_calls) == 7 + 9


def test_zero_and_full_support_at_the_maximum_weight():
    order = 128
    f = (1 << order) | 1
    full = (1 << order) - 1
    result, _ = _read(CyclicRateSpec(order, 0, order), RateLimits(max_supports=2))
    assert result == ({f: 1}, {full: 1}, {full: 1})


def test_pair_histogram_can_exceed_both_individual_group_counts():
    spec = CyclicRateSpec(18, 2, 16)
    policy = RateLimits(max_groups=6, max_products=25, max_supports=17 + comb(17, 15))
    (left, right, pairs), _ = _read(spec, policy)
    assert (len(left), len(right), len(pairs)) == (5, 5, 6)
    assert sum(pairs.values()) == 17 * comb(17, 15)
    for name in ("max_groups", "max_products", "max_supports"):
        with pytest.raises(WorkLimitExceeded, match=name):
            _read(spec, replace(policy, **{name: getattr(policy, name) - 1}))


def test_exact_step_boundary_includes_the_final_binary_gcd():
    spec = CyclicRateSpec(15, 3, 4)
    expected, cost = _read(spec)
    limits = RateLimits(max_steps=cost + 3)
    budget = ArithmeticBudget(limits.max_steps)
    budget.charge(3)
    assert reader.recount(spec, budget, limits) == expected
    assert budget.used == limits.max_steps
    budget = ArithmeticBudget(cost - 1)
    with pytest.raises(WorkLimitExceeded, match="max_steps"):
        reader.recount(spec, budget, limits)
    assert budget.used == cost - 1


def test_shape_and_population_caps_precede_word_generation(monkeypatch):
    def forbidden(*args):
        pytest.fail("recount traversed supports before admission")

    monkeypatch.setattr(reader, "_words", forbidden)
    for cap in (dict(max_order=62), dict(max_terms=4), dict(max_bits=127),
                dict(max_supports=557844), dict(max_steps=100)):
        with pytest.raises(WorkLimitExceeded):
            _read(CyclicRateSpec(63, 5, 5), RateLimits(**cap))
