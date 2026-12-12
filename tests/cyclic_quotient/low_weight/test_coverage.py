"""Independent column and span controls for sparse cyclic layer coverage."""
from itertools import combinations, product

import pytest

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from qeclang.analysis.cyclic_quotient.low_weight.coverage import coverage
from qeclang.analysis.cyclic_quotient.low_weight.patterns import representatives


def _columns(patterns, order):
    return [sum(1 << ((check + site) % order) for check in offsets)
            for offsets in patterns for site in range(order)]


def _physical_targets(columns, order):
    """Scan the complete labeled columns to find the least possible sites."""
    blocks = (range(order), range(order, 2 * order))
    empty = tuple((block.start,) for block in blocks if not columns[block.start])
    if empty:
        return empty, (), ()
    pairs, triples = set(), set()
    for block in blocks:
        first = block.start
        for other in blocks:
            matches = [site for site in other if site > first and columns[site] == columns[first]]
            if matches:
                pairs.add((first, min(matches)))
            for second in other:
                if first == second:
                    continue
                target = columns[first] ^ columns[second]
                matches = [site for site in block if columns[site] == target]
                if matches:
                    triples.add(tuple(sorted((first, second, min(matches)))))
    return empty, tuple(sorted(pairs)), tuple(sorted(triples))


def _reduce(word, basis):
    while word and word.bit_length() in basis:
        word ^= basis[word.bit_length()]
    return word


def _check_span(columns, order, layers):
    """Every closed support through each weight must follow from translated representatives."""
    basis = {}
    for weight, layer in enumerate(layers, start=1):
        for sites in layer:
            for delta in range(order):
                shifted = (site // order * order + (site + delta) % order for site in sites)
                word = _reduce(sum(1 << site for site in shifted), basis)
                if word:
                    basis[word.bit_length()] = word
        for sites in combinations(range(2 * order), weight):
            syndrome = 0
            for site in sites:
                syndrome ^= columns[site]
            if not syndrome:
                assert not _reduce(sum(1 << site for site in sites), basis)


def test_sparse_layers_match_physical_columns_and_generate_closed_words():
    for order in range(1, 6):
        seeds = [tuple(i for i in range(order) if mask >> i & 1) for mask in range(1 << order)]
        for patterns in product(seeds, repeat=2):
            columns = _columns(patterns, order)
            layers = tuple(coverage(patterns, order, w, ArithmeticBudget(), 128) for w in (1, 2, 3))
            assert layers == _physical_targets(columns, order)
            if all(patterns):
                generated = tuple(representatives(patterns, order, w, ArithmeticBudget(), 128)
                                  for w in (1, 2, 3))
                assert generated == layers
                _check_span(columns, order, layers)


def test_least_positive_period_and_first_cross_match_wrap_at_origin():
    patterns = ((0, 3), (1, 4))
    assert coverage(patterns, 6, 2, ArithmeticBudget(), 3) == ((0, 3), (0, 8), (6, 9))


def test_sparse_reader_cost_depends_on_degrees_even_for_huge_orders():
    for order in (17, 2**1024):
        budget = ArithmeticBudget(256)
        layer = coverage(((0, 1), (0, 2)), order, 3, budget, 2)
        assert layer == ((0, 1, order), (0, order - 1, 2 * order - 1))


@pytest.mark.parametrize("patterns,weight", [
    (((), ()), 1), (((0, 3), (1, 4)), 2), (((0, 3), (0, 1, 3, 4)), 3),
])
def test_reader_work_and_distinct_obligation_caps(patterns, weight):
    budget = ArithmeticBudget()
    layer = coverage(patterns, 6, weight, budget, 100)
    assert coverage(patterns, 6, weight, ArithmeticBudget(budget.used), len(layer)) == layer
    with pytest.raises(WorkLimitExceeded, match="max_steps"):
        coverage(patterns, 6, weight, ArithmeticBudget(budget.used - 1), len(layer))
    with pytest.raises(WorkLimitExceeded, match="max_obligations"):
        coverage(patterns, 6, weight, ArithmeticBudget(), len(layer) - 1)


def test_odd_seeds_skip_pairwise_triple_scans():
    patterns = (tuple(range(501)), tuple(range(700, 1201)))
    assert coverage(patterns, 2500, 3, ArithmeticBudget(1100), 0) == ()
