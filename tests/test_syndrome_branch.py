"""Independent small-code and adversarial checks of syndrome-branch evidence."""
from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
from random import Random

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.analysis.certificate_io import verify_certificate_record
from qeclang.analysis.syndrome_branch import certify_syndrome_branch
from qeclang.analysis.syndrome_branch_check import check_syndrome_branch
from qeclang.codes import CSSCode
from qeclang.constructions import steane, toric

SCHEMA = 'qeclang.syndrome_branch.v1'


def seal(record):
    result = deepcopy(record)
    body = {key: value for key, value in result.items() if key != 'record_id'}
    data = json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode()
    result['record_id'] = sha256((result['schema']+'\0').encode()+data).hexdigest()
    return result


def span(rows):
    values = {0}
    for row in rows:
        values |= {word ^ row for word in tuple(values)}
    return values


def basis(space):
    rows, generated = [], {0}
    for word in sorted(space):
        if word not in generated:
            rows.append(word)
            generated |= {value ^ word for value in tuple(generated)}
    return tuple(rows)


def logicals(code, sector, through):
    same, opposite = (code.hx, code.hz) if sector == 'x' else (code.hz, code.hx)
    boundaries = span(same.rows)
    return {word for word in range(1, 1 << code.n) if word.bit_count() <= through
            and word not in boundaries and all((word & row).bit_count() % 2 == 0 for row in opposite.rows)}


def memberships_are_literal(code, sector, record):
    rows = (code.hx if sector == 'x' else code.hz).rows
    operators = []
    for entry in record['memberships']:
        value = 0
        assert entry['generators'] == sorted(set(entry['generators']))
        for index in entry['generators']:
            value ^= rows[index]
        assert value == int(entry['operator'], 16) != 0
        assert value.bit_count() <= record['through']
        operators.append(value)
    assert operators == sorted(set(operators))


def check_oracle(code, sector, through, permutations=()):
    expected = logicals(code, sector, through)
    record = certify_syndrome_branch(code, sector, through, permutations=permutations)
    assert record['schema'] == SCHEMA and record == seal(record)
    review = check_syndrome_branch(code, record)
    if expected:
        assert record['status'] == 'found' and record['memberships'] is None
        certificate = record['witness']
        assert verify_certificate_record(code, certificate)
        assert int(certificate['certificate']['operator'], 16) in expected
        assert review.status == 'checked_witness' and review.upper_bound == certificate['claim']['distance_upper_bound']
        assert review.excluded_through is None
    else:
        assert record['status'] == 'excluded' and record['witness'] is None
        memberships_are_literal(code, sector, record)
        assert review.status == 'checked_exclusion' and review.excluded_through == through, review
        assert review.upper_bound is None
    assert 'lower_bound' not in record and 'distance' not in record
    return record


def false_exclusion(record, memberships=(), permutations=None):
    result = {**record, 'status': 'excluded', 'witness': None, 'reason': None,
              'claim': {'predicate': 'nontrivial_weight_exclusion', 'through': record['through']},
              'memberships': list(memberships)}
    if permutations is not None:
        result['permutations'] = permutations
    return seal(result)


@pytest.mark.parametrize('n,count', [(0, 1), (1, 3), (2, 12), (3, 66)])
def test_all_tiny_css_spaces_match_literal_logical_enumeration(n, count):
    vectors = tuple(range(1, 1 << n))
    spaces = {frozenset(span(word for i, word in enumerate(vectors) if mask >> i & 1))
              for mask in range(1 << len(vectors))}
    codes = [CSSCode(M(basis(x), n), M(basis(z), n)) for x, z in product(spaces, repeat=2)
             if all((a & b).bit_count() % 2 == 0 for a in x for b in z)]
    assert len(codes) == count
    for code, sector, through in product(codes, ('x', 'z'), range(1, n+3)):
        check_oracle(code, sector, through)


