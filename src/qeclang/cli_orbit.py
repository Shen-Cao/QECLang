"""Normalize or compare scalar cyclic seed records and saved study trials."""
from dataclasses import replace
import json
from pathlib import Path
import sqlite3

from .constructions import records
from .experiments.study_trial import StudyTrialNotFound, read_trial_seed
from .workflow.json_input import JSONLimitExceeded, JSONLimits, load_json

_PHYSICAL = ('max_axis', 'max_matrix_bits', 'max_materialization_work',
             'max_lift_comparison_units', 'max_relation_work', 'max_map_indices')


def register(commands):
    parser = commands.add_parser('orbit', help='normalize or compare scalar cyclic lifted-product seeds')
    parser.add_argument('source', type=Path, help='source construction JSON or SQLite study')
    parser.add_argument('target', type=Path, nargs='?', help='target construction JSON or SQLite study')
    parser.add_argument('--source-trial', type=int, help='read this zero-based trial from the source study')
    parser.add_argument('--target-trial', type=int, help='target trial, using the source study if its path is omitted')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--emit-construction', action='store_true', help='write normalized construction JSON')
    mode.add_argument('--emit-relation', action='store_true', help='write a checked physical relation for archive reuse')
    parser.add_argument('--max-input-bytes', type=int, default=4_000_000, help='JSON input bytes per source')
    parser.add_argument('--max-order', type=int, help='maximum cyclic group order')
    parser.add_argument('--max-terms', type=int, help='maximum admitted seed support size')
    parser.add_argument('--max-steps', type=int, help='shared symbolic work for discovery and action checking')
    parser.add_argument('--max-bits', type=int, help='symbolic workspace allowance in bits')
    physical = parser.add_argument_group('physical relation export limits')
    for name in _PHYSICAL:
        physical.add_argument('--' + name.replace('_', '-'), type=int)


def _lift(path, trial, limits, max_bytes):
    if trial is None:
        raw = load_json(path, limits=JSONLimits(max_bytes=max_bytes, max_integer_bits=4096))
    else:
        raw = read_trial_seed(path, trial, max_bytes=max_bytes)['construction']
    orders = raw.get('orders') if isinstance(raw, dict) else None
    if (type(orders) is list and len(orders) == 1 and type(orders[0]) is int
            and orders[0] > limits.max_order):
        raise JSONLimitExceeded('cyclic order exceeds max_order')
    base = records.ConstructionLimits()
    # JSON admission bounds input data. The algebraic search has a separate work policy.
    admission = records.ConstructionLimits(max_bytes=max_bytes, max_terms=max(base.max_terms, limits.max_terms),
        max_order=max(base.max_order, limits.max_order), max_group_size=max(base.max_group_size, limits.max_order),
        max_sites=max(base.max_sites, 2 * limits.max_order), max_exponent=max(base.max_exponent, limits.max_order))
    return records.from_dict(raw, limits=admission)


def _canonical_manifest(source, normalized):
    manifest = records.to_dict(source)
    for matrix in ('a', 'b'):
        manifest[matrix]['entries'][0][0] = [[i] for i in normalized['canonical_supports'][matrix]]
    return manifest


def run(args):
    from .constructions.cyclic_affine import AffineLimits, canonical_cyclic, compare_cyclic
    from .catalog.affine_relation import AffineRelationLimitExceeded, AffineRelationLimits, affine_metric_relation
    try:
        target_path = args.target
        if target_path is None and args.source_trial is not None and args.target_trial is not None:
            target_path = args.source
        if target_path is None and (args.target_trial is not None or args.emit_relation):
            raise ValueError('a target input is required for a target trial or a physical relation')
        if target_path is not None and args.emit_construction:
            raise ValueError('normalized construction export requires a single source')
        options = {key: getattr(args, key) for key in ('max_order', 'max_terms', 'max_steps', 'max_bits')
                   if getattr(args, key) is not None}
        limits = AffineLimits(**options)
        source = _lift(args.source, args.source_trial, limits, args.max_input_bytes)
        if target_path is None:
            result = canonical_cyclic(source, limits=limits)
            ok = result['status'] == 'canonical'
            if ok and args.emit_construction:
                result = _canonical_manifest(source, result)
        else:
            target = _lift(target_path, args.target_trial, limits, args.max_input_bytes)
            result = compare_cyclic(source, target, limits=limits)
            ok = result['status'] == 'matched' or (result['status'] == 'different_orbits' and not args.emit_relation)
            if ok and args.emit_relation:
                physical = {key: getattr(args, key) for key in _PHYSICAL if getattr(args, key) is not None}
                remaining = replace(limits, max_steps=limits.max_steps - result['steps'])
                try:
                    result = affine_metric_relation(source, target, result['action'],
                                                    limits=AffineRelationLimits(symbolic=remaining, **physical))
                except AffineRelationLimitExceeded as error:
                    result, ok = {'status': 'unresolved', 'stage': 'physical_relation',
                                  'reason': str(error), 'comparison': result}, False
    except JSONLimitExceeded as error:
        result, ok = {'status': 'unresolved', 'reason': str(error)}, False
    except StudyTrialNotFound as error:
        result, ok = {'status': 'not_found', 'reason': str(error)}, False
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error) as error:
        result, ok = {'status': 'invalid_request', 'reason': str(error)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
