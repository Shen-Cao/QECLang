"""Literal finite-support oracles for version-three exclusion certificates."""
from copy import deepcopy
from hashlib import sha256
from itertools import combinations, product
import json
from math import comb
from random import Random

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.analysis.low_weight import certify_low_weight, check_low_weight, low_weight_id
from qeclang.codes import CSSCode
from qeclang.constructions import steane, toric

V3 = 'qeclang.low_weight.v3'


def reseal(record):
    result = deepcopy(record)
    body = {key: value for key, value in result.items() if key != 'record_id'}
    encoded = json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode()
    result['record_id'] = sha256((result['schema']+'\0').encode()+encoded).hexdigest()
    return result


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
    assert generated == set(space)
    return tuple(rows)


def syndrome(rows, word):
    return tuple((row & word).bit_count() % 2 for row in rows)


def supports(n, weight):
    for sites in combinations(range(n), weight):
        yield sum(1 << site for site in sites)


def literal_obligations(code, sector, through):
    """Independent order oracle, with literal support lists and syndrome tuples."""
    rows = (code.hz if sector == 'x' else code.hx).rows
    effective = min(through, code.n)
    half = effective // 2
    representatives, obligations = {}, []
    for weight in range(half+1):
        for word in supports(code.n, weight):
            key = syndrome(rows, word)
            if key not in representatives:
                representatives[key] = word
            else:
                first = representatives[key]
                obligations.append((word ^ first, word, first, 'small'))
    if effective % 2:
        for word in supports(code.n, half+1):
            key = syndrome(rows, word)
            if key in representatives and word != representatives[key]:
                first = representatives[key]
                obligations.append((word ^ first, word, first, 'large'))
    return obligations


def literal_logicals(code, sector, through):
    same, opposite = (code.hx, code.hz) if sector == 'x' else (code.hz, code.hx)
    boundaries = span(same.rows)
    return {word for weight in range(1, min(through, code.n)+1)
            for word in supports(code.n, weight)
            if not any(syndrome(opposite.rows, word)) and word not in boundaries}


def check_memberships(code, sector, through, record):
    expected = literal_obligations(code, sector, through)
    rows = (code.hx if sector == 'x' else code.hz).rows
    assert len(record['memberships']) == len(expected)
    for coefficients, (required, *_details) in zip(record['memberships'], expected):
        assert coefficients == sorted(set(coefficients))
        assert all(type(index) is int and 0 <= index < len(rows) for index in coefficients)
        actual = 0
        for index in coefficients:
            actual ^= rows[index]
        assert actual == required != 0


def check_witness(code, sector, through, record):
    same, opposite = (code.hx, code.hz) if sector == 'x' else (code.hz, code.hx)
    witness = record['witness']['certificate']
    word, dual = int(witness['operator'], 16), int(witness['dual'], 16)
    assert word.bit_length() <= code.n and dual.bit_length() <= code.n
    assert not any(syndrome(opposite.rows, word))
    assert not any(syndrome(same.rows, dual))
    assert (word & dual).bit_count() % 2 == 1
    assert 1 <= word.bit_count() == witness['weight'] == record['claim']['upper_bound'] <= min(through, code.n)
    return word


def check_oracle(code, sector, through):
    logicals = literal_logicals(code, sector, through)
    record = certify_low_weight(code, sector, through=through)
    assert record['schema'] == V3 and record['through'] == through
    assert record == reseal(record) and low_weight_id(record) == record['record_id']
    review = check_low_weight(code, record)
    if logicals:
        assert record['status'] == 'found' and record['memberships'] is None
        assert check_witness(code, sector, through, record) in logicals
        assert review.status == 'checked_witness' and review.upper_bound == record['claim']['upper_bound']
        assert review.excluded_through is None
    else:
        assert record['status'] == 'excluded' and record['witness'] is None
        check_memberships(code, sector, through, record)
        assert review.status == 'checked_exclusion' and review.excluded_through == through
        assert review.upper_bound is None
    assert 'distance' not in record and 'lower_bound' not in record
    return record


