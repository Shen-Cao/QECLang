import json

from qeclang.cli import main
from qeclang.constructions import steane
from qeclang.io import dump


def test_cli_compares_files_on_verified_paired_errors(tmp_path, capsys):
    def invoke(*args, status=0):
        assert main([str(a) for a in args]) == status
        return json.loads(capsys.readouterr().out)

    source, relation = tmp_path / 'code.json', tmp_path / 'metric.json'
    dump(steane(), source)
    mapping = invoke('catalog', 'compare', source, source, '--emit-relation')
    assert mapping['schema'] == 'qeclang.css_metric_relation.v1'
    relation.write_text(json.dumps(mapping))
    args = ('decode-pair', source, source, relation, '--probability', '0.05', '--trials', '16', '--seed', '24')
    record = invoke(*args)
    stats = record['statistics']
    assert record['syndrome_pairs_verified'] == 16
    assert stats['joint_counts']['n01'] == stats['joint_counts']['n10'] == 0
    assert record['source'] == record['target'] == mapping['source']
    assert invoke(*args)['stream_sha256'] == record['stream_sha256']
    for flag in ('--max-edges', '--max-input-bytes', '--max-trials'):
        assert invoke(*args, flag, '0', status=2)['status'] == 'budget_exhausted'
    mapping['source'] = 'f'*64
    relation.write_text(json.dumps(mapping))
    assert invoke(*args, status=2)['status'] == 'invalid_request'
