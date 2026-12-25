"""Export or check fixed Steane Clifford interfaces and a separate feedback clock."""

from importlib.metadata import PackageNotFoundError
from pathlib import Path
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path[:0] = [str(scripts), str(scripts.parent / "src")]

from evidence_runtime import Rejection, deliver, send, snapshot as _read
from evidence_wire import ExitParser as _Parser, reject as _reject, wire
from port_checks import reader
from port_checks.contract import GATE_LIMIT, INPUT, OUTPUT

_send = send  # Historical driver alias.


def _run(args):
    if args.command == "export":
        from port_checks.candidate import produce

        return produce(external=args.external)
    raw = _read(args.candidate, INPUT)
    if args.command == "check":
        return reader.certify(raw, args.digest, max_gates=args.max_gates)
    return wire(
        reader.inspect(raw, args.digest, _read(args.inspection, OUTPUT), max_gates=args.max_gates)
    )


def main():
    parser = _Parser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("export", allow_abbrev=False).add_argument("--external", action="store_true")
    for name in ("check", "inspect"):
        cmd = sub.add_parser(name, allow_abbrev=False)
        cmd.add_argument("candidate", type=Path)
        if name == "inspect":
            cmd.add_argument("inspection", type=Path)
        cmd.add_argument("--digest", required=True)
        cmd.add_argument("--max-gates", default=GATE_LIMIT, type=int)
    args = parser.parse_args()
    try:
        result = _run(args)
    except Rejection as exc:
        return _reject(exc.status, exc.reason)
    except PackageNotFoundError:
        return _reject("dependency_missing", "package")
    except TimeoutError:
        return _reject("timeout", "interrupted")
    except OSError:
        if args.command == "export":
            return _reject("backend_error", "unavailable")
        return _reject("input_io", "unreadable")
    except Exception:
        return _reject("execution_failed", "unexpected")
    return deliver(result, reject=_reject, timeout_is_interruption=False)


if __name__ == "__main__":
    raise SystemExit(main())
