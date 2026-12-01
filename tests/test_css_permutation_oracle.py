"""Independent finite-set oracle for sector-preserving qubit-permutation search."""
from itertools import permutations, product

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.catalog.permutation import PermutationLimits, find_css_permutation
from qeclang.codes import CSSCode
from qeclang.constructions import steane


def span(rows):
    """Set closure, deliberately independent of all matrix elimination helpers."""
    result = {0}
    for row in rows:
        result |= {word ^ row for word in tuple(result)}
    return frozenset(result)


def move(word, permutation):
    return sum(((word >> old) & 1) << new for old, new in enumerate(permutation))


def oracle(source, target):
    if source.n != target.n:
        return False
    sx, sz = span(source.hx.rows), span(source.hz.rows)
    tx, tz = span(target.hx.rows), span(target.hz.rows)
    return any(frozenset(move(word, p) for word in sx) == tx
               and frozenset(move(word, p) for word in sz) == tz
               for p in permutations(range(source.n)))


def independent_basis(space):
    selected, reached = [], {0}
    for word in sorted(space):
        if word not in reached:
            selected.append(word)
            reached |= {row ^ word for row in tuple(reached)}
    assert reached == set(space)
    return tuple(selected)


def tiny_codes(n):
    vectors = range(1, 1 << n)
    spaces = {span(v for bit, v in enumerate(vectors) if subset >> bit & 1)
              for subset in range(1 << ((1 << n)-1))}
    ordered = sorted(spaces, key=lambda values: (len(values), tuple(sorted(values))))
    return [CSSCode(M(independent_basis(x), n), M(independent_basis(z), n))
            for x, z in product(ordered, repeat=2)
            if all((a & b).bit_count() % 2 == 0 for a in x for b in z)]


def verify_returned_maps(source, target, result):
    """Validate the complete witness without calling the product's verifier."""
    assert result['status'] == 'verified'
    p = result['permutation']
    assert type(p) is list and len(p) == source.n == target.n
    assert all(type(site) is int for site in p)
    assert sorted(p) == list(range(source.n))
    assert result['source'] == presentation_fingerprint(source)
    assert result['target'] == presentation_fingerprint(target)
    x = tuple(move(row, p) for row in source.hx.rows)
    z = tuple(move(row, p) for row in source.hz.rows)
    maps = result['maps']
    assert type(maps) is dict and set(maps) == {'x_forward', 'x_reverse', 'z_forward', 'z_reverse'}
    for key, old_rows, expected_rows in (
        ('x_forward', x, target.hx.rows), ('x_reverse', target.hx.rows, x),
        ('z_forward', z, target.hz.rows), ('z_reverse', target.hz.rows, z)):
        assert type(maps[key]) is list and len(maps[key]) == len(expected_rows)
        for coefficients, expected in zip(maps[key], expected_rows):
            assert type(coefficients) is list
            assert all(type(index) is int and 0 <= index < len(old_rows) for index in coefficients)
            assert coefficients == sorted(set(coefficients))
            actual = 0
            for index in coefficients:
                actual ^= old_rows[index]
            assert actual == expected
    assert span(x) == span(target.hx.rows)
    assert span(z) == span(target.hz.rows)
    assert result['complete_in_scope'] is True
    assert result['exhaustive'] is False


@pytest.mark.parametrize('n,expected_count', [(0, 1), (1, 3), (2, 12), (3, 66)])
def test_all_tiny_css_row_spaces_against_exhaustive_permutation_oracle(n, expected_count):
    codes = tiny_codes(n)
    assert len(codes) == expected_count
    for source, target in product(codes, repeat=2):
        expected = oracle(source, target)
        result = find_css_permutation(source, target)
        assert result['status'] == ('verified' if expected else 'inequivalent'), (
            n, source.hx.rows, source.hz.rows, target.hx.rows, target.hz.rows, result)
        if expected:
            verify_returned_maps(source, target, result)
        else:
            assert result['complete_in_scope'] is True
            assert result['permutation'] is result['maps'] is None
            assert type(result['exhaustive']) is bool


def change_presentation(rows):
    result = list(reversed(rows)) + [0]
    if rows:
        result.append(rows[0])
    if len(rows) >= 2:
        result[0] ^= rows[0]
        result.append(rows[-1])
    assert span(result) == span(rows)
    return tuple(result)


@pytest.mark.parametrize('case', ['asymmetric', 'steane'])
def test_unknown_permutation_survives_arbitrary_generators_redundancy_and_zero_rows(case):
    if case == 'steane':
        source = steane()
        planted = [6, 0, 3, 5, 1, 4, 2]
    else:
        source = CSSCode(M((3, 12), 5), M((15,), 5))
        planted = [4, 2, 0, 1, 3]
    target = CSSCode(M(tuple(move(row, planted) for row in change_presentation(source.hx.rows)), source.n),
                     M(tuple(move(row, planted) for row in change_presentation(source.hz.rows)), source.n))
    assert target.hx.nrows != source.hx.nrows and target.hz.nrows != source.hz.nrows
    result = find_css_permutation(source, target,
                                  limits=PermutationLimits(max_nodes=100000, max_steps=5000000))
    verify_returned_maps(source, target, result)
    # An automorphism can yield a different correct witness than the planted map.
    assert oracle(source, target)


def test_zero_width_and_empty_sector_maps_retain_original_generator_counts():
    source = CSSCode(M((), 0), M((), 0))
    target = CSSCode(M((0, 0, 0), 0), M((0, 0), 0))
    verify_returned_maps(source, target, find_css_permutation(source, target))
    source = CSSCode(M((), 3), M((3, 6), 3))
    target = CSSCode(M((0,), 3), M((5, 6, 3, 0), 3))
    assert oracle(source, target)
    verify_returned_maps(source, target, find_css_permutation(source, target))


