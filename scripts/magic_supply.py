"""Export, check or inspect a single logical T with a nominal supply clock."""

from pathlib import Path
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts), str(scripts.parent / "src")]

from evidence_runtime import (
    Rejection as Rejection,
    pinned_example,
    require,
    send,
    snapshot as _read,
)
from evidence_wire import Parser as _Parser, reject, run_offline, wire
from magic_checks import reader

_send, _reject = send, reject  # Historical driver aliases.
EXAMPLE = Path(__file__).resolve().parents[1] / "examples/logical/steane_t_supply.json"
PIN = "a5b523dfede73182b9885f4a08df5290c8f524ab58826242b1e3fa53880a47c4"


def _run():
    parser = _Parser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("export")
    for name in ("check", "inspect"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("candidate", type=Path)
        if name == "inspect":
            command.add_argument("inspection", type=Path)
        command.add_argument("--digest", required=True, action="append")
        command.add_argument("--max-work", type=int, action="append")
    args = parser.parse_args()
    if args.command == "export":
        return pinned_example(EXAMPLE, reader.INPUT, PIN)
    limits = args.max_work or [reader.MAX_WORK]
    require(len(limits) == len(args.digest) == 1, "arguments")
    raw = _read(args.candidate, reader.INPUT)
    if args.command == "check":
        return reader.certify(raw, args.digest[0], max_work=limits[0])
    proof = _read(args.inspection, reader.OUTPUT)
    return wire(reader.inspect(raw, args.digest[0], proof, max_work=limits[0]))


def main():
    return run_offline(_run, timeout_is_interruption=True)


if __name__ == "__main__":
    raise SystemExit(main())
