"""Replay a small v3 exclusion in Lean using only the literal rows and coefficients."""
import argparse
from dataclasses import dataclass, fields
import json
from pathlib import Path
import subprocess

from qeclang.analysis.low_weight import check_low_weight
from qeclang.codes import CSSCode
from qeclang.interop.lean import check_literal_source
from qeclang.io import from_dict
from qeclang.workflow.json_input import JSONLimits, load_json, validate_json_data


@dataclass(frozen=True)
class ReplayLimits:
    max_input_bytes: int = 1_000_000
    max_qubits: int = 8
    max_checks: int = 64
    max_work: int = 8_000_000
    max_source_bytes: int = 512_000
    max_native_steps: int = 2_000_000
    max_native_bits: int = 4_000_000
    max_indices: int = 8192
    timeout_seconds: int = 60

    def __post_init__(self):
        if any(type(getattr(self, f.name)) is not int or getattr(self, f.name) < 1 for f in fields(self)):
            raise ValueError('replay limits must be positive integers')


def _admit(code, record, limits):
    if not isinstance(code, CSSCode) or not isinstance(limits, ReplayLimits):
        raise TypeError('replay requires a packed CSSCode and ReplayLimits')
    n = code.n
    if n > limits.max_qubits or code.hx.nrows + code.hz.nrows > limits.max_checks:
        raise ValueError('code dimensions exceed replay limits')
    validate_json_data(record, limits=JSONLimits(max_bytes=limits.max_input_bytes, max_integer_bits=4096))
    if (type(record) is not dict or record.get('schema') != 'qeclang.low_weight.v3'
            or record.get('status') != 'excluded' or type(record.get('memberships')) is not list):
        raise ValueError('expected a completed native v3 exclusion')
    count = 1 + len(record['memberships'])  # Include the empty sum of generators.
    rows = code.hx.nrows + code.hz.nrows
    if any(type(support) is not list or len(support) > rows for support in record['memberships']):
        raise ValueError('invalid membership coefficient arrays')
    indices = sum(len(support) for support in record['memberships'])
    if indices > limits.max_indices:
        raise ValueError('coefficient references exceed max_indices')
    if n >= limits.max_work.bit_length():
        raise ValueError('finite vector enumeration exceeds max_work')
    work = (1 << n) * (n+1) * (4*count*count + rows + 4) + indices*(rows+2*n+4)
    if work > limits.max_work:
        raise ValueError('finite literal coverage exceeds max_work')
    checked = check_low_weight(code, record, max_axis=max(limits.max_qubits, limits.max_checks),
                               max_steps=limits.max_native_steps, max_bits=limits.max_native_bits,
                               max_indices=limits.max_indices)
    if checked.status != 'checked_exclusion':
        raise ValueError(f'native exclusion verification returned {checked.status}: {checked.reason}')
    source_bound = (24*n + 20)*rows + (4 + len(str(max(1, rows))))*indices + 4*count + 4096
    if source_bound > limits.max_source_bytes:
        raise ValueError('generated literals exceed max_source_bytes')
    return work


def _literal_rows(matrix):
    def bits(word):
        value = 'Bits.nil'
        for site in reversed(range(matrix.ncols)):
            bit = 'true' if word >> site & 1 else 'false'
            value = f'(Bits.cons {bit} {value})'
        return value
    return '[' + ',\n '.join(bits(word) for word in matrix.rows) + ']'


def render_lean_exclusion(code, record, *, limits=ReplayLimits()):
    """Produce a closed theorem about the actual typed rows supplied to Lean."""
    _admit(code, record, limits)
    same, opposite = (code.hx, code.hz) if record['sector'] == 'x' else (code.hz, code.hx)
    support = '[' + ', '.join('[' + ', '.join(map(str, row)) + ']' for row in record['memberships']) + ']'
    source = f"""import QECLang.ExclusionChecker
set_option maxRecDepth 8192
set_option maxHeartbeats 8000000
namespace QECLangReplay
open QECLang
def sameRows : List (Bits {code.n}) := {_literal_rows(same)}
def oppositeRows : List (Bits {code.n}) := {_literal_rows(opposite)}
def threshold : Nat := {record['through']}
def coefficients : List (List Nat) := {support}
theorem accepted : checkExclusion sameRows oppositeRows threshold coefficients = true := by decide
theorem excluded (e : Bits {code.n}) (hw : weight e ≤ threshold) (hc : Orthogonal oppositeRows e) :
    InSpan sameRows e :=
  checkExclusion_sound (same := sameRows) (opposite := oppositeRows)
    (through := threshold) (memberships := coefficients) accepted e hw hc
end QECLangReplay
"""
    if len(source.encode('utf-8')) > limits.max_source_bytes:
        raise ValueError('generated Lean source exceeds max_source_bytes')
    return source


def read_inputs(code_path, record_path, *, limits=ReplayLimits()):
    policy = JSONLimits(max_bytes=limits.max_input_bytes, max_integer_bits=4096)
    raw = load_json(code_path, limits=policy)
    if (type(raw) is not dict or raw.get('kind') != 'css' or type(raw.get('hx')) is not list
            or type(raw.get('hz')) is not list or len(raw['hx']) + len(raw['hz']) > limits.max_checks):
        raise ValueError('expected bounded positive CSS check rows')
    code = from_dict(raw, max_qubits=limits.max_qubits, max_checks=limits.max_checks, max_bits=limits.max_native_bits)
    return code, load_json(record_path, limits=policy)


def verify_files(code_path, record_path, *, limits=ReplayLimits(), runner=subprocess.run):
    code, record = read_inputs(code_path, record_path, limits=limits)
    source = render_lean_exclusion(code, record, limits=limits)
    project = Path(__file__).resolve().parents[1] / 'formal'
    check_literal_source(source, project=project, filename='Exclusion.lean', timeout=limits.timeout_seconds,
                         runner=runner)
    return {'status': 'lean_literal_verified', 'predicate': 'nontrivial_weight_exclusion',
            'source': record['source'], 'record_id': record['record_id'], 'sector': record['sector'],
            'through': record['through'], 'width': code.n}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('code', type=Path)
    parser.add_argument('record', type=Path)
    parser.add_argument('--emit-source', action='store_true', help='print the admitted Lean source')
    defaults = ReplayLimits()
    for field in fields(defaults):
        parser.add_argument('--' + field.name.replace('_', '-'), type=int, default=getattr(defaults, field.name))
    args = parser.parse_args()
    limits = ReplayLimits(**{field.name: getattr(args, field.name) for field in fields(defaults)})
    if args.emit_source:
        print(render_lean_exclusion(*read_inputs(args.code, args.record, limits=limits), limits=limits), end='')
    else:
        print(json.dumps(verify_files(args.code, args.record, limits=limits), sort_keys=True))


if __name__ == '__main__':
    main()