def test_seeded_redundant_presentations_and_both_sectors():
    random = Random(67126)
    for n in range(4, 10):
        for _ in range(8):
            hx = tuple(random.randrange(1 << n) for _ in range(random.randrange(4)))
            allowed = [word for word in range(1 << n) if all((word & row).bit_count() % 2 == 0 for row in hx)]
            hz = tuple(random.choice(allowed) for _ in range(random.randrange(4)))
            if hx:
                hx += (0, hx[0])
            if hz:
                hz += (hz[-1], 0)
            code = CSSCode(M(hx, n), M(hz, n))
            for sector, through in product(('x', 'z'), (1, 2, 3, min(5, n))):
                check_oracle(code, sector, through)


def test_later_branch_may_need_an_unrelated_smaller_physical_site():
    code = CSSCode(M((), 3), M((0b101, 0b110), 3))
    # Root0 selects row101 and site2, then must still permit site1 to make111.
    record = check_oracle(code, 'x', 3)
    assert record['witness']['certificate']['operator'] == '0x7'
    assert check_syndrome_branch(code, false_exclusion(record)).status == 'invalid_record'


def test_duplicate_violated_rows_share_capacity_and_cannot_form_a_disjoint_packing():
    code = CSSCode(M((), 2), M((3, 3, 3, 3), 2))
    record = check_oracle(code, 'x', 2)
    assert record['claim']['upper_bound'] == 2
    assert check_syndrome_branch(code, false_exclusion(record)).status == 'invalid_record'
    # Satisfied rows do not demand additional sites in a packing bound.
    other = CSSCode(M((), 4), M((3, 4, 8), 4))
    found = check_oracle(other, 'x', 2)
    assert check_syndrome_branch(other, false_exclusion(found)).status == 'invalid_record'


def test_zero_syndrome_stabilizer_termination_does_not_hide_other_logicals():
    code = CSSCode(M((1,), 2), M((), 2))
    record = check_oracle(code, 'x', 2)
    assert record['claim']['upper_bound'] == 1
    stock = [{'operator': '0x1', 'generators': [0]}]
    assert check_syndrome_branch(code, false_exclusion(record, stock)).status == 'invalid_record'


@pytest.mark.parametrize('n', [3, 4, 5, 6])
def test_verified_translation_orbits_and_distances_above_the_bound(n):
    checks = tuple((1 << i) | (1 << ((i+1) % n)) for i in range(n))
    code = CSSCode(M(((1 << n)-1,), n), M(checks, n))
    rotation = list(range(1, n)) + [0]
    for through in (n-1, n, n+1):
        record = check_oracle(code, 'x', through, [rotation])
        assert record['status'] == 'excluded'
    free = CSSCode(M((), n), M(checks, n))
    assert check_oracle(free, 'x', n-1, [rotation])['status'] == 'excluded'
    assert check_oracle(free, 'x', n, [rotation])['claim']['upper_bound'] == n


def test_interleaved_orbits_exclude_earlier_orbits_without_excluding_later_sites():
    code = CSSCode(M((21,), 6), M((5, 20, 17, 10, 40, 34), 6))
    rotation = [2, 3, 4, 5, 0, 1]  # Orbits {0,2,4} and {1,3,5}.
    record = check_oracle(code, 'x', 3, [rotation])
    assert record['witness']['certificate']['operator'] == '0x2a'
    stock = [{'operator': '0x15', 'generators': [0]}]
    assert check_syndrome_branch(code, false_exclusion(record, stock)).status == 'invalid_record'


@pytest.mark.parametrize('sector', ['x', 'z'])
def test_symmetries_must_preserve_both_raw_sector_multisets(sector):
    same, other = M((1,), 2), M((), 2)
    code = CSSCode(same, other) if sector == 'x' else CSSCode(other, same)
    record = certify_syndrome_branch(code, sector, 1)
    fake = false_exclusion(record, [{'operator': '0x1', 'generators': [0]}], [[1, 0]])
    review = check_syndrome_branch(code, fake)
    assert review.status == 'invalid_record' and 'multisets' in review.reason
    with pytest.raises(ValueError, match='multisets'):
        certify_syndrome_branch(code, sector, 1, permutations=[[1, 0]])
    # Equal row spaces alone do not meet this deliberately stronger contract.
    repeated = CSSCode(M((1, 1, 2), 2), M((), 2))
    honest = certify_syndrome_branch(repeated, 'x', 1)
    assert check_syndrome_branch(repeated, seal({**honest, 'permutations': [[1, 0]]})).status == 'invalid_record'


