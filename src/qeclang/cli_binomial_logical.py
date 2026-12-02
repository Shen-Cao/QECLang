"""CLI for physical, sparse logical operators from cyclic period certificates."""
import json

from .cli_binomial import _construction, distance_certificate
from .constructions.records import to_dict
from .workflow.json_input import JSONLimitExceeded, JSONLimits, load_json


def register(commands):
    command = commands.add_parser("binomial-logical", help="construct and check physical logicals on binomial lifts")
    sub = command.add_subparsers(dest="logical_verb", required=True)
    produce = sub.add_parser("produce", help="walk a shortest period in one connected component")
    check = sub.add_parser("check", help="check the original physical supports and their winding")
    native = sub.add_parser("native", help="export a paired sparse proof as a packed CSS logical certificate")
    for parser in (produce, check, native):
        parser.add_argument("manifest")
        parser.add_argument("evidence", help="input distance certificate" if parser is produce
                            else "input sparse logical certificate")
        parser.add_argument("--max-input-bytes", type=int, default=8_000_000, help="maximum bytes per input file")
        for name in ("max-integer-bits", "max-steps", "max-path-steps", "max-support-indices",
                     "max-factors", "max-coordinate-steps"):
            parser.add_argument("--" + name, type=int)
    produce.add_argument("--sector", choices=("x", "z"), required=True)
    produce.add_argument("--component", type=int, default=0, help="zero-based connected-component index")
    produce.add_argument("--format", choices=("receipt", "certificate"), default="receipt")
    native.add_argument("--format", choices=("receipt", "certificate", "program"), default="receipt")
    for name in ("max-axis", "max-matrix-bits", "max-word-bits", "max-lift-comparison-units"):
        native.add_argument("--" + name, type=int)


def _options(args, names):
    return {key: getattr(args, key) for key in names if getattr(args, key) is not None}


def _logical_certificate(record):
    if type(record) is not dict or "certificate" not in record:
        return record
    proof = record["certificate"]
    if (record.get("schema") != "qeclang.binomial_logical_producer.v1" or type(proof) is not dict
            or "dual" not in proof or proof.get("source") != record.get("source")
            or record.get("status") != ("operator_only" if proof["dual"] is None else "paired")):
        raise ValueError("producer result does not contain a matching physical logical certificate")
    return proof


def _witness_program(lift, certificate):
    return {"schema": "qeclang.program.v1", "nodes": [
        {"id": "lift", "op": "lift.literal", "inputs": [], "params": {"construction": to_dict(lift)}},
        {"id": "code", "op": "lift.css", "inputs": ["lift"], "params": {}},
        {"id": "logical", "op": "css.import_witness", "inputs": ["code"], "params": {"certificate": certificate}},
        {"id": "bound", "op": "css.witness_distance", "inputs": ["code", "logical"], "params": {}},
    ], "outputs": ["bound"]}


def run(args):
    from .analysis.binomial_logicals import BinomialLogicalLimits, certify_binomial_logical
    from .analysis.binomial_logical_check import check_binomial_logical, to_native_binomial_witness
    try:
        wire = JSONLimits(max_bytes=args.max_input_bytes, max_integer_bits=4096)
        limits = BinomialLogicalLimits(**_options(args, ("max_integer_bits", "max_steps", "max_path_steps",
                                                         "max_support_indices", "max_factors", "max_coordinate_steps")))
        lift = _construction(load_json(args.manifest, limits=wire), wire, max_factors=limits.max_factors)
        record = load_json(args.evidence, limits=wire)
        try:
            record = distance_certificate(record) if args.logical_verb == "produce" else _logical_certificate(record)
        except ValueError as error:
            print(json.dumps({"status": "invalid_record", "reason": str(error)}))
            return 2
        if args.logical_verb == "produce":
            result = certify_binomial_logical(lift, record, sector=args.sector, component=args.component,
                                              limits=limits)
            ok = result["status"] in ("paired", "operator_only")
            if ok and args.format == "certificate":
                result = result["certificate"]
        elif args.logical_verb == "native":
            result = to_native_binomial_witness(lift, record, limits=limits, **_options(
                args, ("max_axis", "max_matrix_bits", "max_word_bits", "max_lift_comparison_units")))
            ok = result["status"] == "checked"
            if ok and args.format == "program":
                result = _witness_program(lift, result["certificate"])
            elif ok and args.format == "certificate":
                result = result["certificate"]
        else:
            result = check_binomial_logical(lift, record, limits=limits)
            ok = result["status"] == "checked"
    except JSONLimitExceeded as error:
        result, ok = {"status": "budget_exhausted", "reason": str(error)}, False
    except (ValueError, TypeError, OSError, KeyError) as error:
        result, ok = {"status": "invalid_request", "reason": str(error)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
