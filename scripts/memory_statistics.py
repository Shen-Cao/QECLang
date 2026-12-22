"""Generate and audit fixed matched-error and independent memory samples."""

import argparse
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts), str(scripts.parent / "src")]

from memory_study.contract import STAGES, design, require, wire
from memory_study.reader import inspect


def write(fd, data):
    view = memoryview(data)
    while view:
        n = os.write(fd, view)
        if not n:
            raise OSError("output")
        view = view[n:]


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("arguments")


def main():
    try:
        parser = Parser(description=__doc__)
        commands = parser.add_subparsers(dest="action", required=True)
        commands.add_parser("register")
        for action in ("produce", "inspect"):
            cmd = commands.add_parser(action)
            cmd.add_argument("stage", choices=STAGES)
            cmd.add_argument("root", type=Path)
            cmd.add_argument("--digest", required=action == "inspect")
        args = parser.parse_args()
        if args.action == "register":
            out = wire(design())
        elif args.action == "inspect":
            out = wire(inspect(args.root, args.stage, args.digest)) + b"\n"
        else:
            if args.stage == "history":
                require(args.digest is None, "unexpected digest")
            else:
                inspect(args.root, STAGES[STAGES.index(args.stage) - 1], args.digest)
            from memory_study.producer import produce

            out = produce(args.root, args.stage, args.digest).encode("ascii") + b"\n"
    except Exception:
        message = b'{"status":"rejected","category":"invalid_input_or_execution_failure"}\n'
    else:
        try:
            write(1, out)
            return 0
        except OSError:
            message = b'{"status":"rejected","category":"output_io"}\n'
    try:
        write(2, message)
    except OSError:
        pass
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
