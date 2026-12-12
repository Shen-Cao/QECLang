"""Replay recorded BP decisions and bounded syndrome searches with separate solvers."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path

from qeclang.decoding import BranchDecoder, CSSBPDecoder
from qeclang.decoding.matched import MatchedDecodingLimitExceeded
from qeclang.decoding.matched_audit import audit_matched_trials


_MAX_LINE = 16_384
_COUNTERS = ("converged", "osd0", "iterations", "found", "weight_limit", "budget_exhausted",
             "replaced", "nodes", "peak_nodes")


def _encode(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode("ascii")


def _read(stream):
    line = stream.readline(_MAX_LINE + 1)
    if not line or len(line) > _MAX_LINE:
        raise ValueError("missing or oversized BP branch trial")
    try:
        row = json.loads(line.decode("ascii"))
        if (type(row) is not dict or row.keys() != {"schema", "trial", "sectors"}
                or row["schema"] != "qeclang.bp_branch_trial.v1" or _encode(row) != line):
            raise ValueError("invalid or noncanonical BP branch trial")
    except RecursionError as exc:
        raise ValueError("excessively nested BP branch trial") from exc
    return line, row


def _decision(baseline, branch, syndrome, counts):
    if baseline.status not in ("converged", "osd0") or baseline.error is None:
        raise ValueError("replay requires a successful BP or OSD0 correction")
    counts[baseline.status] += 1
    counts["iterations"] += baseline.iterations
    chosen = baseline.error
    search = None
    if baseline.status == "osd0":
        candidate = branch.decode(syndrome)
        counts[candidate.status] += 1
        counts["nodes"] += candidate.nodes
        counts["peak_nodes"] = max(counts["peak_nodes"], candidate.nodes)
        search = dict(status=candidate.status, nodes=candidate.nodes, weight=candidate.weight,
                      error=None if candidate.error is None else hex(candidate.error))
        if candidate.status == "found" and candidate.error.bit_count() < chosen.bit_count():
            chosen = candidate.error
            counts["replaced"] += 1
    decision = dict(baseline=baseline.status, iterations=baseline.iterations,
                    search=search, replaced=chosen != baseline.error)
    return decision, hex(chosen)


def _replay(row, baseline, branches, sectors):
    trial = row["trial"]
    local = trial["source"]["syndrome"]
    sx, sz = int(local["sx"], 16), int(local["sz"], 16)
    result = baseline.decode(sx, sz)
    expected, original, refined = {}, {}, {}
    for name, syndrome in (("x", sz), ("z", sx)):
        initial = getattr(result, name)
        expected[name], refined[name] = _decision(initial, branches[name], syndrome, sectors[name])
        original[name] = hex(initial.error)
    if (trial["source"]["validated_correction"] != original
            or trial["target"]["validated_correction"] != refined):
        raise ValueError("recorded correction differs from decoder replay")
    if _encode(row["sectors"]) != _encode(expected):
        raise ValueError("recorded sector decision differs from decoder replay")


def replay(path, code, *, probability, seed, trials, limits, bp_options, branch_options):
    """Check exactly the declared stream and replay every decoder decision.

    The experiment uses a uniform unpinned marginal and invokes bounded
    search only after OSD0. A tie retains the original correction. A
    malformed row, unaccounted byte or divergent decision aborts replay.
    """
    digest = sha256()
    size = 0
    sectors = {name: dict.fromkeys(_COUNTERS, 0) for name in ("x", "z")}

    def rows():
        nonlocal size
        prior = 2 * probability / 3
        if not 0 < float(prior) < 1:
            raise ValueError("replay requires an unpinned positive marginal")
        baseline = CSSBPDecoder(code, prior, prior, **bp_options)
        if baseline.x.max_iterations > limits.max_iterations:
            raise MatchedDecodingLimitExceeded("BP replay exceeds max_iterations")
        branches = {"x": BranchDecoder(code.hz, **branch_options),
                    "z": BranchDecoder(code.hx, **branch_options)}
        with Path(path).open("rb") as stream:
            for _ in range(trials):
                line, row = _read(stream)
                # The caller validates the trial before requesting the next
                # row, including the final request that checks for EOF.
                yield row["trial"]
                _replay(row, baseline, branches, sectors)
                digest.update(line)
                size += len(line)
            if stream.read(1):
                raise ValueError("unexpected trailing bytes after BP branch trials")

    with closing(rows()) as stream:
        audit = audit_matched_trials(code, code, stream, probability=probability,
                                     seed=seed, trials=trials, limits=limits)
    if any(c["converged"] + c["osd0"] != trials for c in sectors.values()):
        raise ValueError("incomplete trial replay")
    return dict(audit=audit, sha256=digest.hexdigest(), bytes=size, sectors=sectors)
