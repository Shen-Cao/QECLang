"""Independent archive reuse checks for discovered permutation-plus-row-map evidence."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json

import pytest

from qeclang.algebra import BinaryMatrix as M
from qeclang.analysis.certificate_io import certificate_record, presentation_fingerprint
from qeclang.analysis.certificates import certify_css_logical
from qeclang.archive import ArchiveLimits, ArchiveRefused, InMemoryEvidenceStore, publish
from qeclang.archive.distance_reuse import make_distance_reuse_program
from qeclang.catalog.permutation import PermutationLimits, find_css_permutation
from qeclang.codes import CSSCode
from qeclang.io import to_dict
from qeclang.workflow import ExecutionLimits, InspectionLimits, Program, execute, inspect_run
from qeclang.workflow.artifacts import ARTIFACT_SCHEMA


def move(word, permutation):
    return sum(((word >> i) & 1) << j for i, j in enumerate(permutation))


@pytest.fixture(scope='module')
def discovered():
    # Distinct |+> and |0> coordinates force p(9)=10 and p(10)=0, so no
    # valid source-to-target permutation can equal its own inverse.
    source = CSSCode(M((85, 102, 120, 384, 512), 11),
                     M((85, 102, 120, 384, 1024), 11))
    planted = list(range(1, 11)) + [0]
    def changed(rows):
        basis = (rows[0] ^ rows[1], rows[1] ^ rows[2], rows[3], rows[4], rows[0])
        return basis + (0, rows[0], rows[2] ^ rows[4])
    target = CSSCode(M(tuple(move(row, planted) for row in changed(source.hx.rows)), 11),
                     M(tuple(move(row, planted) for row in changed(source.hz.rows)), 11))
    report = find_css_permutation(source, target,
                                  limits=PermutationLimits(max_nodes=100000, max_steps=5000000))
    assert report['status'] == 'verified'
    p = report['permutation']
    inverse = [p.index(i) for i in range(source.n)]
    assert p != inverse
    assert source.hx.nrows != target.hx.nrows
    return source, target, report, planted


def archived(code, *, upper_operator, prefix=False):
    nodes = [{'id': 'code', 'op': 'css.literal', 'inputs': [], 'params': {'code': to_dict(code)}}]
    for sector in ('x', 'z'):
        upper = certificate_record(code, certify_css_logical(code, sector, upper_operator))
        nodes.extend([
            {'id': sector+'_exclusion', 'op': 'css.exclude', 'inputs': ['code'],
             'params': {'sector': sector, 'through': 2, 'max_steps': 100000}},
            {'id': sector+'_upper', 'op': 'css.import_witness', 'inputs': ['code'],
             'params': {'certificate': upper}},
            {'id': sector+'_distance', 'op': 'css.combine_distance',
             'inputs': ['code', sector+'_exclusion', sector+'_upper'], 'params': {}},
        ])
    nodes.append({'id': 'distance', 'op': 'css.full_distance',
                  'inputs': ['code', 'x_distance', 'z_distance'], 'params': {}})
    if prefix:
        nodes.append({'id': 'stop', 'op': 'css.sparse', 'inputs': ['code'], 'params': {}})
    program = Program.from_dict({'schema': 'qeclang.program.v1', 'nodes': nodes, 'outputs': ['code']})
    limits = ExecutionLimits(max_validation_work=0) if prefix else ExecutionLimits()
    run = execute(program, limits=limits)
    assert run['status'] == ('budget_exhausted' if prefix else 'completed')
    store = InMemoryEvidenceStore()
    key = publish(program, run, store, allow_prefix=prefix)['bundle_id']
    return store, key


class ReadOnly:
    def __init__(self, store):
        self.store, self.reads = store, 0
    def fetch(self, key):
        self.reads += 1
        return self.store.fetch(key)
    def save(self, *args):
        raise AssertionError('reuse assembly must not write evidence')


def oriented(discovered, reverse, bounded=False, prefix=False):
    source, target, report, planted = discovered
    word = 127 if bounded else 7
    if reverse:
        source, target = target, source
        word = move(word, planted)
    store, key = archived(source, upper_operator=word, prefix=prefix)
    return source, target, deepcopy(report), store, key


def node(program, identifier):
    return next(item for item in program.nodes if item.id == identifier)


def artifact(run, identifier):
    step = next(item for item in run['trace'] if item['node'] == identifier)
    return run['artifacts'][step['output']]


def replace_artifact(run, old, payload):
    original = run['artifacts'][old]
    encoded = json.dumps({'schema': ARTIFACT_SCHEMA, 'kind': original['kind'], 'payload': payload},
                         sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)
    new = sha256(encoded.encode()).hexdigest()
    run['artifacts'].pop(old)
    run['artifacts'][new] = {'kind': original['kind'], 'digest': new, 'payload': deepcopy(payload)}
    for step in run['trace']:
        step['inputs'] = [new if ref == old else ref for ref in step['inputs']]
        if step.get('output') == old:
            step['output'] = new
    run['outputs'] = {identifier: new if ref == old else ref for identifier, ref in run['outputs'].items()}


@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('selected,sector', [('x_distance', 'x'), ('z_distance', 'z'), ('distance', 'pauli')])
@pytest.mark.parametrize('bounded', [False, True])
def test_discovered_report_reuse_in_both_orientations_without_search_or_elimination(
        discovered, reverse, selected, sector, bounded, monkeypatch):
    source, target, report, store, key = oriented(discovered, reverse, bounded)
    view = ReadOnly(store)
    import qeclang.catalog.permutation as search
    import qeclang.analysis.low_weight as lower
    import qeclang.analysis.certificates as certificates
    import qeclang.workflow.operations as operations
    import qeclang.workflow.row_equivalence as rows
    def forbidden(*args, **kwargs):
        raise AssertionError('archive distance reuse must not search, eliminate, or reproduce evidence')
    monkeypatch.setattr(search, 'find_css_permutation', forbidden)
    monkeypatch.setattr(search, '_search', forbidden)
    monkeypatch.setattr(search, '_rref', forbidden)
    monkeypatch.setattr(search, '_coefficients', forbidden)
    monkeypatch.setattr(lower, 'certify_low_weight', forbidden)
    monkeypatch.setattr(lower, '_basis', forbidden)
    monkeypatch.setattr(certificates, 'certify_css_logical', forbidden)
    monkeypatch.setattr(operations, 'css_distance', forbidden)
    monkeypatch.setattr(operations, 'certify_css_logical', forbidden)
    monkeypatch.setattr(rows, 'row_maps', forbidden)
    for name in ('rank', 'solve', 'rref', 'row_basis', 'nullspace', 'contains'):
        monkeypatch.setattr(M, name, forbidden)
    program = make_distance_reuse_program(view, key, selected, target, report)
    assert program.outputs == ('target', 'transported_distance')
    assert [n.id for n in program.nodes[-3:]] == ['permuted_source', 'permuted_distance', 'transported_distance']
    p = report['permutation']
    expected_permutation = [p.index(i) for i in range(source.n)] if reverse else p
    assert node(program, 'permuted_source').params == {'permutation': expected_permutation}
    assert node(program, 'permuted_distance').params == {'relation': 'permutation', 'permutation': expected_permutation}
    expected_maps = ({f'{s}_{d}': report['maps'][f'{s}_{other}'] for s in ('x', 'z')
                      for d, other in (('forward', 'reverse'), ('reverse', 'forward'))}
                     if reverse else report['maps'])
    assert node(program, 'transported_distance').params == {'relation': 'generator_spaces', 'maps': expected_maps}
    run = execute(program, verify_relations=False,
                  limits=ExecutionLimits(max_candidates=0, max_exclusion_steps=0, max_basis_bits=0))
    assert run['status'] == 'completed', run['trace'][-1]
    assert next(step for step in run['trace'] if step['node'] == 'permuted_source')['evidence']['assurance'] == 'not_requested'
    assert run['ledger']['used']['candidates'] == run['ledger']['used']['exclusion_steps'] == 0
    assert run['ledger']['peak_requested']['basis_bits'] == 0
    review = inspect_run(program, run)
    assert review['status'] == 'checked', review
    claim, = [c for c in review['claims'] if c['node'] == 'transported_distance']
    assert claim['source'] == presentation_fingerprint(target)
    assert claim['sector'] == sector
    assert (claim['lower_bound'], claim['upper_bound']) == (3, 7 if bounded else 3)
    assert claim['status'] == ('bounded' if bounded else 'exact')
    assert claim['value'] == (None if bounded else 3)
    assert {r['node'] for r in review['relations']} == {'permuted_source', 'permuted_distance', 'transported_distance'}
    assert view.reads == store.bundle_count == 1


@pytest.mark.parametrize('field', ['source', 'target', 'scope', 'schema', 'status', 'complete_in_scope', 'exhaustive'])
def test_pair_report_identity_scope_and_positive_decision_are_required(discovered, field):
    _, target, report, store, key = oriented(discovered, False)
    report[field] = ({'source': '0'*64, 'target': '0'*64, 'scope': 'arbitrary_basis_isomorphism',
                      'schema': 'qeclang.css_permutation.v2', 'status': 'unresolved',
                      'complete_in_scope': False, 'exhaustive': True})[field]
    with pytest.raises(ValueError):
        make_distance_reuse_program(ReadOnly(store), key, 'distance', target, report)


def test_actual_unresolved_report_cannot_be_used_as_relation(discovered):
    source, target, _, _ = discovered
    report = find_css_permutation(source, target, limits=PermutationLimits(max_nodes=0))
    assert report['status'] == 'unresolved'
    store, key = archived(source, upper_operator=7)
    with pytest.raises(ValueError, match='verified positive'):
        make_distance_reuse_program(ReadOnly(store), key, 'distance', target, report)


def test_historical_search_counters_are_not_mathematical_assurance(discovered):
    _, target, report, store, key = oriented(discovered, False)
    for field in ('nodes', 'steps', 'leaf_tests', 'map_indices'):
        report[field] = 0
    report['limits'] = {name: 0 for name in report['limits']}
    report['reason'] = 'untrusted historical metadata'
    program = make_distance_reuse_program(ReadOnly(store), key, 'distance', target, report)
    assert inspect_run(program, execute(program, verify_relations=False))['status'] == 'checked'


@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('map_name', ['x_forward', 'x_reverse', 'z_forward', 'z_reverse'])
def test_each_false_canonical_generator_map_is_rejected_by_mandatory_execution_and_reader(
        discovered, reverse, map_name):
    _, target, report, store, key = oriented(discovered, reverse)
    good_program = make_distance_reuse_program(store, key, 'distance', target, report)
    good_run = execute(good_program, verify_relations=False)
    bad = deepcopy(report)
    index = next(i for i, coefficients in enumerate(bad['maps'][map_name]) if coefficients)
    bad['maps'][map_name][index] = []
    bad['map_indices'] = sum(len(row) for matrix in bad['maps'].values() for row in matrix)
    bad_program = make_distance_reuse_program(store, key, 'distance', target, bad)
    failed = execute(bad_program, verify_relations=False)
    assert failed['status'] == 'verification_failed' and 'transported_distance' not in failed['outputs']
    forged = deepcopy(good_run)
    forged['program'] = bad_program.fingerprint()
    result = inspect_run(bad_program, forged)
    assert result['status'] == 'invalid_record'
    assert result['claims'] == result['relations'] == []


@pytest.mark.parametrize('reverse', [False, True])
def test_wrong_bijective_permutation_cannot_hide_behind_maps_or_rehashed_artifacts(discovered, reverse):
    source, target, report, store, key = oriented(discovered, reverse)
    good = make_distance_reuse_program(store, key, 'distance', target, report)
    run = execute(good, verify_relations=False)
    false_report = deepcopy(report)
    false_report['permutation'] = list(range(source.n))
    generated = make_distance_reuse_program(store, key, 'distance', target, false_report)
    assert execute(generated, verify_relations=False)['status'] == 'verification_failed'
    data = good.to_dict()
    for item in data['nodes']:
        if item['id'] in ('permuted_source', 'permuted_distance'):
            item['params']['permutation'] = list(range(source.n))
    bad = Program.from_dict(data)
    assert execute(bad, verify_relations=False)['status'] == 'verification_failed'
    forged = deepcopy(run)
    forged['program'] = bad.fingerprint()
    assert inspect_run(bad, forged)['status'] == 'invalid_record'  # First permutation edge fails.
    # Repair all hashes and the first edge's conclusion to match the false
    # identity permutation. The second row-map relationship must still fail.
    moved = artifact(forged, 'permuted_source')
    replace_artifact(forged, moved['digest'], artifact(forged, 'source')['payload'])
    intermediate = artifact(forged, 'permuted_distance')
    changed_claim = {**intermediate['payload'], 'source': presentation_fingerprint(source)}
    replace_artifact(forged, intermediate['digest'], changed_claim)
    result = inspect_run(bad, forged)
    assert result['status'] == 'invalid_record'
    assert result['claims'] == result['relations'] == []


def test_current_resource_and_prefix_policies_override_the_report(discovered):
    source, target, report, _, _ = oriented(discovered, False)
    store, key = archived(source, upper_operator=7, prefix=True)
    with pytest.raises(ArchiveRefused):
        make_distance_reuse_program(store, key, 'distance', target, report)
    program = make_distance_reuse_program(store, key, 'distance', target, report, allow_prefix=True)
    assert inspect_run(program, execute(program))['status'] == 'checked'
    run = execute(program, verify_relations=False, limits=ExecutionLimits(max_interval_transport_work=0))
    assert run['status'] == 'budget_exhausted' and run['trace'][-1]['node'] == 'permuted_distance'
    review = inspect_run(program, execute(program), limits=InspectionLimits(max_interval_transport_work=0))
    assert review['status'] == 'budget_exhausted' and review['claims'] == []
    defaults = ArchiveLimits()
    strict = replace(defaults, program=replace(defaults.program, max_map_entries=0))
    class NoRead:
        def fetch(self, key):
            raise AssertionError('map entry admission must precede archive access')
    with pytest.raises(ValueError, match='map-entry'):
        make_distance_reuse_program(NoRead(), key, 'distance', target, report, allow_prefix=True, limits=strict)


def test_program_detaches_pair_report_and_unknown_fields_are_rejected(discovered):
    _, target, report, store, key = oriented(discovered, False)
    program = make_distance_reuse_program(store, key, 'distance', target, report)
    original = program.to_dict()
    report['permutation'].reverse()
    report['maps']['x_forward'][0].clear()
    assert program.to_dict() == original
    _, target, report, store, key = oriented(discovered, False)
    report['plugin'] = 'untrusted.import'
    with pytest.raises(ValueError):
        make_distance_reuse_program(store, key, 'distance', target, report)


def test_actual_inequivalent_report_is_not_a_positive_transport_authorization(discovered):
    source, _, _, _ = discovered
    unrelated = CSSCode(M((), source.n), M((), source.n))
    report = find_css_permutation(source, unrelated)
    assert report['status'] == 'inequivalent'
    store, key = archived(source, upper_operator=7)
    view = ReadOnly(store)
    with pytest.raises(ValueError, match='verified positive'):
        make_distance_reuse_program(view, key, 'distance', unrelated, report)
    assert view.reads == 0 and store.bundle_count == 1


@pytest.mark.parametrize('kind', ['pair', 'permutation', 'generator_spaces'])
def test_relation_is_snapshotted_before_reader_callback(discovered, kind):
    from qeclang.transforms import permute_qubits

    if kind == 'pair':
        source, target, relation, store, key = oriented(discovered, True)
    else:
        source = discovered[0]
        store, key = archived(source, upper_operator=7)
        if kind == 'permutation':
            permutation = list(range(1, source.n)) + [0]
            target = permute_qubits(source, permutation)
            relation = {'relation': kind, 'permutation': permutation}
        else:
            target = source
            maps = {sector + '_' + direction: [[i] for i in range(matrix.nrows)]
                    for sector, matrix in [('x', source.hx), ('z', source.hz)]
                    for direction in ('forward', 'reverse')}
            relation = {'relation': kind, 'maps': maps}

    class MutatingReader(ReadOnly):
        def fetch(self, bundle):
            if kind in ('pair', 'permutation'):
                relation['permutation'][:] = [source.n + 1000] * source.n
            else:
                relation['maps']['x_forward'][0].clear()
            return super().fetch(bundle)

    reader = MutatingReader(store)
    program = make_distance_reuse_program(reader, key, 'distance', target, relation)
    assert reader.reads == 1 and store.bundle_count == 1
    run = execute(program, verify_relations=False)
    assert run['status'] == 'completed'
    review = inspect_run(program, run)
    assert review['status'] == 'checked'
    final, = [claim for claim in review['claims'] if claim['node'] == 'transported_distance']
    assert final['source'] == presentation_fingerprint(target) and final['value'] == 3
