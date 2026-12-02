"""Exact polynomial charts, residual classes and witnesses for scalar cyclic lifts."""
import json

from .cli_structured import construction_input, native_witness_program
from .constructions.records import canonical_json
from .workflow.json_input import JSONLimitExceeded, JSONLimits, load_json


def register(commands):
    root = commands.add_parser("cyclic-quotient", help="compute logical coordinates for arbitrary scalar cyclic seeds")
    sub = root.add_subparsers(dest="quotient_verb", required=True)
    certify = sub.add_parser("certify", help="construct the two polynomial quotient charts")
    check = sub.add_parser("check", help="verify a source-bound chart certificate")
    classify = sub.add_parser("classify", help="compute raw syndromes and closed residual coordinates")
    residual = sub.add_parser("inspect-residual", help="verify syndromes and physical boundary reconstructions")
    synth = sub.add_parser("synthesize", help="realize a pair of quotient coordinates on the physical qubits")
    logical = sub.add_parser("inspect-logical", help="check a synthesized operator and its odd-pairing partner")
    native = sub.add_parser("native", help="export a synthesized logical to the native CSS witness format")
    minimum = sub.add_parser("minimize", help="minimize the physical weight in a specified quotient class")
    replay = sub.add_parser("inspect-minimum", help="check the attained weight and any exact class minimum")
    realize = sub.add_parser("materialize", help="emit a physical primary and dual for an attained weight")
    for parser in (certify, check, classify, residual, synth, logical, native, minimum, replay, realize):
        parser.add_argument("manifest", help="finite scalar cyclic construction")
        parser.add_argument("--max-input-bytes", type=int, default=8_000_000, help="maximum bytes per JSON file")
        for name in ("max-order", "max-terms", "max-steps", "max-input-sites", "max-output-sites"):
            parser.add_argument("--" + name, type=int)
    certify.add_argument("--format", choices=("receipt", "certificate"), default="receipt")
    for parser in (check, classify, synth, minimum):
        parser.add_argument("chart", help="bare chart certificate or producer receipt")
    for parser in (logical, residual, native, replay, realize):
        parser.add_argument("receipt")
    classify.add_argument("error", help="qeclang.sparse_pauli.v1")
    classify.add_argument("--correction", help="optional sparse Pauli correction")
    for parser in (synth, minimum):
        parser.add_argument("--sector", required=True, choices=("x", "z"))
        parser.add_argument("--coordinates", required=True, nargs=2, metavar=("P", "Q"),
                            help="two canonical hexadecimal GF(2) polynomial words")
    for parser in (minimum, replay):
        for name in ("max-span", "max-states", "max-metric-entries", "max-transitions",
                     "max-state-visits", "max-traceback-entries"):
            parser.add_argument("--" + name, type=int)
    native.add_argument("--format", choices=("receipt", "certificate", "program"), default="receipt")
    for name in ("max-axis", "max-matrix-bits", "max-word-bits", "max-lift-comparison-units"):
        native.add_argument("--" + name, type=int)


def _options(args, names):
    return {n: getattr(args, n) for n in names if getattr(args, n) is not None}


def _chart(record):
    if type(record) is not dict or "certificate" not in record:
        return record
    proof = record["certificate"]
    if (record.get("schema") != "qeclang.cyclic_quotient_production.v1" or record.get("status") != "certified"
            or type(proof) is not dict or type(proof.get("claim")) is not dict
            or record.get("source") != proof.get("source")):
        raise ValueError("expected a certified quotient chart")
    for key in ("n", "k", "rank_x", "rank_z"):
        if (key not in record or key not in proof["claim"]
                or canonical_json(record[key]) != canonical_json(proof["claim"][key])):
            raise ValueError(f"chart receipt {key} differs from its certificate")
    return proof


