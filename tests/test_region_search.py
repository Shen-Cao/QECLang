"""Independent finite-coordinate and budget tests for regional logical search."""
from dataclasses import fields, replace
from itertools import combinations, product
import json
from random import Random

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.analysis.certificate_io import presentation_fingerprint, verify_certificate_record
from qeclang.analysis.region import RegionSearchLimits, find_region_logical
from qeclang.codes import CSSCode
from qeclang.constructions import steane, toric


def span(rows):
    result = {0}
    for row in rows:
        result |= {word ^ row for word in tuple(result)}
    return result


def basis(space):
    rows, generated = [], {0}
    for word in sorted(space):
        if word not in generated:
            rows.append(word)
            generated |= {value ^ word for value in tuple(generated)}
    return tuple(rows)


def cycle(rows, word):
    return all((row & word).bit_count() % 2 == 0 for row in rows)


def oracle(code, sector, region):
    same, opposite = (code.hx, code.hz) if sector == 'x' else (code.hz, code.hx)
    words = {sum(((local >> j) & 1) << site for j, site in enumerate(region))
             for local in range(1 << len(region))}
    cycles = {word for word in words if cycle(opposite.rows, word)}
    logicals = cycles - span(same.rows)
    return cycles, logicals


def assert_certificate(code, sector, region, result):
    certificate = result['upper_witness']
    assert verify_certificate_record(code, certificate)
    assert certificate['source'] == presentation_fingerprint(code) == result['source']
    assert certificate['claim']['sector'] == sector
    operator = int(certificate['certificate']['operator'], 16)
    dual = int(certificate['certificate']['dual'], 16)
    mask = sum(1 << site for site in region)
    assert operator & ~mask == 0
    same, opposite = (code.hx, code.hz) if sector == 'x' else (code.hz, code.hx)
    assert cycle(opposite.rows, operator) and cycle(same.rows, dual)
    assert (operator & dual).bit_count() % 2 == 1
    assert operator.bit_count() == result['upper_bound']
    assert result['upper_assurance'] == 'independently_checked'


def check_completed(code, sector, region):
    result = find_region_logical(code, sector, region)
    cycles, logicals = oracle(code, sector, region)
    assert result['status'] == 'completed' and result['stage'] == 'complete'
    assert result['kernel_dimension'] == len(cycles).bit_length()-1
    visits = len(cycles)-1 if logicals else 0
    assert result['candidates_started'] == result['candidates_classified'] == visits
    assert result['scope'] == 'region_supported_sector_logicals'
    assert result['region'] == sorted(region)
    assurance = 'exhaustive_computation' if logicals else 'kernel_inclusion_computation'
    assert result['regional_assurance'] == assurance
    assert 'lower_bound' not in result and 'distance' not in result and 'k' not in result
    if logicals:
        expected = min(word.bit_count() for word in logicals)
        assert result['outcome'] == 'witness'
        assert result['regional_minimum'] == result['upper_bound'] == expected
        assert_certificate(code, sector, region, result)
    else:
        assert result['outcome'] == 'no_logical_in_region'
        assert result['upper_witness'] is result['upper_bound'] is result['regional_minimum'] is None
    return result


@pytest.mark.parametrize('n,count', [(0, 1), (1, 3), (2, 12), (3, 66)])
def test_all_tiny_css_spaces_and_every_region_against_literal_oracle(n, count):
    words = tuple(range(1, 1 << n))
    spaces = {frozenset(span(word for i, word in enumerate(words) if mask >> i & 1))
              for mask in range(1 << len(words))}
    codes = [CSSCode(M(basis(x), n), M(basis(z), n)) for x, z in product(spaces, repeat=2)
             if all((a & b).bit_count() % 2 == 0 for a in x for b in z)]
    assert len(codes) == count
    regions = [sites for size in range(n+1) for sites in combinations(range(n), size)]
    for code, sector, region in product(codes, ('x', 'z'), regions):
        check_completed(code, sector, region)


def test_seeded_codes_keep_redundancy_and_noncontiguous_physical_coordinates():
    rng = Random(78211)
    for n in range(4, 10):
        for _ in range(10):
            hx = tuple(rng.randrange(1 << n) for _ in range(rng.randrange(4)))
            possible = [word for word in range(1 << n) if cycle(hx, word)]
            hz = tuple(rng.choice(possible) for _ in range(rng.randrange(4)))
            if hx:
                hx += (hx[0], 0)
            if hz:
                hz += (0, hz[-1])
            code = CSSCode(M(hx, n), M(hz, n))
            region = rng.sample(range(n), rng.randrange(n+1))
            for sector in ('x', 'z'):
                check_completed(code, sector, region)


