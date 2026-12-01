import json

from qeclang.algebra import BinaryMatrix
from qeclang.catalog import PermutationLimits, ReferenceIndex
from qeclang.cli import main
from qeclang.codes import CSSCode
from qeclang.constructions import steane
from qeclang.io import to_dict
from qeclang.transforms import permute_qubits
from qeclang.workflow.row_equivalence import verify_row_equivalence


def _relabeled_steane():
    original = steane()
    relabeled = permute_qubits(original, [1, 2, 3, 4, 5, 6, 0])
    redundant = BinaryMatrix(relabeled.hx.rows + (0, relabeled.hx.rows[0]), relabeled.n)
    return original, CSSCode(redundant, relabeled.hz)


def test_recognition_shares_nodes_between_references():
    original, other = _relabeled_steane()
    index = ReferenceIndex([('b', other), ('a', other)])
    assert index.lookup(original)['status'] == 'no_match_in_scope'
    complete = index.recognize(original)
    assert complete['complete_in_scope'] and complete['status'] == 'matched'
    first, second = complete['comparisons']
    assert first['id'] == 'a' and second['id'] == 'b'
    assert first['result']['permutation'] == second['result']['permutation']
    moved = permute_qubits(original, first['result']['permutation'])
    assert verify_row_equivalence(moved, other, first['result']['maps'])
    per_pair = complete['nodes_used'] // 2
    assert per_pair > 0
    partial = index.recognize(original, limits=PermutationLimits(max_nodes=per_pair))
    assert partial['nodes_used'] == per_pair
    assert partial['status'] == 'matched' and not partial['complete_in_scope']
    assert [row['result']['status'] for row in partial['comparisons']] == ['verified', 'unresolved']
    first_steps = first['result']['steps']
    partial = index.recognize(original, limits=PermutationLimits(max_steps=first_steps))
    assert partial['steps_used'] == first_steps
    assert partial['status'] == 'matched' and not partial['complete_in_scope']


def test_cli_recognition_and_node_exhaustion(tmp_path, capsys):
    _, query = _relabeled_steane()
    path = tmp_path / 'query.json'
    path.write_text(json.dumps(to_dict(query)))
    assert main(['catalog', 'recognize', str(path)]) == 0
    found = json.loads(capsys.readouterr().out)
    assert found['status'] == 'matched' and found['complete_in_scope']
    assert {c['id'] for c in found['comparisons'] if c['result']['status'] == 'verified'} == {
        'steane', 'steane_redundant'}
    assert main(['catalog', 'recognize', str(path), '--max-nodes', '0']) == 0
    refused = json.loads(capsys.readouterr().out)
    assert refused['status'] == 'unresolved' and not refused['complete_in_scope']
    assert main(['catalog', 'recognize', str(path), '--max-nodes', '-1']) == 2
    assert json.loads(capsys.readouterr().out)['status'] == 'invalid_request'


def test_different_parameters_need_no_search():
    four = CSSCode(BinaryMatrix((15,), 4), BinaryMatrix((15,), 4))
    index = ReferenceIndex([('steane', steane())])
    result = index.recognize(four, limits=PermutationLimits(max_nodes=0))
    assert result['status'] == 'no_match_in_scope' and result['complete_in_scope']
    assert result['references'] == 1 and result['nodes_used'] == 0 and not result['comparisons']


def test_cli_compare_arbitrary_pair_without_catalog(tmp_path, capsys):
    original, other = _relabeled_steane()
    source, target = tmp_path / 'source.json', tmp_path / 'target.json'
    source.write_text(json.dumps(to_dict(original)))
    target.write_text(json.dumps(to_dict(other)))
    args = ['catalog', 'compare', str(source), str(target)]
    assert main(args + ['--max-axis', '7']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'verified'
    assert verify_row_equivalence(permute_qubits(original, result['permutation']), other, result['maps'])
    assert main(args + ['--max-axis', '6']) == 2
    assert json.loads(capsys.readouterr().out)['status'] == 'budget_exhausted'
