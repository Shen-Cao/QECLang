"""Export, check or inspect a single logical T with a nominal supply clock."""

import argparse
from hashlib import sha256
from pathlib import Path
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts), str(scripts.parent / "src")]

from magic_checks import reader
from static_checks.contract import Rejection, require, wire
from static_memory import _read, _reject, _send

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/logical/steane_t_supply.json"
PIN = "a5b523dfede73182b9885f4a08df5290c8f524ab58826242b1e3fa53880a47c4"


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Rejection("arguments")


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
        raw = _read(EXAMPLE, reader.INPUT)
        require(len(raw) <= reader.INPUT.max_bytes, "json_limit", "budget_exhausted")
        require(sha256(raw).hexdigest() == PIN, "example_digest")
        return raw
    limits = args.max_work or [reader.MAX_WORK]
    require(len(limits) == len(args.digest) == 1, "arguments")
    raw = _read(args.candidate, reader.INPUT)
    if args.command == "check":
        return reader.certify(raw, args.digest[0], max_work=limits[0])
    proof = _read(args.inspection, reader.OUTPUT)
    return wire(reader.inspect(raw, args.digest[0], proof, max_work=limits[0]))


def main():
    try:
        raw = _run()
    except Rejection as exc:
        return _reject(exc.status, exc.reason)
    except TimeoutError:
        return _reject("timeout", "interrupted")
    except OSError:
        return _reject("input_io", "unreadable")
    except Exception:
        return _reject("execution_failed", "unexpected")
    try:
        _send(1, raw)
    except TimeoutError:
        return _reject("timeout", "interrupted")
    except OSError:
        return _reject("output_io", "delivery")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
