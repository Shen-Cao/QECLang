"""Export and independently check one joint X measurement on two four-site blocks."""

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
from four_site_checks import reader

_send, _reject = send, reject  # Historical driver aliases.
EXAMPLE = Path(__file__).resolve().parents[1] / "examples/logical/css_4_2_2_xx.json"
PIN = "1f84d6c6c38fb3e0837ebfc81356380759df816bc73622198de2f512fadc8431"


def _run():
    parser = _Parser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("export")
    for name in ("check", "inspect"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        cmd.add_argument("candidate", type=Path)
        if name == "inspect":
            cmd.add_argument("inspection", type=Path)
        cmd.add_argument("--digest", required=True, action="append")
        cmd.add_argument("--max-work", action="append")
    args = parser.parse_args()
    if args.command == "export":
        return pinned_example(EXAMPLE, reader.INPUT, PIN)
    limits = args.max_work or [str(reader.MAX_WORK)]
    require(len(limits) == len(args.digest) == 1, "arguments")
    value = limits[0]
    require(value.isascii() and value.isdecimal(), "limit")
    digits = value.lstrip("0") or "0"
    require(len(digits) <= len(str(reader.MAX_WORK)), "limit")
    budget = int(digits)
    require(budget <= reader.MAX_WORK, "limit")
    raw = _read(args.candidate, reader.INPUT)
    if args.command == "check":
        return reader.certify(raw, args.digest[0], max_work=budget)
    proof = _read(args.inspection, reader.OUTPUT)
    return wire(reader.inspect(raw, args.digest[0], proof, max_work=budget))


def main():
    return run_offline(_run, timeout_is_interruption=True)


if __name__ == "__main__":
    raise SystemExit(main())
