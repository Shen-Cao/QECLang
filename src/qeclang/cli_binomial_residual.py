"""Classify sparse residuals and verify saved outcomes on binomial CSS tori."""
import json

from .cli_binomial import distance_certificate
from .cli_structured import construction_input
from .workflow.json_input import JSONLimitExceeded, JSONLimits, load_json


def register(commands):
    command = commands.add_parser("binomial-residual", help="classify a sparse Pauli residual on a binomial torus")
    sub = command.add_subparsers(dest="residual_verb", required=True)
    classify = sub.add_parser("classify", help="compute physical syndromes and closed logical classes")
    check = sub.add_parser("check", help="independently verify a saved classification")
    batch = sub.add_parser("batch", help="reuse checked geometry across an ordered workload")
    audit = sub.add_parser("inspect-batch", help="check the recorded prefix against the expected workload")
    for parser in (classify, check, batch, audit):
        parser.add_argument("manifest")
        parser.add_argument("--max-input-bytes", type=int, default=8_000_000, help="maximum bytes per input file")
        for name in ("max-integer-bits", "max-factors", "max-steps", "max-input-sites", "max-coordinate-steps"):
            parser.add_argument("--" + name, type=int)
    classify.add_argument("distance", help="binomial distance certificate or producer receipt")
    classify.add_argument("error", help="qeclang.sparse_pauli.v1 error or residual")
    classify.add_argument("--correction", help="optional qeclang.sparse_pauli.v1 correction")
    check.add_argument("receipt")
    batch.add_argument("distance", help="binomial distance certificate or producer receipt")
    for parser in (batch, audit):
        parser.add_argument("workload", help="qeclang.binomial_residual_workload.v1 ordered jobs")
        parser.add_argument("--max-declared-jobs", type=int, help="admission ceiling on full manifest job count")
        parser.add_argument("--max-declared-sites", type=int, help="admission ceiling on full manifest site entries")
        parser.add_argument("--max-cases", type=int, help="processing ceiling on case attempts")
    audit.add_argument("receipt")
    audit.add_argument("--allow-prefix", action="store_true", help="accept an explicitly stopped and verified prefix")


def _batch(args, wire, lift, analysis):
    from .analysis.binomial_residual.batch import ResidualBatchLimits, run_residual_batch
    from .analysis.binomial_residual.batch_check import check_residual_batch
    names = ("max_declared_jobs", "max_declared_sites", "max_cases")
    limits = ResidualBatchLimits(analysis=analysis, **{n: getattr(args, n) for n in names if getattr(args, n) is not None})
    jobs = load_json(args.workload, limits=wire)
    if args.residual_verb == "batch":
        cert = distance_certificate(load_json(args.distance, limits=wire))
        result = run_residual_batch(lift, cert, jobs, limits=limits)
        return result, result["status"] == "complete"
    receipt = load_json(args.receipt, limits=wire)
    result = check_residual_batch(lift, jobs, receipt, limits=limits, allow_prefix=args.allow_prefix)
    return result, result["status"] in ("checked", "checked_prefix")


def run(args):
    from .analysis.binomial_residual import BinomialResidualLimits, classify_binomial_residual
    from .analysis.binomial_residual.check import check_binomial_residual
    try:
        names = ("max_integer_bits", "max_factors", "max_steps", "max_input_sites", "max_coordinate_steps")
        limits = BinomialResidualLimits(**{n: getattr(args, n) for n in names if getattr(args, n) is not None})
        wire = JSONLimits(max_bytes=args.max_input_bytes, max_integer_bits=4096)
        lift = construction_input(load_json(args.manifest, limits=wire), wire, max_factors=limits.max_factors)
        if args.residual_verb in ("batch", "inspect-batch"):
            result, ok = _batch(args, wire, lift, limits)
        elif args.residual_verb == "check":
            result = check_binomial_residual(lift, load_json(args.receipt, limits=wire), limits=limits)
            ok = result["status"] == "checked"
        else:
            certificate = distance_certificate(load_json(args.distance, limits=wire))
            error = load_json(args.error, limits=wire)
            correction = load_json(args.correction, limits=wire) if args.correction is not None else None
            result = classify_binomial_residual(lift, certificate, error, correction=correction, limits=limits)
            ok = result["status"] == "checked"
    except JSONLimitExceeded as error:
        result, ok = {"status": "budget_exhausted", "reason": str(error)}, False
    except (ValueError, TypeError, OSError, KeyError) as error:
        result, ok = {"status": "invalid_request", "reason": str(error)}, False
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0 if ok else 2