@pytest.mark.parametrize('n,expected_count', [(0, 1), (1, 3), (2, 12), (3, 66)])
def test_all_tiny_valid_css_spaces_with_depths_four_five_six_and_beyond_n(n, expected_count):
    nonzero = tuple(range(1, 1 << n))
    spaces = {frozenset(span(word for i, word in enumerate(nonzero) if mask >> i & 1))
              for mask in range(1 << len(nonzero))}
    codes = [CSSCode(M(basis(x), n), M(basis(z), n)) for x, z in product(spaces, repeat=2)
             if all((a & b).bit_count() % 2 == 0 for a in x for b in z)]
    assert len(codes) == expected_count
    for code, sector, through in product(codes, ('x', 'z'), (4, 5, 6, n+7)):
        check_oracle(code, sector, through)


def test_seeded_redundant_presentations_against_full_support_search():
    random = Random(0xC5516)
    for n in range(4, 9):
        for _ in range(8):
            hx = tuple(random.randrange(1 << n) for _ in range(random.randrange(4)))
            orthogonal = [word for word in range(1 << n) if not any(syndrome(hx, word))]
            hz = tuple(random.choice(orthogonal) for _ in range(random.randrange(4)))
            if hx:
                hx += (0, hx[0])
            if hz:
                hz += (hz[-1], 0)
            code = CSSCode(M(hx, n), M(hz, n))
            for sector, through in product(('x', 'z'), (4, 5, 6)):
                check_oracle(code, sector, through)


@pytest.fixture(scope='module')
def parity_state():
    # All even supports are X stabilizers; each nonzero HZ column is identical.
    # A collision is not evidence of a logical error in this degenerate state.
    return CSSCode(M((3, 6, 12, 24, 48), 6), M((63,), 6))


def test_odd_overlapping_halves_and_repeated_stabilizer_obligations_are_retained(parity_state):
    code = parity_state
    expected = literal_obligations(code, 'x', 5)
    assert len(expected) == 40 > code.n
    assert sum(phase == 'large' for _, _, _, phase in expected) == comb(6, 3)
    assert any(phase == 'large' and (left & right) and word.bit_count() == 2
               for word, left, right, phase in expected)
    assert any(phase == 'large' and not (left & right) and word.bit_count() == 4
               for word, left, right, phase in expected)
    assert len({word for word, *_ in expected}) < len(expected)
    assert all(word in span(code.hx.rows) for word, *_ in expected)
    record = certify_low_weight(code, 'x', through=5)
    assert record['status'] == 'excluded'
    check_memberships(code, 'x', 5, record)
    assert check_low_weight(code, record).status == 'checked_exclusion'


def test_even_halves_can_overlap_and_generate_weight_one_boundaries():
    columns = (3, 0, 1, 2, 3, 1)
    hz = tuple(sum(((column >> bit) & 1) << site for site, column in enumerate(columns)) for bit in range(2))
    kernel = {word for word in range(1 << len(columns)) if not any(syndrome(hz, word))}
    code = CSSCode(M(basis(kernel), len(columns)), M(hz, len(columns)))
    expected = literal_obligations(code, 'x', 4)
    assert any(left & right and word.bit_count() == 1 for word, left, right, _ in expected)
    record = check_oracle(code, 'x', 4)
    assert record['status'] == 'excluded'


def test_depth_above_n_clamps_enumeration_but_preserves_requested_predicate(parity_state):
    baseline = certify_low_weight(parity_state, 'x', through=6)
    for through in (7, 20, 1 << 1000):
        record = certify_low_weight(parity_state, 'x', through=through)
        assert record['status'] == 'excluded' and record['through'] == through
        assert record['claim']['through'] == through
        assert record['memberships'] == baseline['memberships'] and record['steps'] == baseline['steps']
        assert check_low_weight(parity_state, record).excluded_through == through
    # A positive-k repetition code has no X logical below seven, but one at seven.
    code = CSSCode(M((), 7), M(tuple(3 << i for i in range(6)), 7))
    for through in (4, 5, 6):
        assert check_oracle(code, 'x', through)['status'] == 'excluded'
    for through in (7, 8, 100):
        record = check_oracle(code, 'x', through)
        assert record['claim']['upper_bound'] == 7


