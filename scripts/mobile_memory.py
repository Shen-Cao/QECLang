"""Export or replay a bounded zoned memory trace or the one-round static control."""

from pathlib import Path
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts), str(scripts.parent / "src")]

from memory_checks.packet import LIMITS as SOURCE_LIMITS
from mobile_checks import contract, reader
from static_checks.contract import PROFILE_LIMITS, SEEDS, Rejection, wire
from static_memory import _Parser, _read, _reject, _send


def _run(args):
    if args.command == "profile":
        return wire(contract.profile(args.platform))
    inputs = (
        args.platform,
        args.code,
        args.basis,
        args.rounds,
        args.seed,
        _read(args.profile, PROFILE_LIMITS),
        _read(args.source, SOURCE_LIMITS),
    )
    if args.command == "candidate":
        from mobile_checks.candidate import produce

        return produce(*inputs)
    return wire(reader.inspect(*inputs, _read(args.program, contract.LIMITS)))


def main():
    parser = _Parser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("profile").add_argument("platform", choices=contract.RATIOS)
    for cmd in ("candidate", "inspect"):
        p = commands.add_parser(cmd)
        p.add_argument("platform", choices=(contract.GRID, *contract.RATIOS))
        p.add_argument("code", choices=contract.CASES)
        p.add_argument("basis", choices=("x", "z"))
        p.add_argument("rounds", type=int, choices=(1, 3))
        p.add_argument("seed", type=int, choices=SEEDS)
        p.add_argument("profile", type=Path)
        p.add_argument("source", type=Path)
        if cmd == "inspect":
            p.add_argument("program", type=Path)
    args = parser.parse_args()
    try:
        output = _run(args)
    except Rejection as exc:
        return _reject(exc.status, exc.reason)
    except OSError:
        return _reject("input_io", "unreadable")
    except Exception:
        return _reject("execution_failed", "unexpected")
    try:
        _send(1, output)
    except OSError:
        return _reject("output_io", "delivery")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
