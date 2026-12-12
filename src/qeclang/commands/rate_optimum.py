"""Combine independently verified distance bounds across screened cyclic domains."""
from dataclasses import replace
from pathlib import Path

from qeclang.workflow.json_input import JSONLimitExceeded, loads_json


VERBS = ("combine", "inspect-optimum")
_CAPS = {
    "max_evidence": "maximum number of submitted domain proofs",
    "max_evaluations": "representative evaluation allowance",
    "max_members": "maximum covered members",
    "max_groups": "maximum affine groups",
    "max_affine_steps": "affine action work allowance",
    "max_rank_steps": "index verification work allowance",
    "max_exclusion_verify_steps": "physical and symbolic exclusion verification allowance",
    "max_axis": "maximum physical matrix axis",
    "max_matrix_bits": "maximum packed matrix and validation bits",
    "max_census_steps": "arithmetic work allowance for verifying the rate census",
    "max_input_bytes": "maximum bytes per JSON input",
    "max_total_input_bytes": "maximum bytes across input files and limit for the entire proof",
}


def register(verbs):
    combine = verbs.add_parser("combine", help="combine a rate screen with saved domain proofs",
                               description="Use checked evidence on anchored minimal divisor domains. "
                                           "Any domain in a verified unit group can represent that group.")
    inspect = verbs.add_parser("inspect-optimum", help="recheck a self-contained rate optimum proof")
    for parser in (combine, inspect):
        parser.add_argument("spec", type=Path, help="qeclang.cyclic_rate_spec.v1 specification")
        for name, description in _CAPS.items():
            parser.add_argument("--" + name.replace("_", "-"), help=description)
    combine.add_argument("screen", type=Path, help="saved cyclic-rate screen")
    combine.add_argument("evidence", type=Path, nargs="*", help="coverage receipts or bare domain optimum proofs")
    inspect.add_argument("proof", type=Path, help="saved cyclic-rate combine result")
    inspect.add_argument("--target", metavar="D", help="require this distance target")


def _reader(wire, per_file, total):
    """Charge actual bytes, including whitespace, before parsing each bounded input."""
    if not 0 <= total < 2**63 - 1 or not 0 <= per_file < 2**63 - 1:
        raise ValueError("input byte limits must be nonnegative bounded integers")
    policy = replace(wire, max_bytes=per_file)

    def read(path):
        nonlocal total
        available = min(per_file, total)
        with path.open("rb") as stream:
            data = stream.read(available + 1)
        if len(data) > available:
            raise JSONLimitExceeded("rate proof files exceed the per-file or aggregate byte limit")
        total -= len(data)
        return loads_json(data, limits=policy)

    return read


def _limits(base, options):
    """Preserve the aggregate reader defaults for every unspecified allowance."""
    screen = base.screen
    coverage = base.coverage
    if "max_census_steps" in options:
        screen = replace(screen, rate=replace(screen.rate, max_steps=options["max_census_steps"]))
    affine = coverage.cover.affine
    if "max_affine_steps" in options:
        affine = replace(affine, max_steps=options["max_affine_steps"])
    cover = replace(coverage.cover, affine=affine,
                    **{k: options[k] for k in ("max_members", "max_groups", "max_rank_steps") if k in options})
    reader = coverage.inspection
    artifacts = replace(reader.artifacts, **{k: options[k] for k in ("max_axis", "max_matrix_bits") if k in options})
    steps = options.get("max_exclusion_verify_steps", reader.max_exclusion_verify_steps)
    reader = replace(reader, artifacts=artifacts, max_exclusion_verify_steps=steps)
    coverage = replace(coverage, cover=cover, inspection=reader,
                       max_evaluations=options.get("max_evaluations", coverage.max_evaluations))
    wire = replace(base.wire, max_bytes=options.get("max_total_input_bytes", base.wire.max_bytes))
    return replace(base, screen=screen, coverage=coverage, wire=wire,
                   max_evidence=options.get("max_evidence", base.max_evidence))


def run(args, integer):
    from qeclang.constructions.cyclic_rate import CyclicRateSpec
    from qeclang.experiments.rate_optimum import RateOptimumLimits, certify_rate_optimum, check_rate_optimum

    options = {name: integer(getattr(args, name)) for name in _CAPS if getattr(args, name) is not None}
    limits = _limits(RateOptimumLimits(), options)
    total = limits.wire.max_bytes
    read = _reader(limits.wire, options.get("max_input_bytes", total), total)
    if args.rate_verb == "combine" and len(args.evidence) > limits.max_evidence:
        raise JSONLimitExceeded("too many domain proofs for max_evidence")
    spec = CyclicRateSpec.from_dict(read(args.spec))
    if args.rate_verb == "combine":
        screen = read(args.screen)
        result = certify_rate_optimum(spec, screen, [read(path) for path in args.evidence], limits=limits)
        return result, result["status"] in ("optimal", "empty")
    target = integer(args.target) if args.target is not None else None
    if target is not None and not 1 <= target < 2**63:
        raise ValueError("target distance must be a positive bounded integer")
    result = check_rate_optimum(spec, read(args.proof), target=target, limits=limits)
    return result, result["status"] == "checked"
