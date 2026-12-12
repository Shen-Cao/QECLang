"""Inspect simplex product bounds, corrections and logical posteriors."""
from pathlib import Path

from qeclang.analysis.posterior_crossing import analyze_crossing
from qeclang.analysis.posterior_envelope import analyze_envelope
from qeclang.analysis.simplex_gap import (
    classify_simplex_z, inspect_simplex_xor, simplex_gap, simplex_z_word,
)
from qeclang.constructions.simplex_product import simplex_product_shape
from qeclang.decoding.simplex import (
    admit_posterior, admit_spectra, admit_trellis, decode_simplex, decode_simplex_posterior,
    decode_simplex_seed, simplex_spectra,
)
from qeclang.decoding.walsh import WalshLimitExceeded, admit_walsh
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, canonical_json, load_json
from .cyclic_domain import _integer


def register(commands):
    root = commands.add_parser("simplex-gap", help="inspect the simplex–repetition correction gap")
    verbs = root.add_subparsers(dest="simplex_verb", required=True)
    profile = verbs.add_parser("profile", help="compute symbolic parameters and exact rational bounds")
    word = verbs.add_parser("word", help="emit the Z support and X syndrome for one logical class")
    classify = verbs.add_parser("classify", help="verify the syndrome and classify a Z correction")
    mix = verbs.add_parser("mix", help="inspect the parity mixture for an XOR of original X checks")
    decode = verbs.add_parser("decode", help="bound or solve minimum Z weight at an arbitrary X syndrome")
    posterior = verbs.add_parser(
        "posterior", help="compute exact logical class masses for independent Z errors",
        description="Condition on the observed X syndrome under IID Z-only noise with probability A/D.",
    )
    seed = verbs.add_parser("seed", help="solve a simplex seed syndrome exactly by integer Walsh transform")
    spectrum = verbs.add_parser(
        "spectrum", help="count Z errors by logical class and weight",
        description="Count Z errors that match the observed X syndrome by logical class and weight.",
    )
    crossover = verbs.add_parser(
        "crossover", help="certify changes in the most probable logical class",
        description="Compare conditional logical class masses for IID Z noise over 0 < p < 1/2.",
    )
    envelope = verbs.add_parser(
        "envelope", help="certify the most probable logical classes across the full noise range",
        description="Compare conditional logical class masses for IID Z noise over 0 <= p <= 1.",
    )
    syndromes = (decode, posterior, spectrum, crossover, envelope)
    for parser in (profile, word, classify, mix, *syndromes, seed):
        parser.add_argument("--m", required=True, help="simplex dimension, at least two")
        if parser is not seed:
            parser.add_argument("--length", metavar="B", help="open repetition length (default 2^(m-1))")
    profile.add_argument("--max-integer-bits", default="4096", help="symbolic integer width, from 1 to 4096")
    word.add_argument("--label", default="1", help="m-bit logical label in decimal (default 1)")
    for parser in (word, classify, mix, *syndromes):
        parser.add_argument("--max-sites", default="1000000", help="maximum number of product qubits")
    seed.add_argument("--max-sites", default="1000000", help="maximum number of seed columns")
    seed.add_argument("--max-states", default="1000000", help="maximum labels per transform")
    seed.add_argument("--max-work", default="20000000", help="maximum Walsh transform work")
    decode.add_argument("--method", choices=("projection", "trellis", "auto"), default="projection",
                        help="auto tries the exact chain trellis when projection leaves counts open")
    decode.add_argument("--max-states", default="1000000", help="maximum Walsh labels or trellis states")
    decode.add_argument("--max-work", default="100000000", help="cumulative transform and trellis work")
    decode.add_argument("--max-bits", default="64000000", help="trellis payload bit allowance")
    decode.add_argument("--max-count-bits", default="4096", help="trellis count width in bits (at most 4096)")
    posterior.add_argument("--numerator", metavar="A", required=True, help="integer from 0 through D")
    posterior.add_argument("--denominator", metavar="D", required=True, help="positive integer below 2^63")
    for parser in (posterior, spectrum, crossover, envelope):
        parser.add_argument("--max-states", default="1000000", help="maximum joint edge and label states")
        work = "combined spectrum and analysis work" if parser in (crossover, envelope) else "maximum trellis work"
        parser.add_argument("--max-work", default="100000000", help=work)
        parser.add_argument("--max-bits", default="128000000", help="integer payload bit allowance")
    posterior.add_argument("--max-mass-bits", default="4096",
                           help="width of masses and counts in bits (up to 4096)")
    for parser in (spectrum, crossover, envelope):
        parser.add_argument("--max-degree", default="512", help="maximum spectrum degree (up to 4096)")
    for parser in (crossover, envelope):
        parser.add_argument("--precision", default="64", help="crossing precision in bits (1 to 256, default 64)")
    envelope.add_argument("--max-pairs", default="4096",
                          help="maximum surviving pairs across both halves combined (default 4096)")
    for parser in (classify, mix, *syndromes, seed):
        parser.add_argument("--max-input-bytes", default="8000000", help="maximum JSON file bytes")
    classify.add_argument("input", type=Path, help="sorted zero-based Z support or a saved word result")
    mix.add_argument("input", type=Path, help="sorted zero-based indices of X rows to combine")
    for parser in syndromes:
        parser.add_argument("input", type=Path, help="sorted violated X row indices or an object with only sx")
    seed.add_argument("input", type=Path, help="sorted zero-based indices of violated simplex seed checks")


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


