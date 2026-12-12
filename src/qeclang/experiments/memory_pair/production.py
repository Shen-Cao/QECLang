"""Produce paired observations with complete independent logical frames."""
from qeclang.decoding import CSSBPBranchDecoder, CSSBPDecoder
from qeclang.decoding.matched import simulate_matched_css_memory
from .trace import SECTORS, Trace


def _sector(decision, refined):
    original = decision.baseline if refined else decision
    candidate = decision.search if refined else None
    return {"bp_status": original.status, "iterations": original.iterations,
            "bp_error": None if original.error is None else hex(original.error),
            "replaced": refined and decision.replaced,
            "search": None if candidate is None else {
                "status": candidate.status, "nodes": candidate.nodes,
                "error": None if candidate.error is None else hex(candidate.error),
                "weight": candidate.weight}}


class _Arm:
    def __init__(self, code, request, arm, limits):
        prior = 2*(request["probability_ppm"]/1_000_000)/3
        branch = request[arm]
        self.refined = branch is not None
        policy = CSSBPBranchDecoder if self.refined else CSSBPDecoder
        options = {} if branch is None else {**branch, "max_bits": limits.max_branch_bits}
        self.decoder = policy(code, prior, prior, max_iterations=request["iterations"],
                              max_osd_bits=request["osd_bits"], fallback="osd0",
                              max_variables=limits.max_qubits, max_checks=limits.max_checks,
                              max_edges=limits.max_edges, **options)
        self.code, self.name = code, self.decoder.name
        self.configuration = self.decoder.configuration
        self.last = None
        self.calls = 0

    def decode(self, sx, sz):
        result = self.decoder.decode(sx, sz)
        self.calls += 1
        self.last = {s: _sector(getattr(result, s), self.refined) for s in SECTORS}
        return result


def observe(source, target, request, limits):
    left = _Arm(source, request, "source", limits)
    right = _Arm(target, request, "target", limits)
    trace = Trace()

    def record(trial):
        if left.calls != right.calls or left.calls != trace.trials+1:
            raise ArithmeticError("expected one decision per arm and trial")
        trace.add(trial, left.last, right.last)

    result = simulate_matched_css_memory(
        source, target, request["probability_ppm"]/1_000_000, trials=request["trials"],
        seed=request["seed"], iterations=request["iterations"], confidence=request["confidence_ppm"]/1_000_000,
        source_decoder=left, target_decoder=right, limits=limits.matched(), observe=record)
    return result, trace
