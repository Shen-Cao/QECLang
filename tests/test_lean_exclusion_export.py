from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
from runpy import run_path
import subprocess

import pytest

from qeclang.algebra import BinaryMatrix
from qeclang.analysis.low_weight import certify_low_weight, low_weight_id
from qeclang.codes import CSSCode
from qeclang.io import dump

ROOT = Path(__file__).resolve().parents[1]
exporter = run_path(str(ROOT / 'scripts/verify_lean_exclusion.py'))
limits = exporter['ReplayLimits']()


def inputs(tmp_path, *, degenerate=False):
    if degenerate:
        code = CSSCode(BinaryMatrix.identity(4), BinaryMatrix((), 4))
    else:
        code = CSSCode(BinaryMatrix((), 5), BinaryMatrix((3, 6, 12, 24), 5))
    record = certify_low_weight(code, 'x', through=4)
    assert record['status'] == 'excluded'
    code_path, proof_path = tmp_path / 'code.json', tmp_path / 'proof.json'
    dump(code, code_path)
    proof_path.write_text(json.dumps(record))
    return code, record, code_path, proof_path


def test_literal_replay_emits_only_mathematical_data(tmp_path):
    code, record, cp, rp = inputs(tmp_path, degenerate=True)
    data = json.loads(cp.read_text())
    data['name'] = 'arbitrary_display_name'
    cp.write_text(json.dumps(data))
    calls = []
    def compiler(args, **kwargs):
        assert kwargs['timeout'] == limits.timeout_seconds and kwargs['check']
        calls.append(args)
        if args[1:3] == ['env', 'lean']:
            source = Path(args[-1]).read_text()
            assert 'arbitrary_display_name' not in source
            assert 'theorem excluded' in source and 'by decide' in source
            assert 'native_decide' not in source
    receipt = exporter['verify_files'](cp, rp, runner=compiler)
    assert len(calls) == 2 and not Path(calls[-1][-1]).exists()
    assert (receipt['source'], receipt['record_id']) == (record['source'], record['record_id'])
    assert receipt['through'] == 4 and receipt['width'] == code.n


@pytest.mark.parametrize('policy', [
    replace(limits, max_input_bytes=5), replace(limits, max_qubits=3),
    replace(limits, max_work=10), replace(limits, max_indices=1),
    replace(limits, max_native_steps=1), replace(limits, max_source_bytes=60),
])
def test_refusals_precede_compilation(tmp_path, policy):
    _, _, cp, rp = inputs(tmp_path, degenerate=True)
    def forbidden(*args, **kwargs):
        raise AssertionError('compiler invoked on a refused input')
    with pytest.raises(ValueError):
        exporter['verify_files'](cp, rp, limits=policy, runner=forbidden)


def test_omitted_or_source_mismatched_evidence_is_rejected(tmp_path):
    code, proof, _, _ = inputs(tmp_path, degenerate=True)
    for field, value in [('memberships', proof['memberships'][:-1]), ('source', '0'*64)]:
        bad = deepcopy(proof)
        bad[field] = value
        bad['record_id'] = low_weight_id(bad)
        with pytest.raises(ValueError):
            exporter['render_lean_exclusion'](code, bad)
    with pytest.raises(ValueError):
        exporter['render_lean_exclusion'](code, certify_low_weight(code, 'x', 2))


@pytest.mark.skipif(os.environ.get('QECLANG_TEST_LEAN') != '1', reason='optional Lean integration')
@pytest.mark.parametrize('degenerate', [False, True])
def test_kernel_accepts_valid_claim_and_rejects_falsified_literals(tmp_path, degenerate):
    code, proof, cp, rp = inputs(tmp_path, degenerate=degenerate)
    receipt = exporter['verify_files'](cp, rp)
    assert receipt['status'] == 'lean_literal_verified'
    source = exporter['render_lean_exclusion'](code, proof)
    if degenerate:
        source = '\n'.join('def coefficients : List (List Nat) := []' if line.startswith('def coefficients ')
                           else line for line in source.split('\n'))
    else:
        source = source.replace('def threshold : Nat := 4', 'def threshold : Nat := 5')
    tampered = tmp_path / 'Tampered.lean'
    tampered.write_text(source)
    output = subprocess.run(['lake', 'env', 'lean', str(tampered)], cwd=ROOT/'formal', timeout=60,
                            text=True, capture_output=True)
    assert output.returncode != 0 and 'false' in output.stdout + output.stderr
