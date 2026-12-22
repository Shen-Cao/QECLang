"""Export or check data-only evidence for the two order-63 manifests."""

import argparse
from pathlib import Path
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts), str(scripts.parent / "src")]

from qeclang.workflow.json_input import JSONLimitExceeded, canonical_json
from rate_optimum.e2_reader import MAX_HALVES, ReplayLimit, inspect
from rate_optimum.e2_record import RECORD_LIMITS, SOURCE_LIMITS, produce


def _read(path, limits):
    with path.open("rb") as stream:
        return stream.read(limits.max_bytes + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export")
    export.add_argument("manifest", type=Path)
    export.add_argument("--witness-only", action="store_true")
    check = commands.add_parser("inspect")
    check.add_argument("manifest", type=Path)
    check.add_argument("record", type=Path)
    check.add_argument("--max-halves", type=int, default=MAX_HALVES)
    args = parser.parse_args()
    try:
        source = _read(args.manifest, SOURCE_LIMITS)
        if args.command == "export":
            sys.stdout.buffer.write(produce(source, witness_only=args.witness_only))
        else:
            result = inspect(source, _read(args.record, RECORD_LIMITS), max_halves=args.max_halves)
            print(canonical_json(result))
    except (ReplayLimit, JSONLimitExceeded) as exc:
        print(canonical_json(dict(status="budget_exhausted", reason=str(exc))), file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(canonical_json(dict(status="rejected", reason=str(exc))), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