@pytest.mark.parametrize('sector', ['x', 'z'])
def test_crossing_generators_can_cancel_outside_the_region(sector):
    checks, opposite = M((0b0101, 0b0110), 4), M((0b0111,), 4)
    code = CSSCode(checks, opposite) if sector == 'x' else CSSCode(opposite, checks)
    assert all(row & ~0b0011 for row in checks.rows)
    assert checks.rows[0] ^ checks.rows[1] == 0b0011
    result = check_completed(code, sector, [0, 1])
    assert result['kernel_dimension'] == 1 and result['outcome'] == 'no_logical_in_region'
    # The fourth qubit is globally free, despite absence of regional logicals.
    free = check_completed(code, sector, [3])
    assert free['upper_bound'] == 1


def test_regional_minimum_is_not_global_distance():
    # An X repetition logical of weight three, plus a free physical qubit.
    code = CSSCode(M((), 4), M((3, 6), 4))
    region = check_completed(code, 'x', [0, 1, 2])
    full = check_completed(code, 'x', range(4))
    assert region['regional_minimum'] == 3 and full['regional_minimum'] == 1
    assert region['upper_bound'] == 3 and 'global_distance' not in region


def test_zero_logicals_and_empty_region_do_not_get_a_finite_distance():
    state = CSSCode(M((3,), 2), M((3,), 2))
    result = check_completed(state, 'x', [0, 1])
    assert result['outcome'] == 'no_logical_in_region' and result['kernel_dimension'] == 1
    free = CSSCode(M((), 2), M((), 2))
    empty = check_completed(free, 'z', [])
    assert empty['kernel_dimension'] == 0 and empty['candidates_started'] == 0


def test_large_stabilizer_kernel_shortcuts_under_zero_candidate_budget(monkeypatch):
    import qeclang.analysis.region as region
    # Forty regional |+> factors plus a globally free qubit outside the region.
    code = CSSCode(M(tuple(1 << site for site in range(40)), 41), M((), 41))
    def forbidden(*args, **kwargs):
        raise AssertionError('kernel inclusion must not attempt a logical certificate')
    monkeypatch.setattr(region, '_certify', forbidden)
    result = find_region_logical(code, 'x', range(40), limits=RegionSearchLimits(max_candidates=0))
    assert result['status'] == 'completed' and result['outcome'] == 'no_logical_in_region'
    assert result['kernel_dimension'] == 40
    assert result['candidates_started'] == result['candidates_classified'] == 0
    assert result['regional_assurance'] == 'kernel_inclusion_computation'
    assert result['upper_witness'] is result['upper_bound'] is result['regional_minimum'] is None
    assert 'k' not in result and 'global_distance' not in result
    stopped = find_region_logical(code, 'x', range(40), limits=RegionSearchLimits(
        max_candidates=0, max_steps=result['steps']-1))
    assert stopped['status'] == 'budget_exhausted' and stopped['stage'] == 'kernel_inclusion'
    assert stopped['regional_assurance'] is None and stopped['outcome'] == 'unresolved'


def test_span_is_streamed_with_one_gray_update_per_nonzero_cycle(monkeypatch):
    import qeclang.analysis.region as region
    code = CSSCode(M((), 64), M((), 64))
    seen, native = [], region._certify
    def recording(code, sector, word, residual, *args):
        seen.append((word, residual))
        return native(code, sector, word, residual, *args)
    monkeypatch.setattr(region, '_certify', recording)
    result = find_region_logical(code, 'x', range(64), limits=RegionSearchLimits(max_candidates=17))
    assert result['status'] == 'budget_exhausted'
    assert result['stop']['resource'] == 'max_candidates'
    assert result['candidates_started'] == result['candidates_classified'] == 17
    assert result['kernel_dimension'] == 64 and result['upper_bound'] == 1
    assert result['regional_minimum'] is None and result['regional_assurance'] is None
    assert seen == [(1, 1)]
    assert_certificate(code, 'x', range(64), result)


def test_every_candidate_cutoff_keeps_only_verified_upper_evidence():
    code = steane()
    complete = find_region_logical(code, 'x', range(code.n))
    for count in range(complete['candidates_started']+1):
        result = find_region_logical(code, 'x', range(code.n), limits=RegionSearchLimits(max_candidates=count))
        assert result['candidates_started'] == result['candidates_classified'] == count
        if count < complete['candidates_started']:
            assert result['status'] == 'budget_exhausted' and result['regional_minimum'] is None
        else:
            assert result['status'] == 'completed' and result['regional_minimum'] == 3
        if result['upper_witness']:
            assert_certificate(code, 'x', range(code.n), result)
        else:
            assert result['upper_bound'] is None


