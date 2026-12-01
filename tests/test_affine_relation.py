"""Independent physical-coordinate oracle and archive checks for affine proposals."""
from copy import deepcopy
from dataclasses import fields, replace
from math import gcd

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.archive import ArchiveLimits, InMemoryEvidenceStore, publish
from qeclang.archive.distance_reuse import make_distance_reuse_program
from qeclang.catalog.affine_relation import (
    AffineRelationLimitExceeded, AffineRelationLimits, affine_metric_relation,
)
from qeclang.codes import CSSCode
from qeclang.constructions import LiftedProduct
from qeclang.constructions.cyclic_affine import AffineLimits
from qeclang.experiments.assessment import AssessmentLimits, assess_css
from qeclang.symbolic import GroupAlgebraElement as E, GroupAlgebraMatrix as R
from qeclang.workflow import ExecutionLimits, Program, execute, inspect_run


def scalar(length, a, b):
    def matrix(support):
        return R(((E.from_terms((length,), ((i,) for i in support)),),), 1, (length,))
    return LiftedProduct(matrix(a), matrix(b))


def transformed(length, a, b, action):
    unit = action['unit']
    return scalar(length, [(unit*i+action['shift_a']) % length for i in a],
                  [(unit*i+action['shift_b']) % length for i in b])


def literal_code(length, a, b):
    def rows(left, right):
        return tuple(sum(1 << ((r+i) % length) for i in left)
                     + sum(1 << (length+(r-i) % length) for i in right) for r in range(length))
    return CSSCode(M(rows(a, b), 2*length), M(rows(b, a), 2*length))


def moved(word, permutation):
    return sum(((word >> i) & 1) << j for i, j in enumerate(permutation))


def forbidden(*args, **kwargs):
    raise AssertionError('unexpected lowering, search, or elimination')


@pytest.mark.parametrize('length', range(1, 8))
def test_all_small_units_and_shifts_match_independent_physical_oracle(length):
    a, b = sorted({0, 1 % length}), sorted({0, 2 % length})
    source = scalar(length, a, b)
    physical = literal_code(length, a, b)
    for unit in range(length):
        if gcd(unit, length) != 1:
            continue
        for shift_a in range(length):
            for shift_b in range(length):
                action = dict(unit=unit, shift_a=shift_a, shift_b=shift_b)
                target = transformed(length, a, b, action)
                relation = affine_metric_relation(source, target, action)
                target_a = sorted({(unit*i+shift_a) % length for i in a})
                target_b = sorted({(unit*i+shift_b) % length for i in b})
                destination = literal_code(length, target_a, target_b)
                assert set(relation) == {'schema', 'source', 'target', 'permutation', 'maps'}
                assert relation['schema'] == 'qeclang.css_metric_relation.v1'
                assert relation['source'] == presentation_fingerprint(physical)
                assert relation['target'] == presentation_fingerprint(destination)
                p = relation['permutation']
                assert p == [(unit*i) % length for i in range(length)] + [
                    length+(unit*i-shift_a-shift_b) % length for i in range(length)]
                assert sorted(p) == list(range(2*length))
                for sector, original, final, shift in (
                    ('x', physical.hx.rows, destination.hx.rows, shift_a),
                    ('z', physical.hz.rows, destination.hz.rows, shift_b)):
                    for old, row in enumerate(original):
                        new = (unit*old-shift) % length
                        assert relation['maps'][sector+'_reverse'][old] == [new]
                        assert relation['maps'][sector+'_forward'][new] == [old]
                        assert moved(row, p) == final[new]


@pytest.mark.parametrize('a,b', [([], []), ([0], []), ([], [1]), ([0], [0])])
def test_zero_and_singleton_supports_keep_all_declared_sites_and_rows(a, b):
    action = dict(unit=2, shift_a=1, shift_b=3)
    result = affine_metric_relation(scalar(5, a, b), transformed(5, a, b, action), action)
    assert len(result['permutation']) == 10
    assert all(len(matrix) == 5 for matrix in result['maps'].values())
    assert all(len(row) == 1 for matrix in result['maps'].values() for row in matrix)


@pytest.fixture(scope='module')
def pair():
    action = dict(unit=2, shift_a=1, shift_b=3)
    source, target = scalar(5, [0, 1], [0, 2]), transformed(5, [0, 1], [0, 2], action)
    relation = affine_metric_relation(source, target, action)
    assert relation['source'] != relation['target']
    assert relation['permutation'] != [relation['permutation'].index(i) for i in range(10)]
    return source, target, action, relation


