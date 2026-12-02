"""Produce and inspect compact distance certificates for scalar cyclic binomials."""
import json

from qeclang.constructions import records
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, load_json


def register(commands):
    root = commands.add_parser("binomial-distance", help="certify both sector distances from two cyclic binomials")
    sub = root.add_subparsers(dest="binomial_verb", required=True)
    certify = sub.add_parser("certify", help="reduce the period lattice of a finite construction")
    check = sub.add_parser("check", help="verify a certificate against its source construction")
    for command in (certify, check):
        command.add_argument("manifest", help="a qeclang.construction.v1 finite construction")
        command.add_argument("--max-steps", type=int, help="arithmetic work ceiling")
        command.add_argument("--max-integer-bits", type=int, help="arithmetic input width ceiling")
        command.add_argument("--max-input-bytes", type=int, default=1_000_000, help="maximum bytes per JSON input")
    certify.add_argument("--format", choices=("receipt", "certificate", "program"), default="receipt")
    check.add_argument("evidence", help="portable certificate or complete producer result")


def _construction(data, policy):
    # This command only constructs ring seeds. The site bound concerns shape
    # metadata and can exceed the packed and sparse materialization limits.
    maximum = (1 << policy.max_integer_bits) - 1
    admission = records.ConstructionLimits(max_bytes=policy.max_bytes, max_order=maximum,
                                           max_group_size=maximum, max_sites=2*maximum)
    return records.from_dict(data, limits=admission)


def _program(lift, certificate):
    return {"schema": "qeclang.program.v1", "nodes": [
        {"id": "lift", "op": "lift.literal", "inputs": [], "params": {"construction": records.to_dict(lift)}},
        {"id": "metric", "op": "lift.import_binomial_distance", "inputs": ["lift"],
         "params": {"certificate": certificate}},
    ], "outputs": ["metric"]}


def distance_certificate(evidence):
    """Extract the evidence payload and check any duplicated producer claims."""
    if type(evidence) is not dict or "certificate" not in evidence:
        return evidence
    proof = evidence["certificate"]
    if (evidence.get("schema") != "qeclang.binomial_distance_producer.v1"
            or evidence.get("status") != "exact" or type(proof) is not dict
            or type(proof.get("claim")) is not dict):
        raise ValueError("producer result must contain an exact certificate")
    for key in ("source", "n", "k", "rank_x", "rank_z", "d_x", "d_z", "distance"):
        container = proof if key == "source" else proof["claim"]
        if (key not in container or key not in evidence
                or records.canonical_json(evidence[key]) != records.canonical_json(container[key])):
            raise ValueError(f"producer field {key} differs from its certificate")
    return proof


def _check(lift, evidence, limits):
    from .analysis.binomial_distance import check_binomial_distance
    try:
        proof = distance_certificate(evidence)
    except ValueError as error:
        return {"status": "invalid_record", "reason": str(error)}
    return check_binomial_distance(lift, proof, limits=limits)


def run(args):
    from .analysis.binomial_distance import BinomialLimits, certify_binomial_distance
    try:
        limits = BinomialLimits(**{key: getattr(args, key) for key in ("max_steps", "max_integer_bits")
                                   if getattr(args, key) is not None})
        wire = JSONLimits(max_bytes=args.max_input_bytes, max_integer_bits=4096)
        lift = _construction(load_json(args.manifest, limits=wire), wire)
        if args.binomial_verb == "check":
            result = _check(lift, load_json(args.evidence, limits=wire), limits)
            ok = result["status"] == "checked"
        else:
            result = certify_binomial_distance(lift, limits=limits)
            ok = result["status"] == "exact"
            if ok and args.format == "program":
                result = _program(lift, result["certificate"])
            elif ok and args.format == "certificate":
                result = result["certificate"]
    except JSONLimitExceeded as error:
        result, ok = {"status": "budget_exhausted", "reason": str(error)}, False
    except (OSError, ValueError, TypeError, KeyError) as error:
        result, ok = {"status": "invalid_request", "reason": str(error)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