def test_every_work_cutoff_preserves_counters_and_certified_partial_results():
    code = steane()
    full = find_region_logical(code, 'x', range(code.n))
    saw = set()
    for allowance in range(full['steps']+1):
        result = find_region_logical(code, 'x', range(code.n), limits=RegionSearchLimits(max_steps=allowance))
        assert 0 <= result['steps'] <= allowance
        assert result['candidates_classified'] <= result['candidates_started'] <= full['candidates_started']
        if result['upper_witness']:
            assert_certificate(code, 'x', range(code.n), result)
        if allowance < full['steps']:
            assert result['status'] == 'budget_exhausted' and result['regional_minimum'] is None
            assert result['regional_assurance'] is None
            saw.add(result['stage'])
        else:
            assert result['status'] == 'completed' and result['regional_minimum'] == 3
    assert {'admission', 'kernel', 'stabilizer_basis', 'residuals', 'kernel_inclusion',
            'enumeration', 'certification'} <= saw


def test_interrupted_improvement_keeps_the_previous_verified_witness():
    # Gray vectors are 011,111,100: the last one improves weight two to one.
    code = CSSCode(M((), 3), M((3,), 3))
    complete = find_region_logical(code, 'x', range(3))
    assert complete['upper_bound'] == 1
    retained = []
    for allowance in range(complete['steps']):
        result = find_region_logical(code, 'x', range(3), limits=RegionSearchLimits(max_steps=allowance))
        if result['stage'] == 'certification' and result['candidates_classified'] == 3:
            assert result['upper_bound'] == 2
            assert int(result['upper_witness']['certificate']['operator'], 16) == 3
            assert result['status'] == 'budget_exhausted' and result['regional_minimum'] is None
            assert_certificate(code, 'x', range(3), result)
            retained.append(result)
    assert retained


def test_payload_cap_is_checked_before_kernel_allocation_and_has_exact_boundary(monkeypatch):
    import qeclang.analysis.region as region
    code = steane()
    complete = find_region_logical(code, 'x', range(code.n))
    assert find_region_logical(code, 'x', range(code.n), limits=RegionSearchLimits(
        max_matrix_bits=complete['payload_bits']))['status'] == 'completed'
    def forbidden(*args, **kwargs):
        raise AssertionError('kernel allocated before resource admission')
    monkeypatch.setattr(region, '_kernel', forbidden)
    for kwargs in ({'max_matrix_bits': complete['payload_bits']-1}, {'max_axis': 6}, {'max_region': 6}):
        result = find_region_logical(code, 'x', range(code.n), limits=RegionSearchLimits(**kwargs))
        assert result['status'] == 'budget_exhausted'
        assert result['upper_witness'] is None and result['kernel_dimension'] is None
    wide = CSSCode(M((), 10**9), M((), 10**9))
    result = find_region_logical(wide, 'x', [0], limits=RegionSearchLimits(max_axis=10**9, max_matrix_bits=0))
    assert result['status'] == 'budget_exhausted'


def test_region_iterator_consumption_is_bounded_and_input_order_is_canonical():
    code = CSSCode(M((), 10), M((), 10))
    visits = []
    def sites():
        for value in range(1000000):
            visits.append(value)
            yield value
    result = find_region_logical(code, 'x', sites(), limits=RegionSearchLimits(max_region=3))
    assert result['status'] == 'budget_exhausted' and visits == [0, 1, 2, 3]
    assert find_region_logical(code, 'x', [7, 1, 5]) == find_region_logical(code, 'x', [1, 5, 7])


def test_valid_certificate_is_bound_to_the_original_full_presentation():
    code = CSSCode(M((5, 6), 4), M((7,), 4))
    result = find_region_logical(code, 'x', [3])
    reordered = CSSCode(M((6, 5), 4), code.hz)
    assert verify_certificate_record(code, result['upper_witness'])
    assert not verify_certificate_record(reordered, result['upper_witness'])
    json.dumps(result, allow_nan=False)


def test_preparation_and_certification_do_not_use_unmetered_matrix_elimination(monkeypatch):
    code = toric(3)
    def forbidden(*args, **kwargs):
        raise AssertionError('unmetered whole-matrix linear algebra was called')
    for method in ('rank', 'solve', 'row_basis', 'rref', 'nullspace', 'contains', 'transpose'):
        monkeypatch.setattr(M, method, forbidden)
    result = find_region_logical(code, 'x', range(9))
    assert result['status'] == 'completed' and result['upper_bound'] == 3
    assert_certificate(code, 'x', range(9), result)


def test_invalid_inputs_and_strict_limits():
    code = steane()
    with pytest.raises(TypeError):
        find_region_logical(code.hx, 'x', [])
    with pytest.raises(TypeError):
        find_region_logical(code, 'x', [], limits={})
    for sector in ('pauli', None, True):
        with pytest.raises(ValueError):
            find_region_logical(code, sector, [])
    for region in ([0, 0], [-1], [7], [True], [1.0]):
        with pytest.raises(ValueError):
            find_region_logical(code, 'x', region)
    for item in fields(RegionSearchLimits):
        for value in (-1, True, 1.5):
            with pytest.raises(ValueError):
                replace(RegionSearchLimits(), **{item.name: value})
