"""Single-thread specialization for the frozen positive-prior, nonsingleton DEMs."""

import numpy as np
from numba import njit

from qeclang.decoding import BPDecoder
from .contract import require


@njit(cache=True)
def _solve(offset, site, prior, syndrome, scale, clip, limit):
    # Edges are visited in original check order, including every hyperedge.
    bits = np.zeros(len(prior), np.uint8)
    outgoing = prior[site]
    incoming = np.empty_like(outgoing)
    total = np.empty_like(prior)
    low = np.empty_like(prior)
    for iteration in range(1, limit + 1):
        total.fill(0.0)
        low.fill(0.0)
        for check in range(len(syndrome)):
            start, end = offset[check], offset[check + 1]
            first = second = clip
            negative = syndrome[check]
            which = -1
            for edge in range(start, end):
                x = outgoing[edge]
                negative ^= int(x < 0)
                mag = abs(x)
                if mag < first:
                    second, first, which = first, mag, edge
                elif mag < second:
                    second = mag
            for edge in range(start, end):
                mag = (second if edge == which else first) * scale
                msg = -mag if negative ^ int(outgoing[edge] < 0) else mag
                incoming[edge] = msg
                # CPython 3.12 sum of binary64 messages, then add the prior.
                j = site[edge]
                a = total[j]
                s = a + msg
                low[j] += ((a - s) + msg) if abs(a) >= mag else ((msg - s) + a)
                total[j] = s
        for j in range(len(prior)):
            total[j] = prior[j] + (total[j] + low[j])
            bits[j] = total[j] < 0
        for check in range(len(syndrome)):
            parity = 0
            for edge in range(offset[check], offset[check + 1]):
                parity ^= int(bits[site[edge]])
            if parity != syndrome[check]:
                break
        else:
            return bits, iteration, True
        for edge in range(len(site)):
            outgoing[edge] = min(clip, max(-clip, total[site[edge]] - incoming[edge]))
    return bits, limit, False


class SerialBP:
    """Only checks and priors go into the decoder. Each call sees one syndrome."""

    def __init__(self, checks, probabilities, options):
        bp = self.reference = BPDecoder(checks, probabilities, **options)
        require(
            bp.fallback == "none"
            and bp.damping == 0
            and all(p > 0 for p in bp.priors)
            and all(p is None for p in bp.prior_pins)
            and all(len(row) >= 2 for row in bp.supports),
            "outside compiled BP domain",
        )
        self.offset = np.cumsum([0] + list(map(len, bp.supports)), dtype=np.int32)
        self.site = np.asarray(bp.edge_variables, dtype=np.int32)
        self.prior = np.asarray(bp.priors, dtype=np.float64)
        self._run(np.zeros(bp.m, np.uint8))  # Compile outside the sample timer.

    def _run(self, bits):
        bp = self.reference
        return _solve(
            self.offset,
            self.site,
            self.prior,
            bits,
            bp.min_sum_scale,
            bp.llr_clip,
            bp.max_iterations,
        )

    def decode(self, syndrome):
        m = self.reference.m
        require(type(syndrome) is int and 0 <= syndrome < 1 << m, "detector width")
        if not syndrome:
            return 0, 0, "converged"
        d = np.frombuffer(syndrome.to_bytes((m + 7) // 8, "little"), dtype=np.uint8)
        bits, steps, ok = self._run(np.unpackbits(d, bitorder="little", count=m))
        word = int.from_bytes(np.packbits(bits, bitorder="little"), "little")
        return word, steps, "converged" if ok else "not_converged"

    def compare(self, syndrome, observed):
        r = self.reference.decode(syndrome)
        require(observed == (r.last_decision, r.iterations, r.status), "reference BP mismatch")
