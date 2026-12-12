"""Compare CSS decoders with a checked coordinate map or a shared physical order."""
from dataclasses import fields
import json
from pathlib import Path

from .cli_structured import construction_input
from .constructions import LiftedProduct, records
from .decoding.matched import MatchedDecodingLimitExceeded, MatchedDecodingLimits, simulate_matched_css_memory
from .decoding.paired import PairedDecodingLimitExceeded, PairedDecodingLimits, simulate_paired_css_memory
from .io import from_dict
from .workflow.json_input import JSONLimitExceeded, JSONLimits, load_json
from .workflow.lift_relations import check_lift, comparison_units


def register(commands):
    parser = commands.add_parser('decode-pair', help='compare decoders on paired physical errors and perfect syndromes')
    parser.add_argument('source', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('relation', type=Path, help='qeclang.css_metric_relation.v1 from source to target')
    _options(parser, PairedDecodingLimits)
    matched = commands.add_parser(
        'decode-matched', help='compare equal-length CSS codes on identical coordinate errors',
        description='Apply the same depolarizing errors to both codes in their supplied site order. '
                    'Each code uses its own logical frame. The codes may have different logical dimensions.')
    for role in ('source', 'target'):
        matched.add_argument(role, type=Path, help='positive CSS code or scalar cyclic construction JSON')
    matched.add_argument('--max-matrix-bits', type=int, default=8_000_000,
                         help='check and validation matrix bits per input')
    matched.add_argument('--max-lift-comparison-units', type=int, default=1_000_000,
                         help='shared allowance for checking ordered cyclic expansions')
    _options(matched, MatchedDecodingLimits)


def _options(parser, limit_type):
    parser.add_argument('--probability', type=float, required=True, help='per-site depolarizing probability')
    parser.add_argument('--trials', type=int, required=True)
    parser.add_argument('--seed', type=int, required=True)
    parser.add_argument('--iterations', type=int, default=20)
    parser.add_argument('--confidence', type=float, default=0.95)
    budgets = parser.add_argument_group('resource limits')
    budgets.add_argument('--max-input-bytes', type=int, default=8_000_000, help='per input JSON file')
    for field in fields(limit_type):
        budgets.add_argument('--' + field.name.replace('_', '-'), type=int)


def _shape(n, mx, mz, limits, bits):
    if n > limits.max_qubits or max(mx, mz) > limits.max_checks or (mx+mz)*n + mx*mz > bits:
        raise JSONLimitExceeded('CSS input exceeds the shape or packed matrix budget')


def _packed_code(raw, limits, bits):
    if type(raw) is not dict or raw.get('kind') != 'css':
        raise ValueError('decoding requires positive CSS input records')
    n, hx, hz = raw.get('n'), raw.get('hx'), raw.get('hz')
    if type(n) is int and n >= 0 and type(hx) is list and type(hz) is list:
        mx, mz = len(hx), len(hz)
        _shape(n, mx, mz, limits, bits)
        for matrix in (hx, hz):
            if all(type(row) is list for row in matrix) and sum(map(len, matrix)) > limits.max_edges:
                raise JSONLimitExceeded('CSS input exceeds max_edges per sector')
    return from_dict(raw, max_qubits=limits.max_qubits, max_checks=limits.max_checks, max_bits=bits)


def decoder_input(path, policy, limits, bits, remaining):
    """Admit CSS data or a scalar manifest before any cyclic matrix expansion."""
    if bits < 0 or remaining < 0:
        raise ValueError('matrix and lift comparison limits must be nonnegative')
    raw = load_json(path, limits=policy)
    if type(raw) is not dict or raw.get('schema') != records.SCHEMA:
        code = _packed_code(raw, limits, bits)
        return code, code.hx.nrows, code.hz.nrows, remaining
    orders = raw.get('orders')
    if (type(orders) is not list or len(orders) != 1 or type(orders[0]) is not int or orders[0] < 1
            or any(type(raw.get(k)) is not dict or raw[k].get('shape') != [1, 1] for k in ('a', 'b'))):
        raise ValueError('decoding requires scalar seeds over one cyclic group')
    mx = mz = orders[0]
    _shape(2*mx, mx, mz, limits, bits)
    item = construction_input(raw, policy, max_factors=1)
    profile = item.locality()
    if max(profile.x_nonzeros, profile.z_nonzeros) > limits.max_edges:
        raise JSONLimitExceeded('cyclic expansion exceeds max_edges per sector')
    remaining -= comparison_units(item)
    if remaining < 0:
        raise JSONLimitExceeded('ordered cyclic checks exceed max_lift_comparison_units')
    return item, mx, mz, remaining


def checked_expansion(item, limits, bits):
    if not isinstance(item, LiftedProduct):
        return item
    code = item.lower(max_sites=limits.max_qubits, max_bits=bits, max_blocks=4)
    check_lift(item, code)
    return code


def _matched_codes(args, policy, limits):
    bits, remaining = args.max_matrix_bits, args.max_lift_comparison_units
    inputs = []
    for path in (args.source, args.target):
        item, mx, mz, remaining = decoder_input(path, policy, limits, bits, remaining)
        if (mx+mz)*item.n + 2*item.n**2 > limits.max_frame_bits:
            raise JSONLimitExceeded('matched decoding exceeds max_frame_bits')
        inputs.append(item)
    if inputs[0].n != inputs[1].n:
        raise ValueError('matched decoding requires equal physical widths')
    return [checked_expansion(item, limits, bits) for item in inputs]


def run(args):
    try:
        matched = args.command == 'decode-matched'
        kind = MatchedDecodingLimits if matched else PairedDecodingLimits
        limits = kind(**{f.name: getattr(args, f.name) for f in fields(kind) if getattr(args, f.name) is not None})
        policy = JSONLimits(max_bytes=args.max_input_bytes, max_integer_bits=4096)
        options = dict(trials=args.trials, seed=args.seed, iterations=args.iterations,
                       confidence=args.confidence, limits=limits)
        if matched:
            source, target = _matched_codes(args, policy, limits)
            result = simulate_matched_css_memory(source, target, args.probability, **options)
        else:
            source = _packed_code(load_json(args.source, limits=policy), limits, limits.max_relation_bits)
            target = _packed_code(load_json(args.target, limits=policy), limits, limits.max_relation_bits)
            result = simulate_paired_css_memory(source, target, load_json(args.relation, limits=policy),
                                                args.probability, **options)
        status = 0
    except (JSONLimitExceeded, PairedDecodingLimitExceeded, MatchedDecodingLimitExceeded) as error:
        result, status = {'status': 'budget_exhausted', 'reason': str(error)}, 2
    except (ValueError, TypeError, KeyError, OSError, OverflowError) as error:
        result, status = {'status': 'invalid_request', 'reason': str(error)}, 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return status
