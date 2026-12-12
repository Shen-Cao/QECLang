"""Recover and check a local integer-price exclusion from a binary decoder search."""
import argparse
from dataclasses import fields
import json
from pathlib import Path
import subprocess
from time import perf_counter_ns

from qeclang.decoding.coverage_certificate import certify_coverage_cut, check_coverage_cut
from qeclang.interop.coverage import CoverageReplayLimits, render_coverage_literal, verify_coverage_literal
from qeclang.workflow.json_input import JSONLimits, load_json
from .examples import example


PROJECT = Path(__file__).resolve().parents[2]/"formal"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("small", "node", "child"))
    parser.add_argument("--certificate", type=Path, help="check a supplied price record for this state")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--emit-certificate", action="store_true", help="write the price record without Lean")
    output.add_argument("--emit-source", action="store_true", help="write the checked Lean input for inspection")
    for field in fields(CoverageReplayLimits):
        parser.add_argument("--" + field.name.replace("_", "-"), type=int, default=field.default)
    args = parser.parse_args(argv)
    try:
        limits = CoverageReplayLimits(**{f.name: getattr(args, f.name) for f in fields(CoverageReplayLimits)})
        checks, syndrome, state = example(args.case)
        policy = dict(max_axis=limits.max_axis, max_bits=limits.max_bits)
        if args.certificate is None:
            record = certify_coverage_cut(checks, syndrome, **state, **policy)
            if record is None:
                raise ValueError("no price cut for this state")
        else:
            record = load_json(args.certificate, limits=JSONLimits(
                max_bytes=65_536, max_payload_items=512, max_payload_depth=3,
                max_string_length=128, max_integer_bits=63))
        check_coverage_cut(checks, syndrome, record, **state, **policy)
        if args.emit_certificate:
            print(json.dumps(record, sort_keys=True, separators=(",", ":")))
            return 0
        if args.emit_source:
            print(render_coverage_literal(checks, syndrome, record, **state, limits=limits), end="")
            return 0
        start = perf_counter_ns()
        result = verify_coverage_literal(checks, syndrome, record, project=PROJECT, **state, limits=limits)
        result.update(case=args.case, elapsed_ns=perf_counter_ns()-start, capacity=record["capacity"],
                      price=sum(record["prices"]), charged_rows=sum(bool(w) for w in record["prices"]))
    except (ValueError, TypeError, OSError, ArithmeticError, subprocess.SubprocessError) as exc:
        reason = (exc.stderr or exc.stdout or str(exc)) if isinstance(exc, subprocess.CalledProcessError) else str(exc)
        print(json.dumps({"status": "refused", "reason": reason[:1024]}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