def _trellis_action(args, lift, quotient, read):
    from .analysis.cyclic_quotient.trellis import CosetTrellisLimits, minimize_cyclic_coset
    if args.quotient_verb == "materialize":
        from .analysis.cyclic_quotient.trellis.materialize import materialize_cyclic_coset
        row = materialize_cyclic_coset(lift, read(args.receipt), limits=CosetTrellisLimits(quotient=quotient))
        return row, row["status"] in ("logical", "zero_class")
    names = ("max_span", "max_states", "max_metric_entries", "max_transitions", "max_state_visits",
             "max_traceback_entries")
    limits = CosetTrellisLimits(quotient=quotient, **_options(args, names))
    if args.quotient_verb == "inspect-minimum":
        from .analysis.cyclic_quotient.trellis.check import check_cyclic_coset_minimum
        row = check_cyclic_coset_minimum(lift, read(args.receipt), limits=limits)
        return row, row["status"] == "checked"
    data = read(args.chart)
    try:
        chart = _chart(data)
    except ValueError as error:
        return {"status": "invalid_record", "reason": str(error)}, False
    row = minimize_cyclic_coset(lift, chart, sector=args.sector, coordinates=args.coordinates, limits=limits)
    return row, row["status"] == "exact"


def _action(args, lift, limits, read):
    from .analysis.cyclic_quotient import certify_cyclic_quotient, check_cyclic_quotient, synthesize_cyclic_logical
    from .analysis.cyclic_quotient.logical_check import check_cyclic_logical
    from .analysis.cyclic_quotient.native import to_native_cyclic_witness
    from .analysis.cyclic_quotient.residual import check_cyclic_residual, classify_cyclic_residual
    verb = args.quotient_verb
    if verb in ("minimize", "inspect-minimum", "materialize"):
        return _trellis_action(args, lift, limits, read)
    if verb == "certify":
        row = certify_cyclic_quotient(lift, limits=limits)
        ok = row["status"] == "certified"
        return (row["certificate"] if ok and args.format == "certificate" else row), ok
    if verb in ("check", "classify", "synthesize"):
        data = read(args.chart)
        try:
            chart = _chart(data)
        except ValueError as error:
            return {"status": "invalid_record", "reason": str(error)}, False
        if verb == "check":
            row = check_cyclic_quotient(lift, chart, limits=limits)
        elif verb == "classify":
            correction = read(args.correction) if args.correction else None
            row = classify_cyclic_residual(lift, chart, read(args.error), correction=correction, limits=limits)
        else:
            row = synthesize_cyclic_logical(lift, chart, sector=args.sector, coordinates=args.coordinates, limits=limits)
            return row, row["status"] in ("logical", "zero_class")
        return row, row["status"] == "checked"
    data = read(args.receipt)
    if verb == "inspect-residual":
        row = check_cyclic_residual(lift, data, limits=limits)
    elif verb == "inspect-logical":
        row = check_cyclic_logical(lift, data, limits=limits)
    else:
        row = to_native_cyclic_witness(lift, data, limits=limits, **_options(
            args, ("max_axis", "max_matrix_bits", "max_word_bits", "max_lift_comparison_units")))
        if row["status"] == "checked":
            if args.format == "certificate":
                return row["certificate"], True
            if args.format == "program":
                return native_witness_program(lift, row["certificate"]), True
    return row, row["status"] == "checked"


def run(args):
    from .analysis.cyclic_quotient import CyclicQuotientLimits
    try:
        limits = CyclicQuotientLimits(**_options(args, ("max_order", "max_terms", "max_steps",
                                                        "max_input_sites", "max_output_sites")))
        wire = JSONLimits(max_bytes=args.max_input_bytes, max_integer_bits=4096, max_string_length=args.max_input_bytes)

        def read(path):
            return load_json(path, limits=wire)

        lift = construction_input(read(args.manifest), wire)
        result, ok = _action(args, lift, limits, read)
    except JSONLimitExceeded as error:
        result, ok = {"status": "budget_exhausted", "reason": str(error)}, False
    except (ValueError, TypeError, KeyError, OSError) as error:
        result, ok = {"status": "invalid_request", "reason": str(error)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
