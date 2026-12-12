"""Reconstruct a fixed matched trial stream using separate binary search solvers."""
from random import Random

from qeclang.decoding import BranchDecoder, CSSBPDecoder
from qeclang.decoding.matched_audit import _basis, _reduce


def _sample(rng, n, probability):
    x = z = 0
    for i in range(n):
        if rng.random() < probability:
            label = rng.randrange(1, 4)
            if label != 2:
                x |= 1 << i
            if label != 1:
                z |= 1 << i
    return x, z


def _decision(bp, search, syndrome, pinned):
    """Retain the BP answer on a tie or an unsuccessful optional search."""
    selected = bp.error if bp.status in ("converged", "osd0") else None
    trace = dict(bp_status=bp.status, bp_error=None if bp.error is None else hex(bp.error),
                 iterations=bp.iterations, search=None, replaced=False)
    if search is not None and bp.status in ("osd0", "not_converged", "fallback_limit"):
        candidate = search.decode(syndrome, fixed_mask=pinned, fixed_value=0)
        trace["search"] = dict(status=candidate.status, nodes=candidate.nodes, weight=candidate.weight,
                               error=None if candidate.error is None else hex(candidate.error))
        if candidate.status == "found" and (selected is None or candidate.error.bit_count() < selected.bit_count()):
            selected = candidate.error
            trace["replaced"] = True
    return selected, trace


def _words(x, z):
    return {"x": hex(x), "z": hex(z)}


class _ReplayArm:
    def __init__(self, code, prior, request, branch, limits):
        self.code = code
        shape = dict(max_variables=limits.max_qubits, max_checks=limits.max_checks,
                     max_edges=limits.max_edges)
        self.bp = CSSBPDecoder(code, prior, prior, fallback="osd0", max_iterations=request["iterations"],
                               max_osd_bits=request["osd_bits"], **shape)
        # The uniform marginal is at most 2/3. Only the zero endpoint pins sites.
        self.pinned = (1 << code.n) - 1 if prior == 0 else 0
        self.x = self.z = None
        if branch is not None:
            self.x = BranchDecoder(code.hz, **branch, **shape, max_bits=limits.max_branch_bits)
            self.z = BranchDecoder(code.hx, **branch, **shape, max_bits=limits.max_branch_bits)
        self.x_basis = _basis(code.hx.rows)
        self.z_basis = _basis(code.hz.rows)

    def recover(self, x, z):
        code = self.code
        sx, sz = code.hx.matvec(z), code.hz.matvec(x)
        baseline = self.bp.decode(sx, sz)
        cx, x_trace = _decision(baseline.x, self.x, sz, self.pinned)
        cz, z_trace = _decision(baseline.z, self.z, sx, self.pinned)
        trace = {"x": x_trace, "z": z_trace}
        row = dict(outcome="decoder_failure", syndrome={"sx": hex(sx), "sz": hex(sz)},
                   validated_correction=None, residual=None)
        if (any(type(v) is not int or v < 0 or v.bit_length() > code.n or v & self.pinned for v in (cx, cz))
                or code.hx.matvec(cz) != sx or code.hz.matvec(cx) != sz):
            return row, trace
        rx, rz = x ^ cx, z ^ cz
        logical = _reduce(rx, self.x_basis) or _reduce(rz, self.z_basis)
        row.update(outcome="logical_failure" if logical else "success",
                   validated_correction=_words(cx, cz), residual=_words(rx, rz))
        return row, trace


def replay_trials(source, target, request, limits):
    """Yield (physical trial, source decisions, target decisions) after request admission.

    Both arms share the sampled Pauli in physical site order. Decisions use
    their own ordered checks and row spans, without constructing logical frames.
    """
    probability = request["probability_ppm"] / 1_000_000
    prior = 2 * probability / 3
    left = _ReplayArm(source, prior, request, request["source"], limits)
    right = _ReplayArm(target, prior, request, request["target"], limits)
    rng = Random(request["seed"])
    for i in range(request["trials"]):
        x, z = _sample(rng, source.n, probability)
        original, first = left.recover(x, z)
        alternate, second = right.recover(x, z)
        trial = dict(trial_index=i, error=_words(x, z), source=original, target=alternate)
        yield trial, first, second


__all__ = ["replay_trials"]