@pytest.mark.parametrize('name', [item.name for item in fields(AffineRelationLimits) if item.name != 'symbolic'])
def test_each_physical_cap_refuses_before_lowering(pair, name, monkeypatch):
    source, target, action, _ = pair
    monkeypatch.setattr(LiftedProduct, 'lower', forbidden)
    with pytest.raises(AffineRelationLimitExceeded, match=name):
        affine_metric_relation(source, target, action, limits=replace(AffineRelationLimits(), **{name: 0}))


def test_symbolic_work_cap_and_strict_limit_types(pair, monkeypatch):
    source, target, action, _ = pair
    monkeypatch.setattr(LiftedProduct, 'lower', forbidden)
    with pytest.raises(AffineRelationLimitExceeded):
        affine_metric_relation(source, target, action,
                               limits=AffineRelationLimits(symbolic=AffineLimits(max_steps=0)))
    for item in fields(AffineRelationLimits):
        if item.name == 'symbolic':
            with pytest.raises(TypeError):
                replace(AffineRelationLimits(), symbolic={})
            continue
        for invalid in (-1, True, 1.0):
            with pytest.raises(ValueError):
                replace(AffineRelationLimits(), **{item.name: invalid})
    with pytest.raises(TypeError):
        affine_metric_relation(source, target, action, limits={})


@pytest.mark.parametrize('change', [{'unit': 0}, {'unit': True}, {'shift_a': 5},
                                     {'shift_b': -1}, {'extra': 0}, {'shift_a': 0}])
def test_invalid_supplied_actions_fail_before_lowering(pair, change, monkeypatch):
    source, target, action, _ = pair
    monkeypatch.setattr(LiftedProduct, 'lower', forbidden)
    with pytest.raises(ValueError):
        affine_metric_relation(source, target, {**action, **change})


def test_only_scalar_single_cyclic_factor_is_supported(monkeypatch):
    monkeypatch.setattr(LiftedProduct, 'lower', forbidden)
    for source in (LiftedProduct(R.zeros(1, 2, (5,)), R.zeros(1, 1, (5,))),
                   LiftedProduct(R.zeros(1, 1, (2, 3)), R.zeros(1, 1, (2, 3)))):
        with pytest.raises(ValueError, match='unsupported'):
            affine_metric_relation(source, source, dict(unit=1, shift_a=0, shift_b=0))


def test_physical_expansion_does_not_run_elimination(pair, monkeypatch):
    source, target, action, expected = pair
    for name in ('rank', 'solve', 'row_basis', 'rref', 'nullspace', 'contains'):
        monkeypatch.setattr(M, name, forbidden)
    assert affine_metric_relation(source, target, action) == expected


def test_independent_lift_checker_detects_an_incorrect_backend(pair, monkeypatch):
    source, target, action, _ = pair
    original = source.lower()
    monkeypatch.setattr(LiftedProduct, 'lower', lambda *args, **kwargs: original)
    with pytest.raises(ValueError, match='regular action'):
        affine_metric_relation(source, target, action)


def test_physical_equations_reject_an_unsound_symbolic_acceptance(pair, monkeypatch):
    import qeclang.catalog.affine_relation as implementation
    source, target, action, _ = pair
    checker = implementation.check_cyclic_action
    checked = checker(source, target, action)
    checked['action'] = {'unit': 1, 'shift_a': 0, 'shift_b': 0}
    monkeypatch.setattr(implementation, 'check_cyclic_action', lambda *args, **kwargs: checked)
    with pytest.raises(ValueError, match='generator equation'):
        affine_metric_relation(source, target, action)


def test_action_is_detached_before_backend_callbacks(pair, monkeypatch):
    source, target, original_action, expected = pair
    action, lower = dict(original_action), LiftedProduct.lower
    def mutating(self, **kwargs):
        action.clear()
        return lower(self, **kwargs)
    monkeypatch.setattr(LiftedProduct, 'lower', mutating)
    assert affine_metric_relation(source, target, action) == expected


def archived(code, bounded):
    assessment = assess_css(code, limits=AssessmentLimits(max_exclusion_steps=0 if bounded else 1000000))
    assert assessment['status'] in ('exact', 'bounded')
    program = Program.from_dict(assessment['program'])
    store = InMemoryEvidenceStore()
    key = publish(program, assessment['run'], store)['bundle_id']
    return assessment, store, key


