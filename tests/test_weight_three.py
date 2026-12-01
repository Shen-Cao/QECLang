"""Independent low-support oracle and versioned through-three proof regressions."""
from copy import deepcopy
from hashlib import sha256
from itertools import combinations, product
import json

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.analysis.low_weight import certify_low_weight, check_low_weight, low_weight_id
from qeclang.codes import CSSCode
from qeclang.constructions import steane

V1 = 'qeclang.low_weight.v1'
V2 = 'qeclang.low_weight.v2'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode()


def reseal(value, *, domain=None):
    record = deepcopy(value)
    body = {key: item for key, item in record.items() if key != 'record_id'}
    domain = (record['schema']+'\0').encode() if domain is None else domain
    record['record_id'] = sha256(domain + canonical(body)).hexdigest()
    return record


def span(rows):
    result = {0}
    for row in rows:
        result |= {value ^ row for value in tuple(result)}
    return frozenset(result)


def basis(space):
    selected, generated = [], {0}
    for word in sorted(space):
        if word not in generated:
            selected.append(word)
            generated |= {value ^ word for value in tuple(generated)}
    assert generated == set(space)
    return tuple(selected)


def syndrome_zero(rows, word):
    return all((row & word).bit_count() % 2 == 0 for row in rows)


def low_logicals(code, sector, through=3):
    same, opposite = (code.hx, code.hz) if sector == 'x' else (code.hz, code.hx)
    boundaries = span(same.rows)
    return {sum(1 << site for site in sites)
            for weight in range(1, min(through, code.n)+1)
            for sites in combinations(range(code.n), weight)
            if syndrome_zero(opposite.rows, sum(1 << site for site in sites))
            and sum(1 << site for site in sites) not in boundaries}


def obligations(code, sector):
    """Literal cubic test oracle; production is expected to use quadratic lookup."""
    opposite = code.hz if sector == 'x' else code.hx
    columns = [tuple((row >> site) & 1 for row in opposite.rows) for site in range(code.n)]
    groups = {}
    for site, column in enumerate(columns):
        groups.setdefault(column, []).append(site)
    units = [(site,) for site, column in enumerate(columns) if not any(column)]
    nonzero_groups = [sites for column, sites in groups.items() if any(column)]
    stars = sorted((sites[0], site) for sites in nonzero_groups for site in sites[1:])
    representatives = sorted(sites[0] for sites in nonzero_groups)
    triples = [sites for sites in combinations(representatives, 3)
               if syndrome_zero(opposite.rows, sum(1 << site for site in sites))]
    return units + stars + triples


def verify_literal_memberships(code, sector, record):
    expected = obligations(code, sector)
    rows = (code.hx if sector == 'x' else code.hz).rows
    assert len(record['memberships']) == len(expected)
    for support, sites in zip(record['memberships'], expected):
        assert support == sorted(set(support))
        assert all(type(index) is int and 0 <= index < len(rows) for index in support)
        value = 0
        for index in support:
            value ^= rows[index]
        assert value == sum(1 << site for site in sites)


def state_from_columns(columns, check_bits):
    n = len(columns)
    opposite = tuple(sum(((column >> bit) & 1) << site for site, column in enumerate(columns))
                     for bit in range(check_bits))
    kernel = {word for word in range(1 << n) if syndrome_zero(opposite, word)}
    return CSSCode(M(basis(kernel), n), M(opposite, n))


@pytest.fixture(scope='module')
def hamming_state():
    return state_from_columns(tuple(range(1, 16)), 4)


