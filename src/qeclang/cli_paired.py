"""Run a paired decoder experiment from two CSS records and an oriented map."""
from dataclasses import fields
import json
from pathlib import Path

from .decoding.paired import PairedDecodingLimitExceeded, PairedDecodingLimits, simulate_paired_css_memory
from .io import from_dict
from .workflow.json_input import JSONLimitExceeded, JSONLimits, load_json


def register(commands):
    parser = commands.add_parser('decode-pair', help='compare decoders on paired physical errors and perfect syndromes')
    parser.add_argument('source', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('relation', type=Path, help='qeclang.css_metric_relation.v1 from source to target')
    parser.add_argument('--probability', type=float, required=True, help='per-site depolarizing probability')
    parser.add_argument('--trials', type=int, required=True)
    parser.add_argument('--seed', type=int, required=True)
    parser.add_argument('--iterations', type=int, default=20)
    parser.add_argument('--confidence', type=float, default=0.95)
    budgets = parser.add_argument_group('resource limits')
    budgets.add_argument('--max-input-bytes', type=int, default=8_000_000, help='per input JSON file')
    for field in fields(PairedDecodingLimits):
        budgets.add_argument('--' + field.name.replace('_', '-'), type=int)


def _load_code(path, policy, limits):
    raw = load_json(path, limits=policy)
    if type(raw) is not dict or raw.get('kind') != 'css':
        raise ValueError('paired decoding requires positive CSS input records')
    n, hx, hz = raw.get('n'), raw.get('hx'), raw.get('hz')
    if type(n) is int and n >= 0 and type(hx) is list and type(hz) is list:
        mx, mz = len(hx), len(hz)
        if (n > limits.max_qubits or max(mx, mz) > limits.max_checks
                or (mx+mz)*n + mx*mz > limits.max_relation_bits):
            raise PairedDecodingLimitExceeded('CSS input exceeds the shape or packed relation budget')
        for matrix in (hx, hz):
            if all(type(row) is list for row in matrix) and sum(map(len, matrix)) > limits.max_edges:
                raise PairedDecodingLimitExceeded('CSS input exceeds max_edges per sector')
    return from_dict(raw, max_qubits=limits.max_qubits, max_checks=limits.max_checks, max_bits=limits.max_relation_bits)


def run(args):
    try:
        limits = PairedDecodingLimits(**{f.name: getattr(args, f.name) for f in fields(PairedDecodingLimits)
                                         if getattr(args, f.name) is not None})
        policy = JSONLimits(max_bytes=args.max_input_bytes, max_integer_bits=4096)
        source = _load_code(args.source, policy, limits)
        target = _load_code(args.target, policy, limits)
        result = simulate_paired_css_memory(source, target, load_json(args.relation, limits=policy),
                                            args.probability, trials=args.trials, seed=args.seed,
                                            iterations=args.iterations, confidence=args.confidence, limits=limits)
        status = 0
    except (JSONLimitExceeded, PairedDecodingLimitExceeded) as error:
        result, status = {'status': 'budget_exhausted', 'reason': str(error)}, 2
    except (ValueError, TypeError, KeyError, OSError) as error:
        result, status = {'status': 'invalid_request', 'reason': str(error)}, 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return status
