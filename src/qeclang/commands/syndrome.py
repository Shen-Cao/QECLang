"""Find separate minimum-weight X and Z corrections for an ordered CSS syndrome."""
import json
from pathlib import Path
import re

from qeclang.analysis.certificate_io import presentation_fingerprint
from qeclang.cli_paired import checked_expansion, decoder_input
from qeclang.decoding.branch import BranchDecoder, BranchDecodingLimitExceeded
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits


_SCHEMA = "qeclang.css_branch_decode.v1"
_HEX = re.compile(r"0[xX][0-9a-fA-F]+")
_LIMITS = {
    "max_nodes": (100_000, "visited supports per sector across all search depths"),
    "max_qubits": (4096, "maximum physical width"),
    "max_checks": (4096, "maximum rows per check matrix"),
    "max_edges": (100_000, "maximum incidences per check matrix"),
    "max_bits": (8_000_000, "packed decoder workspace bits per sector"),
    "max_matrix_bits": (8_000_000, "input matrices and CSS validation bits"),
    "max_input_bytes": (8_000_000, "maximum JSON input bytes"),
    "max_lift_comparison_units": (1_000_000, "work allowance for checking a cyclic expansion"),
}


def register(commands):
    parser = commands.add_parser(
        "decode-syndrome", help="decode an ordered CSS syndrome by bounded support branching",
        description="Minimize X and Z weights independently, with bit i denoting check row i. "
                    "Syndrome agreement alone leaves logical recovery unknown.",
        epilog="For each sector, found reports a minimum. weight_limit excludes solutions "
               "through the radius, including inconsistent syndromes. budget_exhausted leaves "
               "the question open.")
    parser.add_argument("code", type=Path, help="positive CSS code or scalar cyclic construction JSON")
    parser.add_argument("--sx", required=True, help="hexadecimal syndrome Hx z")
    parser.add_argument("--sz", required=True, help="hexadecimal syndrome Hz x")
    parser.add_argument("--max-weight", required=True, type=int, help="search radius in each sector")
    parser.add_argument("--bound", choices=("packing", "coverage"), default="packing",
                        help="add integer coverage pruning to the default disjoint-row bound")
    for key, (default, help_text) in _LIMITS.items():
        flags = ["--" + key.replace("_", "-")]
        if key == "max_qubits":
            flags.append("--max-variables")
        parser.add_argument(*flags, type=int, default=default, help=help_text)


def _syndrome(text, width, name):
    if not _HEX.fullmatch(text):
        raise ValueError(f"{name} must be a 0x-prefixed hexadecimal mask")
    digits = text[2:].lstrip("0")
    if len(digits) * 4 > width + 3 or (value := int(digits or "0", 16)).bit_length() > width:
        raise ValueError(f"{name} exceeds its {width} check rows")
    return value


def _verified(decoder, checks, syndrome):
    result = decoder.decode(syndrome)
    if type(result.nodes) is not int or not 0 <= result.nodes <= decoder.max_nodes:
        raise ArithmeticError("invalid sector search work count")
    word = result.error
    if result.success:
        if (type(word) is not int or word < 0 or word.bit_length() > checks.ncols
                or type(result.weight) is not int or word.bit_count() != result.weight
                or result.weight > decoder.max_weight or checks.matvec(word) != syndrome):
            raise ArithmeticError("sector correction failed weight or ordered syndrome verification")
    elif (result.status not in ("weight_limit", "budget_exhausted")
          or word is not None or result.weight is not None):
        raise ArithmeticError("invalid sector refusal")
    return result


def _sector(result):
    return dict(status=result.status, verified=result.success, nodes=result.nodes,
                weight=result.weight, error=hex(result.error) if result.success else None)


def _decode(args):
    limits = {key: getattr(args, key) for key in _LIMITS}
    if min(args.max_weight, *limits.values()) < 0:
        raise ValueError("search radius and resource limits must be nonnegative")
    wire = JSONLimits(max_bytes=args.max_input_bytes, max_integer_bits=4096)
    item, mx, mz, _ = decoder_input(args.code, wire, args, args.max_matrix_bits, args.max_lift_comparison_units)
    sx = _syndrome(args.sx, mx, "sx")
    sz = _syndrome(args.sz, mz, "sz")
    if args.max_weight > item.n:
        raise ValueError("search radius exceeds the code width")
    code = checked_expansion(item, args, args.max_matrix_bits)
    policy = dict(max_weight=args.max_weight, max_nodes=args.max_nodes, max_variables=args.max_qubits,
                  bound=args.bound,
                  max_checks=args.max_checks, max_edges=args.max_edges, max_bits=args.max_bits)
    x_decoder = BranchDecoder(code.hz, **policy)
    z_decoder = BranchDecoder(code.hx, **policy)
    x = _verified(x_decoder, code.hz, sz)
    z = _verified(z_decoder, code.hx, sx)
    success = x.success and z.success
    correction = None
    if success:
        status = "found"
        correction = dict(x=hex(x.error), z=hex(z.error), weight=(x.error | z.error).bit_count())
    else:
        status = "budget_exhausted" if "budget_exhausted" in (x.status, z.status) else "weight_limit"
    return dict(schema=_SCHEMA, source=presentation_fingerprint(code), n=code.n, sx=hex(sx), sz=hex(sz),
                configuration=dict(method=BranchDecoder.name, x=x_decoder.configuration, z=z_decoder.configuration),
                limits=limits, status=status, success=success, x=_sector(x), z=_sector(z), correction=correction,
                logical_success=None)


def run(args):
    try:
        result = _decode(args)
    except (JSONLimitExceeded, BranchDecodingLimitExceeded) as exc:
        result = {"schema": _SCHEMA, "status": "budget_exhausted", "reason": str(exc)}
    except (TypeError, ValueError, OSError, KeyError, OverflowError) as exc:
        result = {"schema": _SCHEMA, "status": "invalid_request", "reason": str(exc)}
    except ArithmeticError as exc:
        result = {"schema": _SCHEMA, "status": "verification_failed", "reason": str(exc)}
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if result["status"] == "found" else 2