@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('bounded', [False, True])
@pytest.mark.parametrize('sector', ['x', 'z', 'pauli'])
def test_minimal_relation_reuses_sector_and_full_intervals_both_directions(
        pair, reverse, bounded, sector, monkeypatch):
    source_lift, target_lift, _, relation = pair
    source, target = source_lift.lower(), target_lift.lower()
    if reverse:
        source, target = target, source
    assessment, store, key = archived(source, bounded)
    node = assessment['pauli_node'] if sector == 'pauli' else assessment['sectors'][sector]['interval_node']
    expected = assessment['pauli'] if sector == 'pauli' else assessment['sectors'][sector]['interval']
    for name in ('rank', 'solve', 'row_basis', 'rref', 'nullspace', 'contains'):
        monkeypatch.setattr(M, name, forbidden)
    monkeypatch.setattr(LiftedProduct, 'lower', forbidden)
    reused = make_distance_reuse_program(store, key, node, target, relation)
    p = relation['permutation']
    assert reused.nodes[-3].params['permutation'] == ([p.index(i) for i in range(source.n)] if reverse else p)
    run = execute(reused, verify_relations=False,
                  limits=ExecutionLimits(max_candidates=0, max_basis_bits=0, max_exclusion_steps=0))
    review = inspect_run(reused, run)
    assert run['status'] == 'completed' and review['status'] == 'checked'
    value = run['artifacts'][run['outputs']['transported_distance']]['payload']
    assert value == {**expected, 'source': presentation_fingerprint(target)}


@pytest.mark.parametrize('field', ['x_forward', 'x_reverse', 'z_forward', 'z_reverse', 'permutation'])
def test_tampered_equations_fail_mandatory_execution_and_independent_inspection(pair, field):
    source_lift, target_lift, _, relation = pair
    source, target = source_lift.lower(), target_lift.lower()
    assessment, store, key = archived(source, True)
    node = assessment['pauli_node']
    good = make_distance_reuse_program(store, key, node, target, relation)
    good_run = execute(good, verify_relations=False)
    false = deepcopy(relation)
    if field == 'permutation':
        false[field] = list(range(source.n))
    else:
        false['maps'][field][0] = []
    bad = make_distance_reuse_program(store, key, node, target, false)
    assert execute(bad, verify_relations=False)['status'] == 'verification_failed'
    good_run['program'] = bad.fingerprint()
    review = inspect_run(bad, good_run)
    assert review['status'] == 'invalid_record' and review['claims'] == []


def test_minimal_relation_admission_precedes_archive_reads_and_rejects_extra_claims(pair):
    source_lift, target_lift, _, relation = pair
    target = target_lift.lower()
    class NoRead:
        fetch = forbidden
    variants = [dict(relation, schema='qeclang.css_metric_relation.v2'),
                dict(relation, status='verified'), dict(relation, target='0'*64, source='1'*64),
                dict(relation, permutation=[0]*10)]
    bad_maps = deepcopy(relation)
    bad_maps['maps']['x_forward'][0] = [5]
    variants.append(bad_maps)
    for bad in variants:
        with pytest.raises(ValueError):
            make_distance_reuse_program(NoRead(), '0'*64, 'distance', target, bad)
    limits = ArchiveLimits()
    limits = replace(limits, program=replace(limits.program, max_map_entries=0))
    with pytest.raises(ValueError, match='map-entry'):
        make_distance_reuse_program(NoRead(), '0'*64, 'distance', target, relation, limits=limits)
    assessment, store, key = archived(source_lift.lower(), True)
    with pytest.raises(ValueError, match='archived source'):
        make_distance_reuse_program(store, key, assessment['pauli_node'], target, dict(relation, source='0'*64))


def test_minimal_relation_is_snapshotted_before_fetch_callback(pair):
    source_lift, target_lift, _, original = pair
    source, target, relation = source_lift.lower(), target_lift.lower(), deepcopy(original)
    assessment, store, key = archived(source, True)
    class MutatingReader:
        def fetch(self, identifier):
            relation['permutation'][:] = [1000]*source.n
            relation['maps']['x_forward'][0].clear()
            return store.fetch(identifier)
    program = make_distance_reuse_program(MutatingReader(), key, assessment['pauli_node'], target, relation)
    run = execute(program, verify_relations=False)
    assert run['status'] == 'completed' and inspect_run(program, run)['status'] == 'checked'