@pytest.mark.parametrize('n,expected_count', [(0, 1), (1, 3), (2, 12), (3, 66)])
def test_all_tiny_valid_css_codes_against_literal_weight_membership_oracle(n, expected_count):
    vectors = tuple(range(1, 1 << n))
    spaces = {span(v for i, v in enumerate(vectors) if mask >> i & 1)
              for mask in range(1 << len(vectors))}
    codes = [CSSCode(M(basis(x), n), M(basis(z), n)) for x, z in product(spaces, repeat=2)
             if all((a & b).bit_count() % 2 == 0 for a in x for b in z)]
    assert len(codes) == expected_count
    for code, sector in product(codes, ('x', 'z')):
        logicals = low_logicals(code, sector)
        record = certify_low_weight(code, sector, through=3)
        assert record['schema'] == V2 and record['through'] == 3
        assert record == reseal(record)
        checked = check_low_weight(code, record)
        if logicals:
            assert record['status'] == 'found' and record['memberships'] is None
            witness = record['witness']['certificate']
            word, dual = int(witness['operator'], 16), int(witness['dual'], 16)
            same = code.hx if sector == 'x' else code.hz
            assert word in logicals and word.bit_count() == witness['weight'] <= 3
            assert syndrome_zero(same.rows, dual) and (word & dual).bit_count() % 2 == 1
            assert checked.status == 'checked_witness' and checked.excluded_through is None
        else:
            assert record['status'] == 'excluded' and record['witness'] is None
            verify_literal_memberships(code, sector, record)
            assert checked.status == 'checked_exclusion' and checked.excluded_through == 3
            assert checked.upper_bound is None
        assert 'distance' not in record and 'lower_bound' not in record


def test_degenerate_weight_three_cycle_is_a_boundary_not_a_logical_counterexample():
    # HZ columns 01,10,11 sum to zero, but their triple 111 is the X stabilizer.
    code = CSSCode(M((7,), 3), M((5, 6), 3))
    assert syndrome_zero(code.hz.rows, 7) and 7 in span(code.hx.rows)
    record = certify_low_weight(code, 'x', through=3)
    assert record['status'] == 'excluded' and record['memberships'] == [[0]]
    assert obligations(code, 'x') == [(0, 1, 2)]
    verify_literal_memberships(code, 'x', record)
    assert check_low_weight(code, record).status == 'checked_exclusion'
    assert len(span(code.hx.rows))*len(span(code.hz.rows)) == 1 << code.n  # k=0
    assert record['claim']['predicate'] == 'nontrivial_weight_exclusion'


def test_protected_distance_four_fixture_keeps_the_degenerate_triple():
    # Affine-function generators on GF(2)^4 have weights 8/16 and self-orthogonal
    # rows. All columns are distinct with leading 1: no cycles at weights 1..3.
    affine = (0xffff, 0xaaaa, 0xcccc, 0xf0f0, 0xff00)
    code = CSSCode(M((7,) + tuple(row << 3 for row in affine), 19),
                   M((5, 6) + tuple(row << 3 for row in affine), 19))
    for sector in ('x', 'z'):
        assert not low_logicals(code, sector)
        record = certify_low_weight(code, sector, through=3)
        assert record['status'] == 'excluded'
        verify_literal_memberships(code, sector, record)
        assert check_low_weight(code, record).excluded_through == 3
    # These two affine-plane supports give an independent weight-four upper witness.
    operator, dual = 0xf << 3, 0x1111 << 3
    assert operator.bit_count() == 4 and (operator & dual).bit_count() % 2 == 1
    assert syndrome_zero(code.hz.rows, operator) and syndrome_zero(code.hx.rows, dual)
    assert operator not in span(code.hx.rows)


def test_hamming_fifteen_has_thirty_five_memberships_not_a_legacy_n_cap(hamming_state):
    code = hamming_state
    expected = obligations(code, 'x')
    assert len(expected) == 35 > code.n
    assert all(len(sites) == 3 for sites in expected)
    assert not low_logicals(code, 'x')
    record = certify_low_weight(code, 'x', through=3, max_axis=15)
    assert record['status'] == 'excluded' and len(record['memberships']) == 35
    verify_literal_memberships(code, 'x', record)
    result = check_low_weight(code, record, max_axis=15)
    assert result.status == 'checked_exclusion' and result.excluded_through == 3