@pytest.mark.parametrize('weight', [4, 5, 6])
def test_first_logical_can_occur_at_each_new_even_or_odd_depth(weight):
    code = CSSCode(M((), weight), M(tuple(3 << i for i in range(weight-1)), weight))
    below = certify_low_weight(code, 'x', through=weight-1)
    assert below['status'] == 'excluded'
    found = check_oracle(code, 'x', weight)
    assert found['status'] == 'found' and found['claim']['upper_bound'] == weight


def test_positive_code_with_low_weight_stabilizers_excludes_through_six(parity_state):
    # A degenerate stabilizer-state summand plus one protected repetition qubit.
    code = CSSCode(M(parity_state.hx.rows, 13),
                   M(parity_state.hz.rows + tuple((3 << i) << 6 for i in range(6)), 13))
    assert len(span(code.hx.rows))*len(span(code.hz.rows)) == 1 << 12
    for through in (4, 5, 6):
        record = check_oracle(code, 'x', through)
        assert record['status'] == 'excluded' and record['memberships']
    found = check_oracle(code, 'x', 7)
    assert found['claim']['upper_bound'] == 7


@pytest.mark.parametrize('sector', ['x', 'z'])
def test_sparse_toric_five_has_exclusion_through_four_and_witness_at_five(sector):
    code = toric(5)
    assert code.n == 50 and max(row.bit_count() for row in code.hx.rows + code.hz.rows) == 4
    excluded = certify_low_weight(code, sector, through=4)
    assert excluded['status'] == 'excluded'
    check_memberships(code, sector, 4, excluded)
    assert check_low_weight(code, excluded).excluded_through == 4
    found = certify_low_weight(code, sector, through=5)
    assert found['status'] == 'found'
    assert check_witness(code, sector, 5, found).bit_count() == 5
    assert check_low_weight(code, found).upper_bound == 5


def test_reader_never_invokes_producer_or_elimination(parity_state, monkeypatch):
    import qeclang.analysis.low_weight as core
    import qeclang.analysis.low_weight_half as half
    excluded = certify_low_weight(parity_state, 'x', through=5)
    code = CSSCode(M((), 7), M(tuple(3 << i for i in range(6)), 7))
    found = certify_low_weight(code, 'x', through=7)
    def forbidden(*args, **kwargs):
        raise AssertionError('independent reader reached producer/elimination')
    for name in ('rank', 'rref', 'row_basis', 'solve', 'nullspace', 'transpose', 'contains'):
        monkeypatch.setattr(M, name, forbidden)
    for name in ('certify_low_weight', '_basis', '_reduce', 'producer_targets_half'):
        monkeypatch.setattr(core, name, forbidden)
    monkeypatch.setattr(half, 'producer_targets_half', forbidden)
    monkeypatch.setattr(half, '_producer_supports', forbidden)
    monkeypatch.setattr(half, '_producer_signature', forbidden)
    assert check_low_weight(parity_state, excluded).status == 'checked_exclusion'
    assert check_low_weight(code, found).status == 'checked_witness'


def test_oversized_zero_check_space_refuses_before_half_table_or_site_pool(monkeypatch):
    import qeclang.analysis.low_weight as core
    code = CSSCode(M((), 10**9), M((), 10**9))
    def forbidden(*args, **kwargs):
        raise AssertionError('half enumeration started before input/column admission')
    monkeypatch.setattr(core, 'producer_targets_half', forbidden)
    monkeypatch.setattr(core, 'reader_targets_half', forbidden)
    record = certify_low_weight(code, 'x', through=4, max_axis=10**9, max_bits=0)
    assert record['status'] == 'budget_exhausted' and record['claim'] is None
    # A false empty proof with the correct source ID still must respect the
    # resource preflight before allocating its billion-site incidence vector.
    proposed = reseal({**record, 'status': 'excluded', 'reason': None, 'memberships': [],
                       'claim': {'predicate': 'nontrivial_weight_exclusion', 'through': 4}})
    refused = check_low_weight(code, proposed, max_axis=10**9, max_bits=0)
    assert refused.status == 'budget_exhausted' and refused.excluded_through is None


