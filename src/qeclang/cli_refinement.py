"""Data-only decisions and offline inspection for a pair of study representatives."""
from dataclasses import replace
from pathlib import Path

from .cli_study import add_assessment_arguments, assessment_options
from .experiments.decision_inspection import inspect_contender_decision
from .experiments.refinement_decision import ContenderLimits, compare_study_contenders
from .workflow.json_input import JSONLimits, load_json


def register(sub):
    compare = sub.add_parser('decide', help='refine two representative intervals in a read-only study snapshot')
    compare.add_argument('database')
    compare.add_argument('--incumbent', type=int, required=True, help='zero-based incumbent trial')
    compare.add_argument('--challenger', type=int, required=True, help='zero-based challenger trial')
    inspect = sub.add_parser('inspect-decision', help='check a saved comparison receipt without its database')
    inspect.add_argument('receipt', type=Path)
    for parser in (compare, inspect):
        add_assessment_arguments(parser)
        for name in ('max-calls', 'max-input-bytes', 'max-proposal-sites', 'max-affine-steps',
                     'max-lift-comparison-units', 'max-reader-exclusion-steps'):
            parser.add_argument('--' + name, type=int)


def run(args):
    defaults = ContenderLimits()
    common = {name: getattr(args, name) for name in ('max_calls', 'max_input_bytes', 'max_proposal_sites',
              'max_exclusion_steps', 'max_lift_comparison_units') if getattr(args, name) is not None}
    assessment = replace(defaults.assessment, **assessment_options(args))
    if args.max_reader_exclusion_steps is not None:
        assessment = replace(assessment, inspection=replace(assessment.inspection,
                             max_exclusion_verify_steps=args.max_reader_exclusion_steps))
    affine = defaults.affine if args.max_affine_steps is None else replace(defaults.affine, max_steps=args.max_affine_steps)
    limits = replace(defaults, assessment=assessment, affine=affine, **common)
    if args.checked_verb == 'decide':
        row = compare_study_contenders(args.database, args.incumbent, args.challenger, limits=limits)
        return row, row['status'] == 'checked' and row['decision'] != 'unresolved'
    receipt = load_json(args.receipt, limits=JSONLimits(max_bytes=limits.max_input_bytes,
                        max_payload_items=8_000_000, max_integer_bits=4096))
    row = inspect_contender_decision(receipt, limits=limits)
    return row, row['reader_status'] == 'checked'
