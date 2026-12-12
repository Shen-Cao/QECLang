"""Inspect the simplex product syndrome and its fractional price bound."""
from pathlib import Path

from qeclang.analysis.simplex_gap import (
    classify_simplex_z, inspect_simplex_xor, simplex_gap, simplex_z_word,
)
from qeclang.constructions.simplex_product import simplex_product_shape
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, canonical_json, load_json
from .cyclic_domain import _integer


def register(commands):
    root = commands.add_parser("simplex-gap", help="inspect the simplex–repetition correction gap")
    verbs = root.add_subparsers(dest="simplex_verb", required=True)
    profile = verbs.add_parser("profile", help="compute symbolic parameters and exact rational bounds")
    word = verbs.add_parser("word", help="emit the Z support and X syndrome for one logical class")
    classify = verbs.add_parser("classify", help="verify the syndrome and classify a Z correction")
    mix = verbs.add_parser("mix", help="inspect the parity mixture for an XOR of original X checks")
    for parser in (profile, word, classify, mix):
        parser.add_argument("--m", required=True, help="simplex dimension, at least two")
        parser.add_argument("--length", metavar="B", help="open repetition length (default 2^(m-1))")
    profile.add_argument("--max-integer-bits", default="4096", help="symbolic integer width, from 1 to 4096")
    word.add_argument("--label", default="1", help="m-bit logical label in decimal (default 1)")
    for parser in (word, classify, mix):
        parser.add_argument("--max-sites", default="1000000", help="maximum number of product qubits")
    for parser in (classify, mix):
        parser.add_argument("--max-input-bytes", default="8000000", help="maximum JSON file bytes")
    classify.add_argument("input", type=Path, help="sorted zero-based Z support or a saved word result")
    mix.add_argument("input", type=Path, help="sorted zero-based indices of X rows to combine")


def _classify(data, shape, max_sites):
    if type(data) is list:
        data = {"z": data}
    if type(data) is not dict or "z" not in data or data.keys() - {"z", "sx", "label"}:
        raise ValueError("expected a support list or a Z word with optional sx and label")
    if "sx" in data:
        sx = data["sx"]
        if (type(sx) is not list or len(sx) != shape["seed_rows"]
                or any(type(j) is not int or j != i * shape["length"] for i, j in enumerate(sx))):
            raise ValueError("word sx differs from the designated first-slice syndrome")
    result = classify_simplex_z(shape["m"], data["z"], shape["length"], max_sites=max_sites)
    if "label" in data and (type(data["label"]) is not int or data["label"] != result["label"]):
        raise ValueError("word label differs from the verified logical class")
    return result


def _action(args):
    m = _integer(args.m)
    length = None if args.length is None else _integer(args.length)
    if m < 2 or (length is not None and length < 2):
        raise ValueError("simplex dimension and repetition length must each be at least two")
    if args.simplex_verb == "profile":
        bits = _integer(args.max_integer_bits)
        if not 1 <= bits <= 4096:
            raise ValueError("max_integer_bits must lie in 1..4096")
        try:
            return simplex_gap(m, length, max_integer_bits=bits)
        except ValueError as exc:
            raise JSONLimitExceeded("symbolic parameters exceed max_integer_bits") from exc

    cap = _integer(args.max_sites)
    if not 0 <= cap < 2**63:
        raise ValueError("max_sites must be a nonnegative bounded integer")
    try:
        shape = simplex_product_shape(m, length, max_sites=cap)
    except ValueError as exc:
        raise JSONLimitExceeded("simplex product exceeds max_sites") from exc
    if args.simplex_verb == "word":
        return simplex_z_word(m, _integer(args.label), length, max_sites=cap)

    wire = JSONLimits(max_bytes=_integer(args.max_input_bytes), max_integer_bits=4096,
                      max_payload_items=2*shape["n_qubits"] + 8)
    data = load_json(args.input, limits=wire)
    if args.simplex_verb == "classify":
        return _classify(data, shape, cap)
    return inspect_simplex_xor(m, data, length, max_sites=cap)


def run(args):
    try:
        result, status = _action(args), 0
    except JSONLimitExceeded as exc:
        result, status = {"status": "budget_exhausted", "reason": str(exc)}, 2
    except (ValueError, TypeError, OSError, OverflowError) as exc:
        result, status = {"status": "invalid_request", "reason": str(exc)}, 2
    print(canonical_json(result))
    return status