def test_units_then_stars_then_lexicographic_representative_triples():
    code = state_from_columns((0, 3, 1, 3, 2, 1, 4, 7, 5, 6), 3)
    expected = obligations(code, 'x')
    assert expected[:3] == [(0,), (1, 3), (2, 5)]
    assert expected[3:] == [(1, 2, 4), (1, 6, 7), (1, 8, 9), (2, 6, 8),
                            (2, 7, 9), (4, 6, 9), (4, 7, 8)]
    first = certify_low_weight(code, 'x', through=2)
    third = certify_low_weight(code, 'x', through=3)
    assert third['status'] == 'excluded'
    assert third['memberships'][:len(first['memberships'])] == first['memberships']
    verify_literal_memberships(code, 'x', third)
    assert check_low_weight(code, third).status == 'checked_exclusion'


@pytest.mark.parametrize('code,sector,weight', [
    (steane(), 'x', 3), (steane(), 'z', 3),
    (CSSCode(M((), 3), M((7,), 3)), 'x', 2),
    (CSSCode(M((), 1), M((), 1)), 'x', 1),
])
def test_found_counterparts_return_upper_witness_only(code, sector, weight):
    record = certify_low_weight(code, sector, through=3)
    assert record['status'] == 'found' and record['claim']['upper_bound'] == weight
    assert record['memberships'] is None
    operator = int(record['witness']['certificate']['operator'], 16)
    assert operator in low_logicals(code, sector)
    checked = check_low_weight(code, record)
    assert checked.status == 'checked_witness' and checked.upper_bound == weight
    assert checked.excluded_through is None


def test_reader_is_independent_of_producer_and_elimination(hamming_state, monkeypatch):
    import qeclang.analysis.low_weight as core
    import qeclang.analysis.low_weight_support as support
    import qeclang.analysis.low_weight_three as three
    code = hamming_state
    excluded = certify_low_weight(code, 'x', through=3)
    found_code = steane()
    found = certify_low_weight(found_code, 'x', through=3)
    def forbidden(*args, **kwargs):
        raise AssertionError('scientific reader called a producer or elimination routine')
    for name in ('rank', 'rref', 'row_basis', 'solve', 'nullspace', 'transpose', 'contains'):
        monkeypatch.setattr(M, name, forbidden)
    for name in ('certify_low_weight', '_basis', '_reduce', 'producer_targets', 'producer_targets_three'):
        monkeypatch.setattr(core, name, forbidden)
    monkeypatch.setattr(support, 'producer_targets', forbidden)
    monkeypatch.setattr(three, 'producer_targets_three', forbidden)
    assert check_low_weight(code, excluded).status == 'checked_exclusion'
    assert check_low_weight(found_code, found).status == 'checked_witness'


def test_producer_and_reader_refusals_never_release_partial_claims(hamming_state):
    code = hamming_state
    record = certify_low_weight(code, 'x', through=3)
    assert certify_low_weight(code, 'x', through=3, max_steps=record['steps']) == record
    for limit in ({'max_steps': record['steps']-1}, {'max_steps': 0}, {'max_axis': 14},
                  {'max_bits': 0}, {'max_indices': 0}):
        stopped = certify_low_weight(code, 'x', through=3, **limit)
        assert stopped['schema'] == V2 and stopped['status'] == 'budget_exhausted'
        assert stopped['claim'] is stopped['memberships'] is stopped['witness'] is None
        assert check_low_weight(code, stopped).status == 'no_evidence'
    result = check_low_weight(code, record)
    assert check_low_weight(code, record, max_steps=result.steps).status == 'checked_exclusion'
    for limit in ({'max_steps': result.steps-1}, {'max_steps': 0}, {'max_axis': 14},
                  {'max_bits': 0}, {'max_indices': 0}):
        stopped = check_low_weight(code, record, **limit)
        assert stopped.status == 'budget_exhausted'
        assert stopped.excluded_through is stopped.upper_bound is stopped.source is None
    altered = deepcopy(record)
    altered['steps'] += 10**20
    assert check_low_weight(code, reseal(altered)).steps == result.steps


