"""Run and inspect reproducible same-site comparisons of CSS memory decoders."""
from dataclasses import fields, replace
from pathlib import Path

from qeclang.cli_paired import _matched_codes
from qeclang.decoding.matched import MatchedDecodingLimitExceeded
from qeclang.experiments.memory_pair import (
    InvalidMemoryPairReceipt, MemoryPairLimits, check_memory_pair, run_memory_pair,
)
from qeclang.experiments.memory_pair.model import REQUEST_LIMITS
from qeclang.experiments.memory_pair.receipt import receipt_limits
from qeclang.workflow.json_input import (
    JSONLimitExceeded, JSONLimits, canonical_json, load_json, loads_json,
)


_WORK = {
    "max_branch_bits": "maximum branch workspace bits per sector",
    "max_total_nodes": "combined branch node allowance across arms and trials",
    "max_bp_work": "combined belief propagation work allowance",
    "max_osd_work": "combined ordered statistics decoding work allowance",
    "max_receipt_bytes": "maximum receipt bytes excluding one final newline",
}


def register(commands):
    root = commands.add_parser("memory-pair", help="run and inspect matched CSS memory experiments")
    verbs = root.add_subparsers(dest="memory_verb", required=True)
    produce = verbs.add_parser("run", help="run a fixed request and emit its compact receipt")
    inspect = verbs.add_parser("inspect", help="replay the request and verify its receipt under fresh limits")
    for parser in (produce, inspect):
        for role in ("source", "target"):
            parser.add_argument(role, type=Path, help="positive CSS code or scalar cyclic construction JSON")
        parser.add_argument("request", type=Path, help="qeclang.memory_pair.v1 experiment request")
        parser.add_argument("--max-input-bytes", type=int, default=8_000_000,
                            help="byte limit for each code input and the request")
        parser.add_argument("--max-matrix-bits", type=int, default=8_000_000,
                            help="check and validation matrix bits per code")
        parser.add_argument("--max-lift-comparison-units", type=int, default=1_000_000,
                            help="shared allowance for verifying ordered cyclic expansions")
        for field in fields(MemoryPairLimits):
            parser.add_argument("--" + field.name.replace("_", "-"), type=int, help=_WORK.get(field.name))
    inspect.add_argument("receipt", type=Path, help="receipt from memory-pair run")


def _receipt(path, limits):
    policy = receipt_limits(limits)
    # One optional LF belongs to stdout framing. Read one more byte to detect overflow.
    with path.open("rb") as stream:
        data = stream.read(policy.max_bytes + 2).removesuffix(b"\n")
    try:
        return loads_json(data, limits=policy)
    except JSONLimitExceeded:
        raise
    except ValueError as exc:
        raise InvalidMemoryPairReceipt(str(exc)) from exc


def run(args):
    try:
        limits = MemoryPairLimits(**{f.name: getattr(args, f.name) for f in fields(MemoryPairLimits)
                                     if getattr(args, f.name) is not None})
        wire = JSONLimits(max_bytes=args.max_input_bytes, max_integer_bits=4096)
        request_policy = replace(REQUEST_LIMITS, max_bytes=min(REQUEST_LIMITS.max_bytes, wire.max_bytes))
        request = load_json(args.request, limits=request_policy)
        source, target = _matched_codes(args, wire, limits)
        if args.memory_verb == "run":
            result = run_memory_pair(source, target, request, limits=limits)
        else:
            receipt = _receipt(args.receipt, limits)
            result = check_memory_pair(source, target, request, receipt, limits=limits)
        status = 0
    except InvalidMemoryPairReceipt as exc:
        result, status = {"status": "invalid_receipt", "reason": str(exc)}, 2
    except (JSONLimitExceeded, MatchedDecodingLimitExceeded) as exc:
        result, status = {"status": "budget_exhausted", "reason": str(exc)}, 2
    except (TypeError, ValueError, KeyError, OSError, OverflowError) as exc:
        result, status = {"status": "invalid_request", "reason": str(exc)}, 2
    print(canonical_json(result))
    return status