def logical_count(code):
    return code.n - (len(span(code.hx.rows)).bit_length()-1) - (len(span(code.hz.rows)).bit_length()-1)


def test_equal_n_k_is_insufficient_and_sector_swaps_are_outside_scope():
    distance_two = CSSCode(M((15,), 4), M((15,), 4))
    distance_one = CSSCode(M((3,), 4), M((12,), 4))
    assert logical_count(distance_two) == logical_count(distance_one) == 2
    assert not oracle(distance_two, distance_one)
    result = find_css_permutation(distance_two, distance_one)
    assert result['status'] == 'inequivalent' and result['complete_in_scope'] is True
    repetition = CSSCode(M((), 3), M((3, 6), 3))
    exchanged = CSSCode(M((3, 6), 3), M((), 3))
    assert logical_count(repetition) == logical_count(exchanged) == 1
    assert not oracle(repetition, exchanged)
    assert find_css_permutation(repetition, exchanged)['status'] == 'inequivalent'


def test_different_physical_widths_have_no_bijection():
    source = CSSCode(M((), 2), M((), 2))
    target = CSSCode(M((), 3), M((), 3))
    assert not oracle(source, target)
    result = find_css_permutation(source, target)
    assert result['status'] == 'inequivalent'
    assert result['complete_in_scope'] is True
    assert result['permutation'] is result['maps'] is None


@pytest.mark.parametrize('limits', [PermutationLimits(max_nodes=0), PermutationLimits(max_steps=0)])
def test_exhausted_positive_queries_remain_unresolved_not_inequivalent(limits):
    source = CSSCode(M((1,), 3), M((), 3))
    target = CSSCode(M((2,), 3), M((), 3))
    assert oracle(source, target)
    result = find_css_permutation(source, target, limits=limits)
    assert result['status'] == 'unresolved', result
    assert result['complete_in_scope'] is result['exhaustive'] is False
    assert result['permutation'] is result['maps'] is None
    assert result['nodes'] <= limits.max_nodes and result['steps'] <= limits.max_steps
    assert result['reason']


def test_identity_fast_path_does_not_require_search_nodes_but_maps_still_have_budgets():
    source = CSSCode(M((1,), 2), M((), 2))
    target = CSSCode(M((1, 0, 1), 2), M((0,), 2))
    result = find_css_permutation(source, target, limits=PermutationLimits(max_nodes=0))
    verify_returned_maps(source, target, result)
    assert result['nodes'] == 0
    for limits in (PermutationLimits(max_map_indices=0), PermutationLimits(max_map_bits=0)):
        result = find_css_permutation(source, target, limits=limits)
        assert result['status'] == 'unresolved', result
        assert result['permutation'] is result['maps'] is None
        assert result['complete_in_scope'] is False


def test_input_caps_refuse_before_fingerprinting_or_large_analysis():
    source = CSSCode(M((3,), 3), M((), 3))
    for limits in (PermutationLimits(max_axis=2), PermutationLimits(max_matrix_bits=0)):
        result = find_css_permutation(source, source, limits=limits)
        assert result['status'] == 'unresolved'
        assert result['source'] is result['target'] is None
        assert result['permutation'] is result['maps'] is None
        assert result['nodes'] == result['steps'] == 0


def test_repeated_queries_return_deterministic_scoped_evidence():
    source = CSSCode(M((3, 12), 4), M((15,), 4))
    target = CSSCode(M((5, 10, 15, 0), 4), M((15, 0), 4))
    first = find_css_permutation(source, target)
    second = find_css_permutation(source, target)
    assert first == second
    assert first['scope']
    verify_returned_maps(source, target, first)


def test_negative_search_exhaustion_and_just_short_budgets_use_independent_oracle():
    # The X spaces are even parity on all four sites, versus even parity on
    # three sites plus a free fourth coordinate. Both have dimension three,
    # empty Z spaces, and four distinct nonzero X/sum-space column signatures.
    source = CSSCode(M((9, 10, 12), 4), M((), 4))
    target = CSSCode(M((5, 6, 8), 4), M((), 4))
    assert logical_count(source) == logical_count(target) == 1
    for code in (source, target):
        columns = [sum(((row >> site) & 1) << j for j, row in enumerate(code.hx.rows))
                   for site in range(code.n)]
        assert len(set(columns)) == 4 and 0 not in columns
        assert len(span(code.hx.rows)) == len(span(code.hx.rows + code.hz.rows)) == 8
    assert not oracle(source, target)
    complete = find_css_permutation(source, target)
    assert complete['status'] == 'inequivalent' and complete['reason'] == 'search_exhausted'
    assert complete['nodes'] > 0 and complete['leaf_tests'] > 0
    assert complete['exhaustive'] is complete['complete_in_scope'] is True
    assert complete['permutation'] is complete['maps'] is None
    for limits in (PermutationLimits(max_nodes=complete['nodes']-1),
                   PermutationLimits(max_steps=complete['steps']-1)):
        incomplete = find_css_permutation(source, target, limits=limits)
        assert incomplete['status'] == 'unresolved'
        assert incomplete['exhaustive'] is incomplete['complete_in_scope'] is False
        assert incomplete['permutation'] is incomplete['maps'] is None
        assert incomplete['nodes'] <= limits.max_nodes
        assert incomplete['steps'] <= limits.max_steps