def test_rehashed_missing_extra_reordered_and_wrong_memberships_fail(hamming_state):
    record = certify_low_weight(hamming_state, 'x', through=3)
    rows = record['memberships']
    assert len(rows) == 35
    alterations = [rows[:-1], rows + [[]], [rows[1], rows[0], *rows[2:]],
                   [[], *rows[1:]], [[hamming_state.hx.nrows], *rows[1:]],
                   [[True], *rows[1:]], [[0, 0], *rows[1:]]]
    for memberships in alterations:
        changed = deepcopy(record)
        changed['memberships'] = memberships
        result = check_low_weight(hamming_state, reseal(changed))
        assert result.status == 'invalid_record'
        assert result.source is result.excluded_through is result.upper_bound is None


def test_schema_through_domain_and_source_cannot_be_relabelled(hamming_state):
    record = certify_low_weight(hamming_state, 'x', through=3)
    assert low_weight_id(record) == record['record_id'] == reseal(record)['record_id']
    for changes in ({'schema': V1}, {'through': 2}, {'source': '0'*64}, {'sector': 'z'},
                    {'through': True}, {'status': 'exact'}, {'schema': 'qeclang.low_weight.v3'}):
        changed = {**record, **changes}
        if 'through' in changes:
            changed['claim'] = {'predicate': 'nontrivial_weight_exclusion', 'through': changes['through']}
        result = check_low_weight(hamming_state, reseal(changed))
        assert result.status == 'invalid_record' and result.excluded_through is None
    assert check_low_weight(hamming_state, reseal(record, domain=(V1+'\0').encode())).status == 'invalid_record'
    old = certify_low_weight(hamming_state, 'x', through=2)
    altered = {**old, 'schema': V2}
    assert check_low_weight(hamming_state, reseal(altered)).status == 'invalid_record'
    with pytest.raises(ValueError):
        certify_low_weight(hamming_state, 'x', through=1 << 4096)


def test_v1_records_remain_byte_and_step_identical():
    code = CSSCode(M((3, 4), 3), M((3,), 3))
    source = '6300f4d7fa6e55bd88868eca33061e70572c74dbffd0b359a2f35061a89136ae'
    snapshots = ((1, [[1]], 19, 'ae13b19925b6bf05e7d6ffb34e7cdeae20aedbc4ba398252e420eb4510838487'),
                 (2, [[1], [0]], 23, '48e70453504e5e37abe581d9dc643356711cf146d32c87ff962a5d91dcfc310b'))
    for through, memberships, steps, identifier in snapshots:
        expected = {'schema': V1, 'record_id': identifier, 'source': source, 'sector': 'x',
                    'through': through, 'status': 'excluded', 'steps': steps,
                    'claim': {'predicate': 'nontrivial_weight_exclusion', 'through': through},
                    'memberships': memberships, 'witness': None, 'reason': None}
        actual = certify_low_weight(code, 'x', through=through, max_steps=100000)
        assert canonical(actual) == canonical(expected)
        assert actual == reseal(actual)
        assert check_low_weight(code, actual).status == 'checked_exclusion'
    free = CSSCode(M((), 1), M((), 1))
    found = certify_low_weight(free, 'x', through=1, max_steps=100000)
    refused = certify_low_weight(free, 'x', through=2, max_steps=0)
    assert (found['schema'], found['steps'], found['record_id']) == (
        V1, 7, 'f29bc948fceaed8f06c35c85d3ac071e37bc22d0e707b3edf719e73183d04aac')
    assert (refused['schema'], refused['steps'], refused['record_id']) == (
        V1, 0, '64e35767a4079577261a711af6d56d468ab78bf59232c6ee018922ff0bbad34f')
    assert found == reseal(found) and refused == reseal(refused)
