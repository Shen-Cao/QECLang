from copy import deepcopy
import json
from pathlib import Path

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.catalog import ReferenceIndex, build_reference, select_recognized_pair
from qeclang.catalog.index import LookupLimitExceeded
from qeclang.cli import main
from qeclang.codes import CSSCode
from qeclang.io import to_dict
from qeclang.transforms import permute_qubits


def test_archive_cli_reuses_checked_catalog_match(tmp_path, capsys):
    def invoke(*args, expected=0):
        assert main([str(arg) for arg in args]) == expected
        return json.loads(capsys.readouterr().out)

    def write(name, data):
        path = tmp_path / name
        path.write_text(json.dumps(data))
        return path

    native = Path(__file__).parents[1] / 'examples/programs/exact_steane.json'
    run = write('native.json', invoke('run', native))
    db = tmp_path / 'archive.db'
    key = invoke('archive', 'put', db, native, run)['bundle_id']
    p = [1, 2, 3, 4, 5, 6, 0]
    moved = permute_qubits(build_reference('steane'), p)
    target = CSSCode(BinaryMatrix(moved.hx.rows[::-1] + (0,), moved.n), moved.hz)
    target_file = write('target.json', to_dict(target))
    report = write('catalog.json', invoke('catalog', 'recognize', target_file))
    args = ('archive', 'reuse-distance', db, key, 'distance', target_file, report, '--reference-id')
    assert invoke(*args, 'absent', expected=2)['status'] == 'invalid_request'
    assert invoke(*args, 'steane', '--max-reference-cases', '0', expected=2)['status'] == 'budget_exhausted'
    # A different reference can describe the same code using different retained rows.
    assert invoke(*args, 'steane_redundant', expected=2)['status'] == 'invalid_request'
    program = write('reuse.json', invoke(*args, 'steane'))
    record = write('reuse-run.json', invoke('run', program))
    inspection = invoke('run', program, '--inspect', record)
    assert inspection['status'] == 'checked'
    claim = inspection['claims'][-1]
    assert claim['predicate'] == 'logical_distance' and claim['value'] == 3
    assert claim['source'] == presentation_fingerprint(target)


def test_selection_requires_unambiguous_verified_endpoint_bindings():
    code = build_reference('steane')
    recognition = ReferenceIndex([('s', code)]).recognize(code)
    pair = recognition['comparisons'][0]['result']
    assert select_recognized_pair(recognition, 's') == pair
    with pytest.raises(LookupLimitExceeded):
        select_recognized_pair(recognition, 's', max_cases=0)
    wrong = deepcopy(recognition)
    wrong['comparisons'].append(wrong['comparisons'][0])
    with pytest.raises(ValueError, match='exactly one'):
        select_recognized_pair(wrong, 's')
    for key, value in [('source', 'a' * 64), ('target', 'b' * 64), ('status', 'unresolved')]:
        wrong = deepcopy(recognition)
        wrong['comparisons'][0]['result'][key] = value
        with pytest.raises(ValueError, match='verified pair'):
            select_recognized_pair(wrong, 's')
