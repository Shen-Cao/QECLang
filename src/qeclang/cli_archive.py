"""Opt-in SQLite publication and lookup for checked workflow bundles."""
from dataclasses import replace
import json
from pathlib import Path

from .catalog.index import LookupLimitExceeded, select_recognized_pair
from .commands.workflow_limits import (add_cyclic_options, add_memory_options, add_symbolic_options,
                                       cyclic_options, memory_options, symbolic_options)


def register(commands):
    archive = commands.add_parser('archive', help='explicitly publish or read workflow evidence')
    verbs = archive.add_subparsers(dest='archive_command', required=True)
    put = verbs.add_parser('put', help='inspect and atomically publish one program/run pair')
    get = verbs.add_parser('get', help='fetch a bundle by digest and check it independently')
    reuse = verbs.add_parser('reuse', help='create a program that rebinds a saved CSS upper witness')
    distance = verbs.add_parser('reuse-distance', help='reconstruct and transport a checked distance interval')
    cyclic = verbs.add_parser('reuse-cyclic', help='rebind a checked component proof to another cyclic parent')
    for parser in (put, get, reuse, distance, cyclic):
        parser.add_argument('database', type=Path)
        parser.add_argument('--allow-prefix', action='store_true')
        parser.add_argument('--max-bundle-bytes', type=int, default=32_000_000)
        parser.add_argument('--max-reader-steps', type=int, default=1_000_000,
                            help='maximum arithmetic units for verification of symbolic rank proofs')
        parser.add_argument('--max-reader-exclusion-steps', type=int, default=1_000_000,
                            help='maximum reader work units for low-weight exclusion evidence')
        add_cyclic_options(parser, "--max-reader-")
        add_memory_options(parser, "--max-reader-")
        parser.add_argument('--max-reader-lift-degree', type=int, default=512)
        parser.add_argument('--max-reader-lift-comparison-units', type=int, default=1_000_000)
        add_symbolic_options(parser)
    put.add_argument('program', type=Path)
    put.add_argument('record', type=Path)
    get.add_argument('key')
    get.add_argument('--expected-program', metavar='SHA256')
    get.add_argument('--include-record', action='store_true', help='include the program and run in the response')
    reuse.add_argument('key')
    reuse.add_argument('witness_node')
    reuse.add_argument('target', type=Path, help='target positive CSS code record')
    reuse.add_argument('maps', type=Path, help='explicit forward and reverse generator maps')
    distance.add_argument('key')
    distance.add_argument('distance_node')
    distance.add_argument('target', type=Path)
    distance.add_argument('relation', type=Path, help='declared metric relation, pair report, or catalog recognition')
    distance.add_argument('--reference-id', help='select a reported match from a catalog recognition result')
    distance.add_argument('--max-reference-cases', type=int, default=128,
                          help='maximum comparisons to inspect when selecting a reference by ID')
    cyclic.add_argument('key')
    cyclic.add_argument('distance_node', help='checked cyclic distance claim on the component')
    cyclic.add_argument('target', type=Path, help='target parent construction')
    cyclic.add_argument('factor', type=Path, help='target component certificate or factor receipt')


def _limits(args):
    from .archive import ArchiveLimits
    from .workflow import CyclicInspectionLimits, MemoryInspectionLimits
    defaults = ArchiveLimits()
    cyclic = cyclic_options(args, "max_reader_")
    memory = memory_options(args, "max_reader_")
    if memory:
        reader = MemoryInspectionLimits(**cyclic, **memory)
    else:
        reader = CyclicInspectionLimits(**cyclic) if cyclic else defaults.inspection
    symbolic, imported = symbolic_options(args)
    return replace(defaults, json=replace(defaults.json, max_bytes=args.max_bundle_bytes),
                   program=replace(defaults.program, **symbolic),
                   inspection=replace(reader, max_rank_steps=args.max_reader_steps,
                                      max_lift_degree=args.max_reader_lift_degree,
                                      max_lift_comparison_units=args.max_reader_lift_comparison_units,
                                      max_exclusion_verify_steps=args.max_reader_exclusion_steps,
                                      artifacts=replace(reader.artifacts, **imported)))


def run(args):
    from .archive import (ArchiveRefused, SQLiteEvidenceStore, publish, retrieve)
    from .archive.protocol import EvidenceStoreLimitExceeded
    from .workflow import Program
    from .workflow.json_input import JSONLimitExceeded, load_json
    import sqlite3
    ok = False
    try:
        limits = _limits(args)
        store = SQLiteEvidenceStore(args.database, readonly=args.archive_command != 'put',
                                    max_bundle_bytes=limits.json.max_bytes)
        if args.archive_command == 'put':
            result = publish(Program.load(args.program, limits=limits.program),
                             load_json(args.record, limits=limits.json), store,
                             limits=limits, allow_prefix=args.allow_prefix)
        elif args.archive_command == 'reuse-cyclic':
            from .archive import make_cyclic_reuse_program
            from .cli_structured import construction_input
            from .commands.cyclic_components import _factor_certificate
            target = construction_input(load_json(args.target, limits=limits.json), limits.json)
            factor = _factor_certificate(load_json(args.factor, limits=limits.json))
            result = make_cyclic_reuse_program(store, args.key, args.distance_node, target, factor,
                                                limits=limits, allow_prefix=args.allow_prefix).to_dict()
        elif args.archive_command in ('reuse', 'reuse-distance'):
            from .io import from_dict
            raw = load_json(args.target, limits=limits.json)
            if not isinstance(raw, dict) or raw.get('kind') != 'css':
                raise ValueError('archive reuse requires a positive CSS target')
            target = from_dict(raw, max_qubits=limits.inspection.artifacts.max_axis,
                               max_checks=limits.inspection.artifacts.max_axis,
                               max_bits=limits.inspection.artifacts.max_matrix_bits)
            if args.archive_command == 'reuse':
                from .archive.reuse import make_reuse_program
                program = make_reuse_program(store, args.key, args.witness_node, target,
                        load_json(args.maps, limits=limits.json), allow_prefix=args.allow_prefix, limits=limits)
            else:
                from .archive.distance_reuse import make_distance_reuse_program
                relation = load_json(args.relation, limits=limits.json)
                if args.reference_id is not None:
                    relation = select_recognized_pair(relation, args.reference_id, max_cases=args.max_reference_cases)
                program = make_distance_reuse_program(store, args.key, args.distance_node, target,
                        relation, allow_prefix=args.allow_prefix, limits=limits)
            result = program.to_dict()
        else:
            result = retrieve(store, args.key, expected_program=args.expected_program,
                              limits=limits, allow_prefix=args.allow_prefix)
            if not args.include_record:
                result.pop('program')
                result.pop('run')
        ok = True
    except ArchiveRefused as exc:
        result = {'status': 'refused', 'inspection': exc.inspection}
    except (JSONLimitExceeded, EvidenceStoreLimitExceeded, LookupLimitExceeded) as exc:
        result = {'status': 'budget_exhausted', 'reason': str(exc)}
    except KeyError:
        result = {'status': 'not_found'}
    except (ValueError, OSError, sqlite3.Error) as exc:
        result = {'status': 'invalid_request', 'reason': str(exc)}
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
