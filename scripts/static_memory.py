"""Exchange a sequential static layout and check it offline against the chosen input."""

import argparse
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts), str(scripts.parent / "src")]

from static_checks import contract, reader


def _send(fd, data):
    rest = memoryview(data)
    while rest:
        sent = os.write(fd, rest)
        if sent <= 0:
            raise OSError
        rest = rest[sent:]


def _reject(status, reason):
    try:
        _send(2, contract.wire(dict(status=status, violation=reason)) + b"\n")
    except OSError:
        pass
    return 1


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        _reject("malformed", "arguments")
        self.exit(2)


def _read(path, limits):
    with path.open("rb") as stream:
        return stream.read(limits.max_bytes + 1)


def _run(args):
    if args.command == "profile":
        return contract.wire(contract.profile(args.name))
    profile = _read(args.profile, contract.PROFILE_LIMITS)
    source = _read(args.e4, contract.packet.LIMITS) if args.e4 else None
    if args.command == "star":
        return contract.wire(reader.star(args.code, args.basis, profile, source))
    task = (args.code, args.basis, args.seed, profile)
    if args.command == "candidate":
        from static_checks.candidate import produce

        return produce(*task, source)
    plan = _read(args.program, contract.PROGRAM_LIMITS)
    return contract.wire(reader.inspect(*task, plan, source))


def main():
    parser = _Parser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("profile").add_argument("name", choices=["line3", "grid16"])
    for name in ("candidate", "inspect", "star"):
        command = commands.add_parser(name)
        command.add_argument("code", choices=("zz", *contract.packet.CASES))
        command.add_argument("basis", choices=("x", "z"))
        if name != "star":
            command.add_argument("seed", type=int)
        command.add_argument("profile", type=Path)
        if name == "inspect":
            command.add_argument("program", type=Path)
        command.add_argument("--e4", type=Path)

    args = parser.parse_args()
    try:
        output = _run(args)
    except contract.Rejection as exc:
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