@pytest.fixture(scope='module')
def stock():
    code = CSSCode(M((1, 2, 4, 8), 4), M((), 4))
    record = certify_syndrome_branch(code, 'x', 3)
    assert [entry['operator'] for entry in record['memberships']] == ['0x1', '0x2', '0x4', '0x8']
    return code, record


def test_missing_extra_reordered_and_false_leaf_memberships_fail_after_rehash(stock):
    code, record = stock
    entries = record['memberships']
    extra = [entries[0], entries[1], {'operator': '0x3', 'generators': [0, 1]}, *entries[2:]]
    false = deepcopy(entries)
    false[0]['generators'] = [1]
    variants = [entries[:-1], extra, list(reversed(entries)), entries+[entries[-1]], false]
    for memberships in variants:
        review = check_syndrome_branch(code, seal({**record, 'memberships': memberships}))
        assert review.status == 'invalid_record'
        assert review.source is review.upper_bound is review.excluded_through is None
    for value in ('0x0', '0x01', '0x10'):
        altered = deepcopy(entries)
        altered[0]['operator'] = value
        assert check_syndrome_branch(code, seal({**record, 'memberships': altered})).status == 'invalid_record'


def test_removing_or_adding_symmetry_requires_corresponding_leaf_coverage(stock):
    code, record = stock
    rotation = [1, 2, 3, 0]
    symmetric = certify_syndrome_branch(code, 'x', 3, permutations=[rotation])
    assert len(symmetric['memberships']) == 1
    assert check_syndrome_branch(code, seal({**symmetric, 'permutations': []})).status == 'invalid_record'
    assert check_syndrome_branch(code, seal({**record, 'permutations': [rotation]})).status == 'invalid_record'


def test_historical_nodes_and_steps_never_determine_reader_work_or_coverage(stock):
    code, record = stock
    expected = check_syndrome_branch(code, record)
    for nodes, steps in ((0, 0), (10**30, 10**30)):
        changed = seal({**record, 'nodes': nodes, 'steps': steps})
        assert check_syndrome_branch(code, changed) == expected
    missing = seal({**record, 'memberships': [], 'nodes': 10**30, 'steps': 10**30})
    assert check_syndrome_branch(code, missing).status == 'invalid_record'


def test_reader_is_independent_of_producer_and_all_elimination(stock, monkeypatch):
    import qeclang.analysis.syndrome_branch as producer
    import qeclang.algebra.tracked as tracked
    code, record = stock
    found_code = steane()
    found = certify_syndrome_branch(found_code, 'x', 3)
    def forbidden(*args, **kwargs):
        raise AssertionError('reader invoked producer/search/elimination')
    monkeypatch.setattr(producer, 'certify_syndrome_branch', forbidden)
    monkeypatch.setattr(producer._Search, 'run', forbidden)
    monkeypatch.setattr(producer._Search, '_choices', forbidden)
    for name in ('tracked_basis', 'tracked_reduce'):
        monkeypatch.setattr(producer, name, forbidden)
        monkeypatch.setattr(tracked, name, forbidden)
    for name in ('rank', 'solve', 'row_basis', 'rref', 'nullspace', 'contains', 'transpose'):
        monkeypatch.setattr(M, name, forbidden)
    assert check_syndrome_branch(code, record).status == 'checked_exclusion'
    assert check_syndrome_branch(found_code, found).status == 'checked_witness'


def test_all_reader_work_cutoffs_release_no_partial_scientific_claim(stock):
    code, record = stock
    complete = check_syndrome_branch(code, record)
    for allowance in range(complete.steps):
        result = check_syndrome_branch(code, record, max_steps=allowance)
        assert result.status == 'budget_exhausted' and result.steps <= allowance
        assert result.source is result.sector is result.excluded_through is result.upper_bound is None
    assert check_syndrome_branch(code, record, max_steps=complete.steps) == complete