def test_work_input_and_index_caps_never_release_partial_claims(parity_state):
    code = parity_state
    record = certify_low_weight(code, 'x', through=5)
    review = check_low_weight(code, record)
    indices = sum(map(len, record['memberships']))
    assert certify_low_weight(code, 'x', through=5, max_steps=record['steps']) == record
    assert certify_low_weight(code, 'x', through=5, max_indices=indices) == record
    assert check_low_weight(code, record, max_steps=review.steps).status == 'checked_exclusion'
    assert check_low_weight(code, record, max_indices=indices).status == 'checked_exclusion'
    for kwargs in ({'max_steps': record['steps']-1}, {'max_steps': 0}, {'max_axis': 5},
                   {'max_bits': 0}, {'max_indices': indices-1}, {'max_indices': 0}):
        refused = certify_low_weight(code, 'x', through=5, **kwargs)
        assert refused['schema'] == V3 and refused['status'] == 'budget_exhausted'
        assert refused['claim'] is refused['memberships'] is refused['witness'] is None
        assert check_low_weight(code, refused).status == 'no_evidence'
    for kwargs in ({'max_steps': review.steps-1}, {'max_steps': 0}, {'max_axis': 5},
                   {'max_bits': 0}, {'max_indices': indices-1}, {'max_indices': 0}):
        refused = check_low_weight(code, record, **kwargs)
        assert refused.status == 'budget_exhausted'
        assert refused.source is refused.sector is refused.upper_bound is refused.excluded_through is None
    changed = reseal({**record, 'steps': 10**20})
    assert check_low_weight(code, changed).steps == review.steps


def test_half_table_payload_cap_has_an_exact_reproducible_boundary():
    # There are 64 distinct half-support syndromes and no membership output.
    code = CSSCode(M((), 7), M(tuple(3 << i for i in range(6)), 7))
    record = certify_low_weight(code, 'x', through=6)
    assert record['status'] == 'excluded' and record['memberships'] == []
    low, high = 0, 100_000
    while low < high:
        middle = (low+high)//2
        outcome = certify_low_weight(code, 'x', through=6, max_bits=middle)
        if outcome['status'] == 'excluded':
            high = middle
        else:
            assert outcome['status'] == 'budget_exhausted' and outcome['claim'] is None
            low = middle+1
    minimum = low
    assert minimum > code.n * (code.hx.nrows + code.hz.nrows)
    assert certify_low_weight(code, 'x', through=6, max_bits=minimum) == record
    refused = certify_low_weight(code, 'x', through=6, max_bits=minimum-1)
    assert refused['status'] == 'budget_exhausted'
    assert 'max_bits' in refused['reason']
    low, high = 0, 100_000
    while low < high:
        middle = (low+high)//2
        status = check_low_weight(code, record, max_bits=middle).status
        if status == 'checked_exclusion':
            high = middle
        else:
            assert status == 'budget_exhausted'
            low = middle+1
    assert check_low_weight(code, record, max_bits=low).status == 'checked_exclusion'
    refused = check_low_weight(code, record, max_bits=low-1)
    assert refused.status == 'budget_exhausted' and refused.excluded_through is None


def test_rehashed_missing_extra_reordered_and_false_memberships_are_rejected(parity_state):
    record = certify_low_weight(parity_state, 'x', through=5)
    rows = record['memberships']
    assert rows[0] != rows[1]
    variants = [rows[:-1], rows+[[]], [rows[1], rows[0], *rows[2:]], [[], *rows[1:]],
                [[parity_state.hx.nrows], *rows[1:]], [[True], *rows[1:]],
                [[0, 0], *rows[1:]], [[1, 0], *rows[1:]]]
    for memberships in variants:
        result = check_low_weight(parity_state, reseal({**record, 'memberships': memberships}))
        assert result.status == 'invalid_record'
        assert result.source is result.upper_bound is result.excluded_through is None
    # The odd phase is mandatory even though its collisions include duplicates
    # and supports lighter than the requested depth.
    small_count = sum(phase == 'small' for *_details, phase in literal_obligations(parity_state, 'x', 5))
    truncated = reseal({**record, 'memberships': rows[:small_count]})
    assert check_low_weight(parity_state, truncated).status == 'invalid_record'


