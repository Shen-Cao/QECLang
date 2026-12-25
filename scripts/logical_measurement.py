"""Export the fixed Steane joint Z example, check it, or inspect a prior result."""

from pathlib import Path
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts), str(scripts.parent / "src")]

from evidence_runtime import Rejection, pinned_example, send, snapshot as _read
from evidence_wire import Parser as _Parser, reject, run_offline, wire
from measurement_checks import reader

_send, _reject = send, reject  # Historical driver aliases.
EXAMPLE = Path(__file__).resolve().parents[1] / "examples/logical/steane_zz.json"
EXAMPLE_PIN = "6dce95f847422aea3d792290520dc1c99e4eec4c4f749f4e03990d711f355127"


def _run():
    parser = _Parser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("export")
    for name in ("check", "inspect"):
        cmd = sub.add_parser(name, allow_abbrev=False)
        cmd.add_argument("candidate", type=Path)
        if name == "inspect":
            cmd.add_argument("inspection", type=Path)
        cmd.add_argument("--digest", required=True, action="append")
        cmd.add_argument("--max-work", type=int, action="append")
    args = parser.parse_args()
    if args.command == "export":
        return pinned_example(EXAMPLE, reader.INPUT, EXAMPLE_PIN)
    limits = args.max_work or [reader.MAX_WORK]
    if len(args.digest) != 1 or len(limits) != 1:
        raise Rejection("arguments")
    raw = _read(args.candidate, reader.INPUT)
    if args.command == "check":
        return reader.certify(raw, args.digest[0], max_work=limits[0])
    proof = _read(args.inspection, reader.OUTPUT)
    return wire(reader.inspect(raw, args.digest[0], proof, max_work=limits[0]))


def main():
    return run_offline(_run, timeout_is_interruption=False)


if __name__ == "__main__":
    raise SystemExit(main())