def test_reader_axis_payload_and_shared_index_budgets(stock):
    code, _ = stock
    record = certify_syndrome_branch(code, 'x', 3, permutations=[[1, 2, 3, 0]])
    indices = 4 + sum(len(entry['generators']) for entry in record['memberships'])
    assert check_syndrome_branch(code, record, max_indices=indices).status == 'checked_exclusion'
    for options in ({'max_axis': 3}, {'max_bits': 0}, {'max_indices': indices-1}):
        result = check_syndrome_branch(code, record, **options)
        assert result.status == 'budget_exhausted' and result.excluded_through is None
    low, high = 0, 100_000
    while low < high:
        middle = (low+high)//2
        result = check_syndrome_branch(code, record, max_bits=middle)
        if result.status == 'checked_exclusion':
            high = middle
        else:
            assert result.status == 'budget_exhausted'
            low = middle+1
    assert check_syndrome_branch(code, record, max_bits=low).status == 'checked_exclusion'
    assert check_syndrome_branch(code, record, max_bits=low-1).status == 'budget_exhausted'


def test_huge_empty_axes_refuse_before_symmetry_or_column_allocation(monkeypatch):
    import qeclang.analysis.syndrome_branch_check as reader
    code = CSSCode(M((), 10**9), M((), 10**9))
    refused = certify_syndrome_branch(code, 'x', 3)
    proposed = false_exclusion(refused)
    def forbidden(*args, **kwargs):
        raise AssertionError('large orbit/column allocation preceded workspace admission')
    monkeypatch.setattr(reader, 'verify_symmetries', forbidden)
    monkeypatch.setattr(reader, '_columns', forbidden)
    result = check_syndrome_branch(code, proposed, max_axis=10**9, max_bits=0)
    assert result.status == 'budget_exhausted' and result.excluded_through is None


def test_large_requested_depth_remains_a_predicate_not_a_finite_distance(stock):
    code, _ = stock
    record = certify_syndrome_branch(code, 'x', 1 << 1000)
    assert record['status'] == 'excluded'
    checked = check_syndrome_branch(code, record)
    assert checked.status == 'checked_exclusion' and checked.excluded_through == 1 << 1000
    assert checked.upper_bound is None


def test_producer_refusals_are_source_bound_no_evidence(stock):
    code, record = stock
    for options in ({'max_steps': 0}, {'max_axis': 3}, {'max_bits': 0}, {'max_indices': 0},
                    {'max_steps': record['steps']-1}):
        refused = certify_syndrome_branch(code, 'x', 3, **options)
        assert refused['status'] == 'budget_exhausted'
        assert refused['claim'] is refused['memberships'] is refused['witness'] is None
        review = check_syndrome_branch(code, refused)
        assert review.status == 'no_evidence' and review.excluded_through is review.upper_bound is None
        bad = seal({**refused, 'memberships': []})
        assert check_syndrome_branch(code, bad).status == 'invalid_record'


def test_schema_bindings_and_found_witnesses_are_checked(stock):
    code, record = stock
    for changes in ({'schema': 'qeclang.syndrome_branch.v2'}, {'source': '0'*64}, {'sector': 'z'},
                    {'nodes': True}, {'steps': -1}, {'through': True}, {'status': 'exact'},
                    {'permutations': [[0, 0, 2, 3]]}, {'permutations': [[False, 1, 2, 3]]}):
        assert check_syndrome_branch(code, seal({**record, **changes})).status == 'invalid_record'
    found_code = steane()
    found = certify_syndrome_branch(found_code, 'x', 3)
    for key, value in (('operator', '0x0'), ('dual', '0x0'), ('weight', True)):
        changed = deepcopy(found)
        changed['witness']['certificate'][key] = value
        result = check_syndrome_branch(found_code, seal(changed))
        assert result.status == 'invalid_record' and result.upper_bound is None


def test_sparse_toric_example_without_symmetry_has_checked_exclusion_then_upper():
    code = toric(4)
    excluded = certify_syndrome_branch(code, 'x', 3)
    assert excluded['status'] == 'excluded'
    assert check_syndrome_branch(code, excluded).excluded_through == 3
    found = certify_syndrome_branch(code, 'x', 4)
    assert found['status'] == 'found' and found['claim']['upper_bound'] == 4
    assert check_syndrome_branch(code, found).upper_bound == 4
