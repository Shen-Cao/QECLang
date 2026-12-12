"""Propose and verify a minimum-weight correction for one ordered binary system."""
from dataclasses import fields
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace

from qeclang.cli_paired import checked_expansion, decoder_input
from qeclang.decoding.minimum_certificate import MinimumLimitExceeded, admit_minimum_shape
from qeclang.decoding.redundant.certificate import check_redundant_minimum
from qeclang.interop.minimum import MinimumReplayLimits
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, canonical_json, load_json


_LIMITS = {
    "max_axis": (4096, "maximum qubit count or check count per sector"),
    "max_edges": (100_000, "maximum incidences per sector"),
    "max_matrix_bits": (8_000_000, "input matrices and CSS validation bits"),
    "max_bits": (8_000_000, "minimum certificate workspace bits"),
    "max_lift_comparison_units": (1_000_000, "allowance for verifying the cyclic expansion"),
    "max_input_bytes": (8_000_000, "maximum bytes per JSON input"),
}


def register(commands):
    root = commands.add_parser("minimum-correction", help="certify a binary correction's minimum weight")
    verbs = root.add_subparsers(dest="minimum_verb", required=True)
    certify = verbs.add_parser("certify", help="propose exact integer evidence for a supplied correction")
    check = verbs.add_parser("check", help="verify a saved certificate without price optimization")
    obstruct = verbs.add_parser("obstruct", help="seek a proof that original and pair prices are insufficient")
    inspect = verbs.add_parser("check-obstruction", help="verify a price obstruction without deciding minimality")
    for parser in (certify, check, obstruct, inspect):
        parser.add_argument("code", type=Path, help="positive CSS code or scalar cyclic construction JSON")
        parser.add_argument("--component", required=True, choices=("x", "z"),
                            help="physical error component (x uses Hz, z uses Hx)")
        parser.add_argument("--syndrome", required=True, help="0x-prefixed ordered check mask")
        for name, (default, description) in _LIMITS.items():
            parser.add_argument("--" + name.replace("_", "-"), type=int, default=default, help=description)
    for parser in (certify, obstruct, inspect):
        parser.add_argument("--correction", required=True, help="0x-prefixed physical site mask")
        parser.add_argument("--max-pairs", type=int, default=100_000, help="pair-only search or obstruction pair limit")
    for parser in (certify, obstruct):
        parser.add_argument("--max-entries", type=int, default=2_000_000, help="optional LP entries, zero disables")
        parser.add_argument("--max-iterations", type=int, default=10_000, help="optional LP iterations, zero disables")
        parser.add_argument("--scale", type=int, default=1_000_000, help="integer rounding scale")
    fallback = certify.add_mutually_exclusive_group()
    fallback.add_argument("--pair-rows", type=int, default=0, help="try up to this many extra pair XORs")
    fallback.add_argument("--triple-rows", type=int, default=0, help="try up to this many extra pair or triple XORs")
    certify.add_argument("--max-candidates", type=int, default=100_000, help="combined candidates for --triple-rows")
    inspect.add_argument("receipt", type=Path, help="bare obstruction certificate")
    check.add_argument("receipt", type=Path, help="bare minimum-correction certificate")
    check.add_argument("--max-indices", type=int, default=16_384,
                       help="maximum total references to original rows in redundant checks")
    output = check.add_mutually_exclusive_group()
    output.add_argument("--emit-lean-source", action="store_true", help="print the closed Lean theorem to stdout")
    output.add_argument("--lean-project", metavar="PATH", help="verify with a trusted, explicitly selected local Lake project")
    for field in fields(MinimumReplayLimits):
        check.add_argument("--lean-" + field.name.replace("_", "-"), type=int, default=field.default)


