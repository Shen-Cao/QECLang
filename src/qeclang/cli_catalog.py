"""Inspect a small versioned reference corpus under an explicit equality relation."""
import json
from pathlib import Path

from .catalog import LookupLimits, PermutationLimits, default_index, find_css_permutation
from .catalog.index import LookupLimitExceeded
from .io import from_dict, to_dict
from .workflow.json_input import JSONLimitExceeded, JSONLimits, load_json


def register(commands):
    from .cli_published import register_catalog
    catalog = commands.add_parser('catalog', help='compare positive CSS presentations under stated relations')
    sub = catalog.add_subparsers(dest='catalog_command', required=True)
    register_catalog(sub)
    sub.add_parser('list', help='list reference metadata')
    show = sub.add_parser('show', help='emit the exact support record for one reference')
    show.add_argument('identifier')
    lookup = sub.add_parser('lookup', help='look up equal generator spaces in a named coordinate frame')
    lookup.add_argument('query', type=Path)
    lookup.add_argument('--permutation', type=Path, help='optional JSON list mapping old query sites to reference sites')
    lookup.add_argument('--max-map-attempts', type=int, default=16)
    lookup.add_argument('--max-map-bits', type=int, default=1_000_000)
    lookup.add_argument('--max-axis', type=int, default=256)
    recognize = sub.add_parser('recognize', help='search the catalog for an unknown physical qubit relabeling')
    compare = sub.add_parser('compare', help='find a qubit permutation between two CSS presentations')
    policy = PermutationLimits()
    for parser in (recognize, compare):
        parser.add_argument('query', type=Path)
        parser.add_argument('--max-nodes', type=int, default=policy.max_nodes,
                            help='total search-node allowance')
        parser.add_argument('--max-steps', type=int, default=policy.max_steps,
                            help='total algebra and proof work allowance')
        parser.add_argument('--max-map-bits', type=int, default=policy.max_map_bits)
        parser.add_argument('--max-map-indices', type=int, default=policy.max_map_indices)
        parser.add_argument('--max-axis', type=int, default=policy.max_axis)
        parser.add_argument('--max-matrix-bits', type=int, default=policy.max_matrix_bits)
    compare.add_argument('target', type=Path)
    compare.add_argument('--emit-relation', action='store_true',
                         help='emit a verified physical relation for paired decoding or archive reuse')


def _read_css(path, limits):
    data = load_json(path, limits=JSONLimits(max_bytes=10_000_000, max_integer_bits=4096))
    if not isinstance(data, dict) or data.get('kind') != 'css':
        raise ValueError('catalog comparison requires a positive CSS support record')
    n, hx, hz = data.get('n'), data.get('hx'), data.get('hz')
    if type(n) is int and n >= 0 and isinstance(hx, list) and isinstance(hz, list):
        mx, mz = len(hx), len(hz)
        if max(n, mx, mz) > limits.max_axis or (mx + mz) * n + mx * mz > limits.max_matrix_bits:
            raise LookupLimitExceeded('CSS input exceeds the axis or matrix budget')
    return from_dict(data, max_qubits=limits.max_axis, max_checks=limits.max_axis,
                     max_bits=limits.max_matrix_bits)


def run(args):
    from .catalog.references import build_reference, reference_cases
    status = 0
    try:
        if args.catalog_command == 'bb':
            from .cli_published import catalog_result
            result, status = catalog_result(args)
        elif args.catalog_command == 'list':
            result = {'schema': 'qeclang.reference_list.v1', 'cases': [case.to_dict() for case in reference_cases()]}
        elif args.catalog_command == 'show':
            result = to_dict(build_reference(args.identifier))
        elif args.catalog_command == 'lookup':
            limits = LookupLimits(max_map_attempts=args.max_map_attempts, max_map_bits=args.max_map_bits,
                                  max_axis=args.max_axis)
            query = _read_css(args.query, limits)
            permutation = load_json(args.permutation) if args.permutation else None
            result = default_index(limits=limits).lookup(query, permutation=permutation)
        else:
            policy = PermutationLimits(max_nodes=args.max_nodes, max_steps=args.max_steps,
                                       max_map_bits=args.max_map_bits, max_axis=args.max_axis,
                                       max_map_indices=args.max_map_indices, max_matrix_bits=args.max_matrix_bits)
            query = _read_css(args.query, policy)
            if args.catalog_command == 'compare':
                result = find_css_permutation(query, _read_css(args.target, policy), limits=policy)
                if args.emit_relation:
                    if result['status'] == 'verified':
                        from .archive.permutation_relation import METRIC_SCHEMA
                        result = {'schema': METRIC_SCHEMA, **{key: result[key] for key in
                                  ('source', 'target', 'permutation', 'maps')}}
                    else:
                        status = 2
            else:
                limits = LookupLimits(max_axis=policy.max_axis, max_matrix_bits=policy.max_matrix_bits)
                result = default_index(limits=limits).recognize(query, limits=policy)
    except (LookupLimitExceeded, JSONLimitExceeded) as error:
        result = {'status': 'budget_exhausted', 'reason': str(error)}
        status = 2
    except (ValueError, TypeError, OSError, KeyError) as error:
        result = {'status': 'invalid_request', 'reason': str(error)}
        status = 2
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return status
