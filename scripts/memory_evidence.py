"""Export or independently inspect a fixed sequential CSS memory experiment."""

import argparse
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts), str(scripts.parent / "src")]

from memory_checks.packet import CASES, LIMITS, ConversionFailure, StimVersionMismatch
from memory_checks.reader import inspect
from qeclang.workflow.json_input import JSONLimitExceeded, canonical_json

MAX_DIAGNOSTIC_BYTES = 128
_REASONS = {
    "invalid_arguments": "invalid command arguments",
    "input_missing": "input file not found",
    "input_denied": "input access denied",
    "input_io": "cannot read input file",
    "input_limit": "input exceeds admission limits",
    "invalid_input": "invalid request, manifest or evidence",
    "dependency_missing": "required package unavailable",
    "dependency_load_failed": "cannot load required package",
    "version_mismatch": "requires Stim 1.16.0",
    "conversion_failed": "memory conversion failed",
    "output_io": "output delivery failed",
    "execution_failed": "command failed",
}


def _write_all(fd, data):
    # Keep both streams out of Python's buffers, including the final newline.
    remaining = memoryview(data)
    while remaining:
        written = os.write(fd, remaining)
        if written <= 0:
            raise OSError("no write progress")
        remaining = remaining[written:]


def _reject(category):
    # Never truncate an external message: even its prefix can contain secrets.
    diagnostic = dict(status="rejected", category=category, reason=_REASONS[category])
    line = canonical_json(diagnostic).encode("ascii") + b"\n"
    if len(line) > MAX_DIAGNOSTIC_BYTES:
        line = b'{"category":"execution_failed","reason":"command failed","status":"rejected"}\n'
    try:
        _write_all(2, line)
    except OSError:
        pass  # A failed diagnostic stream must still result in a failed command.
    return 1


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        _reject("invalid_arguments")
        self.exit(2)


def main():
    parser = _Parser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("export", "inspect"):
        command = commands.add_parser(name)
        command.add_argument("case", choices=CASES)
        command.add_argument("basis", choices=("x", "z"))
        command.add_argument("rounds", type=int)
        command.add_argument("--no-storage", action="store_true")
        if name == "inspect":
            command.add_argument("packet", type=Path)
    args = parser.parse_args()
    spec = (args.case, args.basis, args.rounds)
    try:
        if args.command == "export":
            from memory_checks.producer import produce

            output = produce(*spec, no_storage=args.no_storage)
        else:
            with args.packet.open("rb") as stream:
                wire = stream.read(LIMITS.max_bytes + 1)
            verdict = inspect(wire, *spec, no_storage=args.no_storage)
            output = canonical_json(verdict).encode("ascii") + b"\n"
    except FileNotFoundError:
        return _reject("input_missing")
    except PermissionError:
        return _reject("input_denied")
    except OSError:
        return _reject("input_io")
    except JSONLimitExceeded:
        return _reject("input_limit")
    except StimVersionMismatch:
        return _reject("version_mismatch")
    except ConversionFailure:
        return _reject("conversion_failed")
    except ValueError:
        return _reject("invalid_input")
    except ModuleNotFoundError as exc:
        if exc.name in ("stim", "numpy"):
            return _reject("dependency_missing")
        return _reject("dependency_load_failed")
    except ImportError:
        return _reject("dependency_load_failed")
    except Exception:
        # Keep unexpected backend exceptions private at the process boundary.
        return _reject("execution_failed")
    try:
        _write_all(1, output)
    except OSError:
        return _reject("output_io")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