def _mask(text, width, name):
    if not re.fullmatch("0[xX][0-9a-fA-F]+", text):
        raise ValueError(f"{name} must be a 0x-prefixed hexadecimal mask")
    digits = text[2:].lstrip("0") or "0"
    if len(digits) > max(1, (width + 3) // 4) or (value := int(digits, 16)).bit_length() > width:
        raise ValueError(f"{name} exceeds its {width}-bit width")
    return value


def _project(text):
    if text is None:
        return None
    path = Path(text)
    if (not text or text.startswith(("//", "\\\\")) or
            (not path.drive and re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", text))):
        raise ValueError("--lean-project requires a local project directory")
    path = path.resolve(strict=True)
    if not path.is_dir() or not any((path / f).is_file() for f in ("lakefile.toml", "lakefile.lean")):
        raise ValueError("--lean-project must name the root of a trusted local Lake project")
    return path


def _propose(args, checks, syndrome, correction, policy):
    from qeclang.decoding.minimum_prices import propose_minimum_correction

    options = dict(**policy, max_entries=args.max_entries, max_iterations=args.max_iterations, scale=args.scale)
    if args.minimum_verb == "obstruct":
        from qeclang.decoding.redundant.obstruction import propose_pair_obstruction

        return propose_pair_obstruction(checks, syndrome, correction, max_pairs=args.max_pairs, **options)
    receipt = propose_minimum_correction(checks, syndrome, correction, **options)
    if receipt is None and args.pair_rows:
        from qeclang.decoding.redundant.producer import propose_redundant_minimum

        receipt = propose_redundant_minimum(checks, syndrome, correction, **options,
                                            pair_rows=args.pair_rows, max_pairs=args.max_pairs)
    elif receipt is None and args.triple_rows:
        from qeclang.decoding.redundant.producer import propose_triple_minimum

        receipt = propose_triple_minimum(checks, syndrome, correction, **options,
                                         max_rows=args.triple_rows, max_candidates=args.max_candidates)
    return receipt


def _verify(args, checks, syndrome, correction, receipt, policy):
    if args.minimum_verb in ("obstruct", "check-obstruction"):
        from qeclang.decoding.redundant.obstruction import check_pair_obstruction

        return check_pair_obstruction(checks, syndrome, correction, receipt, max_pairs=args.max_pairs, **policy)
    if args.minimum_verb == "check":
        policy = dict(**policy, max_indices=args.max_indices)
    if not check_redundant_minimum(checks, syndrome, receipt, **policy):
        return False
    return correction is None or receipt.get("proof", receipt)["correction"] == hex(correction)


def _inspect(args, checks, syndrome, receipt, project, lean):
    from qeclang.interop.minimum import render_minimum_literal, verify_minimum_literal

    result = dict(status="verified", component=args.component, check_matrix="hz" if args.component == "x" else "hx",
                  source=receipt["source"], n=checks.ncols, checks=checks.nrows, syndrome=hex(syndrome))
    if args.minimum_verb == "check-obstruction":
        return dict(**result, schema="qeclang.pair_obstruction_inspection.v1",
                    scope="original_and_pair_prices_with_parity", conclusion="insufficient",
                    minimality="undetermined", correction=receipt["correction"], weight=receipt["weight"]), 0
    if args.emit_lean_source:
        return render_minimum_literal(checks, syndrome, receipt, limits=lean), 0
    proof = receipt.get("proof", receipt)
    result.update(schema="qeclang.minimum_correction_inspection.v1", scope="single_binary_component",
                  correction=proof["correction"], minimum_weight=proof["weight"])
    if "combinations" in receipt:
        result["auxiliary_checks"] = len(receipt["combinations"])
    if project is not None:
        result["lean"] = verify_minimum_literal(checks, syndrome, receipt, project=project, limits=lean)
        if result["lean"]["status"] != "lean_literal_verified":
            raise ArithmeticError("Lean verification failed")
    return result, 0


def _action(args):
    verb = args.minimum_verb
    generating = verb in ("certify", "obstruct")
    extra = ("pair_rows", "triple_rows", "max_pairs", "max_candidates", "max_indices")
    if any(not 0 <= getattr(args, name, 0) < 2**63 for name in (*_LIMITS, *extra)):
        raise ValueError("resource limits must be bounded nonnegative integers")
    wire = JSONLimits(max_bytes=args.max_input_bytes, max_integer_bits=4096)
    shape = SimpleNamespace(max_qubits=args.max_axis, max_checks=args.max_axis, max_edges=args.max_edges)
    item, mx, mz, _ = decoder_input(args.code, wire, shape, args.max_matrix_bits, args.max_lift_comparison_units)
    rows = mz if args.component == "x" else mx
    policy = dict(max_axis=args.max_axis, max_bits=args.max_bits)
    admit_minimum_shape(rows, item.n, **policy)
    syndrome = _mask(args.syndrome, rows, "syndrome")
    correction = None if verb == "check" else _mask(args.correction, item.n, "correction")
    project = lean = None
    if verb == "check":
        project = _project(args.lean_project)
        lean = MinimumReplayLimits(**{f.name: getattr(args, "lean_" + f.name) for f in fields(MinimumReplayLimits)})
        if project is not None or args.emit_lean_source:
            admit_minimum_shape(rows, item.n, max_axis=lean.max_axis, max_bits=lean.max_bits)
    if not generating:
        receipt = load_json(args.receipt, limits=wire)
    code = checked_expansion(item, shape, args.max_matrix_bits)
    checks = code.hz if args.component == "x" else code.hx
    if generating:
        receipt = _propose(args, checks, syndrome, correction, policy)
        if receipt is None:
            kind = "pair obstruction" if verb == "obstruct" else "sufficient integer price"
            return dict(status="inconclusive", reason=f"no {kind} certificate was found"), 2
    try:
        if not _verify(args, checks, syndrome, correction, receipt, policy):
            raise ValueError("certificate failed verification against the supplied inputs")
    except MinimumLimitExceeded:
        raise
    except ValueError as exc:
        if generating:
            raise ArithmeticError("generated evidence failed independent verification") from exc
        return dict(status="invalid_record", reason=str(exc)), 2
    if generating:
        return receipt, 0
    return _inspect(args, checks, syndrome, receipt, project, lean)


def run(args):
    try:
        result, status = _action(args)
    except (JSONLimitExceeded, MinimumLimitExceeded, subprocess.TimeoutExpired) as exc:
        result, status = dict(status="budget_exhausted", reason=str(exc)), 2
    except (subprocess.CalledProcessError, ArithmeticError) as exc:
        result, status = dict(status="verification_failed", reason=str(exc)), 2
    except (ValueError, TypeError, KeyError, OSError) as exc:
        result, status = dict(status="invalid_request", reason=str(exc)), 2
    if isinstance(result, str):
        print(result, end="")
    else:
        print(canonical_json(result))
    return status
