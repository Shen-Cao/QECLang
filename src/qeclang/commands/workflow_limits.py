"""Shared admission switches for program producers, execution and archive readers."""
from qeclang.workflow.budget import CYCLIC_COUNTERS, MEMORY_OPTIONS


def add_symbolic_options(parser):
    parser.add_argument("--max-lift-order", type=int, help="cyclic factor and total group order at symbolic admission")
    parser.add_argument("--max-lift-group-size", type=int, help="override the total group order ceiling independently")
    parser.add_argument("--max-lift-factors", type=int, help="number of cyclic factors at symbolic admission")
    parser.add_argument("--max-symbolic-sites", type=int, help="symbolic axis bound for construction metadata")
    parser.add_argument("--max-program-integer-bits", type=int, help="input integer width for programs and artifacts")


def symbolic_options(args):
    program, imported = {}, {}
    if args.max_lift_order is not None:
        program.update(max_cyclic_order=args.max_lift_order, max_group_size=args.max_lift_order)
        imported["max_lift_group_size"] = args.max_lift_order
    if args.max_lift_group_size is not None:
        program["max_group_size"] = imported["max_lift_group_size"] = args.max_lift_group_size
    if args.max_lift_factors is not None:
        program["max_group_factors"] = imported["max_lift_factors"] = args.max_lift_factors
    if args.max_symbolic_sites is not None:
        program["max_symbolic_sites"] = imported["max_lift_sites"] = args.max_symbolic_sites
    if args.max_program_integer_bits is not None:
        program["max_integer_bits"] = imported["max_integer_bits"] = args.max_program_integer_bits
    return program, imported


def add_cyclic_options(parser, prefix="--max-"):
    for name in CYCLIC_COUNTERS:
        parser.add_argument(prefix + name.replace("_", "-"), type=int)


def cyclic_options(args, prefix="max_"):
    return {"max_" + name: getattr(args, prefix + name) for name in CYCLIC_COUNTERS
            if getattr(args, prefix + name, None) is not None}


def add_memory_options(parser, prefix="--max-"):
    for name in MEMORY_OPTIONS:
        parser.add_argument(prefix + name.replace("_", "-"), type=int)


def memory_options(args, prefix="max_"):
    return {"max_" + name: getattr(args, prefix + name) for name in MEMORY_OPTIONS
            if getattr(args, prefix + name, None) is not None}
