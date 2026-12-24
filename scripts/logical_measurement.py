"""Export the fixed Steane joint Z example, check it, or inspect a prior result."""

import argparse
from hashlib import sha256
from pathlib import Path
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts), str(scripts.parent / "src")]

from measurement_checks import reader
from static_checks.contract import Rejection, wire
from static_memory import _read, _reject, _send

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/logical/steane_zz.json"
EXAMPLE_PIN = "6dce95f847422aea3d792290520dc1c99e4eec4c4f749f4e03990d711f355127"


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Rejection("arguments")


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
        raw = _read(EXAMPLE, reader.INPUT)
        if len(raw) > reader.INPUT.max_bytes:
            raise Rejection("json_limit", "budget_exhausted")
        if sha256(raw).hexdigest() != EXAMPLE_PIN:
            raise Rejection("example_digest")
        return raw
    limits = args.max_work or [reader.MAX_WORK]
    if len(args.digest) != 1 or len(limits) != 1:
        raise Rejection("arguments")
    raw = _read(args.candidate, reader.INPUT)
    if args.command == "check":
        return reader.certify(raw, args.digest[0], max_work=limits[0])
    proof = _read(args.inspection, reader.OUTPUT)
    return wire(reader.inspect(raw, args.digest[0], proof, max_work=limits[0]))


def main():
    try:
        result = _run()
    except Rejection as exc:
        return _reject(exc.status, exc.reason)
    except TimeoutError:
        return _reject("timeout", "interrupted")
    except OSError:
        return _reject("input_io", "unreadable")
    except Exception:
        return _reject("execution_failed", "unexpected")
    try:
        _send(1, result)
    except OSError:
        return _reject("output_io", "delivery")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