def _load_input(args, sites):
    wire = JSONLimits(max_bytes=_integer(args.max_input_bytes), max_integer_bits=4096,
                      max_payload_items=2*sites + 8)
    data = load_json(args.input, limits=wire)
    if args.simplex_verb in ("decode", "posterior", "spectrum", "crossover", "envelope") and type(data) is dict:
        if data.keys() != {"sx"}:
            raise ValueError("expected a syndrome list or an object containing only sx")
        return data["sx"]
    return data


def _posterior(args, m, length, cap):
    options = dict(max_sites=cap, max_states=_integer(args.max_states), max_work=_integer(args.max_work),
                   max_bits=_integer(args.max_bits))
    if args.simplex_verb == "posterior":
        options.update(numerator=_integer(args.numerator), denominator=_integer(args.denominator),
                       max_mass_bits=_integer(args.max_mass_bits))
        policy = admit_posterior(m, length, **options)
        data = _load_input(args, policy["shape"]["n_qubits"])
        return decode_simplex_posterior(m, data, length, **options)

    precision = _integer(args.precision) if args.simplex_verb in ("crossover", "envelope") else None
    if precision is not None and not 1 <= precision <= 256:
        raise ValueError("precision must lie in 1..256")
    max_pairs = _integer(args.max_pairs) if args.simplex_verb == "envelope" else None
    if max_pairs is not None and not 0 <= max_pairs < 2**63:
        raise ValueError("max_pairs must be a bounded nonnegative integer")
    options.update(max_degree=_integer(args.max_degree))
    policy = admit_spectra(m, length, **options)
    data = _load_input(args, policy["shape"]["n_qubits"])
    record = simplex_spectra(m, data, length, **options)
    if precision is None:
        return record

    analysis = dict(precision=precision, max_bits=options["max_bits"],
                    max_work=options["max_work"] - record["work"])
    if max_pairs is not None:
        result = analyze_envelope(record["spectra"], max_pairs=max_pairs, **analysis)
    else:
        result = analyze_crossing(record["spectra"], **analysis)
    return dict(result, m=m, length=record["length"], n=record["n"], syndrome=record["syndrome"],
                spectrum_work=record["work"])


def _decode(args, m, cap, shape=None):
    if shape is None:
        if m >= (cap+1).bit_length():
            raise JSONLimitExceeded("simplex seed exceeds max_sites")
        n = sites = (1 << m)-1
    else:
        n, sites = shape["n"], shape["n_qubits"]
    states, work = _integer(args.max_states), _integer(args.max_work)
    limits = dict(max_sites=cap, max_states=states, max_work=work)
    if shape is not None:
        bits, count_bits = _integer(args.max_bits), _integer(args.max_count_bits)
        if not 0 <= bits < 2**63 or not 0 <= count_bits <= 4096:
            raise ValueError("expected nonnegative trellis limits with count width at most 4096")
        limits.update(max_bits=bits, max_count_bits=count_bits)
    if shape is not None and args.method == "trellis":
        admit_trellis(m, shape["length"], **limits)
    else:
        admit_walsh(n, m, max_variables=cap, max_states=states, max_work=work)
    data = _load_input(args, sites)
    if shape is None:
        return decode_simplex_seed(m, data, **limits)
    return decode_simplex(m, data, shape["length"], method=args.method, **limits)


def _action(args):
    m = _integer(args.m)
    length = None if getattr(args, "length", None) is None else _integer(args.length)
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
    if args.simplex_verb == "seed":
        return _decode(args, m, cap)
    if args.simplex_verb in ("posterior", "spectrum", "crossover", "envelope"):
        return _posterior(args, m, length, cap)
    try:
        shape = simplex_product_shape(m, length, max_sites=cap)
    except ValueError as exc:
        raise JSONLimitExceeded("simplex product exceeds max_sites") from exc
    if args.simplex_verb == "decode":
        return _decode(args, m, cap, shape)
    if args.simplex_verb == "word":
        return simplex_z_word(m, _integer(args.label), length, max_sites=cap)

    data = _load_input(args, shape["n_qubits"])
    if args.simplex_verb == "classify":
        return _classify(data, shape, cap)
    return inspect_simplex_xor(m, data, length, max_sites=cap)


def run(args):
    try:
        result, status = _action(args), 0
    except (JSONLimitExceeded, WalshLimitExceeded) as exc:
        result, status = {"status": "budget_exhausted", "reason": str(exc)}, 2
    except (ValueError, TypeError, OSError, OverflowError) as exc:
        result, status = {"status": "invalid_request", "reason": str(exc)}, 2
    print(canonical_json(result))
    return status