def test_wrong_schema_depth_domain_source_and_sector_cannot_promote_evidence(parity_state):
    record = certify_low_weight(parity_state, 'x', through=5)
    for changes in ({'schema': 'qeclang.low_weight.v1'}, {'schema': 'qeclang.low_weight.v2'},
                    {'schema': 'qeclang.low_weight.v4'}, {'through': 3}, {'through': True},
                    {'source': '0'*64}, {'sector': 'z'}, {'status': 'exact'}):
        altered = deepcopy(record)
        altered.update(changes)
        if 'through' in changes:
            altered['claim']['through'] = changes['through']
        result = check_low_weight(parity_state, reseal(altered))
        assert result.status == 'invalid_record' and result.excluded_through is None
    through_four = deepcopy(record)
    through_four.update(through=4, claim={'predicate': 'nontrivial_weight_exclusion', 'through': 4})
    assert check_low_weight(parity_state, reseal(through_four)).status == 'invalid_record'
    corrupted_id = {**record, 'record_id': '0'*64}
    assert check_low_weight(parity_state, corrupted_id).status == 'invalid_record'
    old = certify_low_weight(parity_state, 'x', through=3)
    assert check_low_weight(parity_state, reseal({**old, 'schema': V3})).status == 'invalid_record'


def test_found_witness_parity_and_refusal_payloads_are_verified_independently(parity_state):
    free = CSSCode(M((), 3), M((), 3))
    record = certify_low_weight(free, 'x', through=5)
    for field, value in (('dual', '0x0'), ('operator', '0x0'), ('weight', True)):
        altered = deepcopy(record)
        altered['witness']['certificate'][field] = value
        assert check_low_weight(free, reseal(altered)).status == 'invalid_record'
    refused = certify_low_weight(parity_state, 'x', through=5, max_steps=0)
    for changes in ({'claim': {'predicate': 'nontrivial_weight_exclusion', 'through': 5}},
                    {'memberships': []}, {'witness': record['witness']}, {'reason': ''}):
        assert check_low_weight(parity_state, reseal({**refused, **changes})).status == 'invalid_record'


def test_invalid_depths_and_nonnegative_plain_integer_budgets(parity_state):
    for through in (0, -1, True, 4.0, 1 << 4096):
        with pytest.raises(ValueError):
            certify_low_weight(parity_state, 'x', through=through)
    record = certify_low_weight(parity_state, 'x', through=4)
    for name in ('max_steps', 'max_bits', 'max_axis', 'max_indices'):
        for value in (-1, True, 1.5):
            with pytest.raises((ValueError, TypeError)):
                certify_low_weight(parity_state, 'x', through=4, **{name: value})
            with pytest.raises((ValueError, TypeError)):
                check_low_weight(parity_state, record, **{name: value})


def test_v1_v2_identities_and_checker_work_remain_unchanged():
    code = CSSCode(M((3, 4), 3), M((3,), 3))
    for through, steps, identifier in (
        (1, 19, 'ae13b19925b6bf05e7d6ffb34e7cdeae20aedbc4ba398252e420eb4510838487'),
        (2, 23, '48e70453504e5e37abe581d9dc643356711cf146d32c87ff962a5d91dcfc310b'),
        (3, 29, '5f532b1cb20f23f1e532406415fe5320cd5d700a036abe982307859ae0ef30b5')):
        record = certify_low_weight(code, 'x', through=through)
        assert (record['steps'], record['record_id']) == (steps, identifier)
        assert record == reseal(record)
        review = check_low_weight(code, record)
        assert review.status == 'checked_exclusion'
        if through == 3:
            assert review.steps == 26
    found = certify_low_weight(steane(), 'x', through=3)
    assert (found['steps'], found['record_id']) == (
        90, '07292b5392d2dd12bfc4b20c6a866a4ff3a7633b6e064930d968f11f2c773318')
    assert check_low_weight(steane(), found).steps == 8
    refused = certify_low_weight(steane(), 'x', through=3, max_steps=0)
    assert refused['record_id'] == 'e0a208806942be32e33cbf45159dc24630ccc9fa7706c54e0fa4c4c73c7336f7'
    assert check_low_weight(steane(), refused).steps == 0
