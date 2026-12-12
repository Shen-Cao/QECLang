"""Record both decoder policies and every decision to replace or keep a sector."""
from hashlib import sha256
import json
from time import process_time_ns

from qeclang.decoding import CSSBPBranchDecoder, CSSBPDecoder
from qeclang.decoding.matched import simulate_matched_css_memory


class _Measured:
    """Count CPU time inside each decoder, excluding transcript construction."""

    def __init__(self, policy, code, probability, options):
        prior = 2*probability/3
        start = process_time_ns()
        self.decoder = policy(code, prior, prior, **options)
        self.cost = dict(init_cpu_ns=process_time_ns()-start, decode_cpu_ns=0, calls=0)
        self.name, self.code = self.decoder.name, code
        self.configuration = self.decoder.configuration
        self.last = None

    def decode(self, sx, sz):
        start = process_time_ns()
        self.last = self.decoder.decode(sx, sz)
        self.cost["decode_cpu_ns"] += process_time_ns()-start
        self.cost["calls"] += 1
        return self.last


def _sector(original, refined):
    if original != refined.baseline or not original.success or not refined.success:
        raise ArithmeticError("the two complete BP/OSD0 decisions must agree")
    branch = refined.search
    search = None if branch is None else {
        "status": branch.status, "nodes": branch.nodes, "weight": branch.weight,
        "error": hex(branch.error) if branch.success else None}
    return {"baseline": original.status, "iterations": original.iterations,
            "search": search, "replaced": refined.replaced}


def produce(path, code, *, probability, trials, seed, confidence, limits, bp_options, branch_options):
    """Run two separate decoders on each trial and compare their original decisions."""
    original = _Measured(CSSBPDecoder, code, probability, bp_options)
    refined = _Measured(CSSBPBranchDecoder, code, probability, {**bp_options, **branch_options})
    digest = sha256()

    def observe(trial):
        if any(arm.cost["calls"] != trial["trial_index"]+1 for arm in (original, refined)):
            raise ArithmeticError("expected one fresh decoder call per arm")
        sectors = {s: _sector(getattr(original.last, s), getattr(refined.last, s)) for s in ("x", "z")}
        row = {"schema": "qeclang.bp_branch_trial.v1", "trial": trial, "sectors": sectors}
        line = (json.dumps(row, allow_nan=False, sort_keys=True, separators=(",", ":"))+"\n").encode("ascii")
        if len(line) > 16384:
            raise ValueError("oversized decoder trial")
        stream.write(line)
        digest.update(line)

    with path.open("xb") as stream:
        result = simulate_matched_css_memory(
            code, code, probability, trials=trials, seed=seed, iterations=bp_options["max_iterations"],
            confidence=confidence, limits=limits, source_decoder=original, target_decoder=refined,
            observe=observe)
        size = stream.tell()
    if any(arm.cost["calls"] != trials for arm in (original, refined)):
        raise ArithmeticError("decoder calls differ from the fixed trial count")
    return {"result": result, "sha256": digest.hexdigest(), "bytes": size,
            "cost": {"original": original.cost, "refined": refined.cost}}
