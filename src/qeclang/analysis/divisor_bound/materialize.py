"""Realize a checked divisor bound on one member in its original VV/CC order."""
from qeclang.algebra.polynomial import WorkLimitExceeded, poly_mod
from ..cyclic_quotient.chart import admit_chart
from ..cyclic_quotient.model import CyclicQuotientLimits
from ..cyclic_quotient.physical import require, row_offsets
from ..cyclic_quotient.residual import _extract
from ..cyclic_quotient.trellis.evidence import raw_attainment
from ..cyclic_quotient.trellis.materialize import _materialize
from ..cyclic_quotient.words import decode_word
from .check import check_divisor_bound
from .model import DivisorBoundLimits


def _member(spec, chart, bound, budget):
    entry = chart.sectors["z"]
    budget.charge()
    require(chart.order == spec.order, "member has a different cyclic order")
    require((entry.s.bit_count(), entry.t.bit_count()) == (spec.weight_a, spec.weight_b),
            "member seed weights differ from the divisor domain")
    if spec.anchored:
        require(all(not seed or seed & 1 for seed in (entry.s, entry.t)),
                "anchored nonempty seeds must contain zero")
    require(chart.k > 0, "member has no logical qubits")
    # The checked effective divisor includes the prescribed factor and any
    # additional x+1 forced by the two seed parities.
    divisor = decode_word(bound["effective_divisor"], chart.order)
    require(not poly_mod(entry.g, divisor, budget=budget),
            "member Z-syndrome polynomials lack the required common divisor")
    return entry


def _admit(lift, evidence, limits, budget):
    spec, receipt, certificate = evidence
    policy = DivisorBoundLimits(max_order=limits.max_order, max_terms=limits.max_terms,
                                max_steps=limits.max_steps)
    bound = check_divisor_bound(spec, receipt, limits=policy)
    budget.charge(bound["steps"])
    if bound["status"] == "budget_exhausted":
        raise WorkLimitExceeded(bound["reason"])
    require(bound["status"] == "checked", bound["reason"] or "missing divisor bound")
    chart = admit_chart(lift, certificate, limits, budget)
    entry = _member(spec, chart, bound, budget)
    word = decode_word(bound["word"], chart.order - 1)
    if bound["method"] == "empty_seed":
        candidates = ((word, 0),) if not entry.s else ((0, word),)
    else:
        # Both placements are closed. Coprimality of s' and t' prevents
        # both first-coordinate images from annihilating the same nonzero word.
        candidates = ((word, 0), (0, word))
    for blocks in candidates:
        pair, rho = _extract(entry, *blocks, chart.modulus, budget)
        if pair != ["0x0", "0x0"]:
            budget.charge(spec.weight_a + spec.weight_b)
            item = raw_attainment(chart, "z", pair, rho, bound["upper_bound"],
                                  row_offsets(lift)["z"], budget)
            require(item.operator == blocks, "translated logical differs from the divisor word")
            return item
    raise ValueError("no nonzero logical class for the divisor word")


def materialize_divisor_bound(spec, receipt, lift, chart_certificate, *, limits=CyclicQuotientLimits()):
    """Export a translated Z logical and its physical odd-pairing partner.

    Bound inspection, chart admission, membership checks, reconstruction and
    witness output share one step allowance. The resulting witness can be
    independently checked on this lift without the divisor-domain proof.
    """
    if not isinstance(limits, CyclicQuotientLimits):
        raise TypeError("expected CyclicQuotientLimits")
    return _materialize(lift, (spec, receipt, chart_certificate), limits, limits, _admit)


__all__ = ["materialize_divisor_bound"]
