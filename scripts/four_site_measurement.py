"""Export and independently check one joint X measurement on two four-site blocks."""

import argparse
from hashlib import sha256
from pathlib import Path
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts), str(scripts.parent / "src")]

from four_site_checks import reader
from static_checks.contract import Rejection, require, wire
from static_memory import _read, _reject, _send

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/logical/css_4_2_2_xx.json"
PIN = "1f84d6c6c38fb3e0837ebfc81356380759df816bc73622198de2f512fadc8431"


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Rejection("arguments")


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
        raw = _read(EXAMPLE, reader.INPUT)
        require(len(raw) <= reader.INPUT.max_bytes, "json_limit", "budget_exhausted")
        require(sha256(raw).hexdigest() == PIN, "example_digest")
        return raw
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
    except TimeoutError:
        return _reject("timeout", "interrupted")
    except OSError:
        return _reject("output_io", "delivery")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
