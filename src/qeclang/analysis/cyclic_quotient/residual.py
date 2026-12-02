"""Classify cyclic CSS residuals by polynomial reduction on a checked chart."""
from dataclasses import asdict

from qeclang.algebra.binary import set_bits
from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded, poly_mod, poly_mul
from .chart import admit_chart
from .model import CyclicQuotientLimits, UnsupportedChart
from .physical import SECTORS, admitted_paulis, weight
from .residual_check import check_cyclic_residual
from .words import cyclic_mul, exact_div


def _extract(data, u, v, modulus, budget):
    """Return the two canonical class coordinates and a raw-generator multiplier."""
    w = cyclic_mul(data.s_prime, u, modulus, budget) ^ cyclic_mul(data.t_prime, v, modulus, budget)
    c = cyclic_mul(data.beta, u, modulus, budget) ^ cyclic_mul(data.alpha, v, modulus, budget)
    first = exact_div(w, data.F, budget)
    second = poly_mod(c, data.g, budget=budget)
    quotient = exact_div(c ^ second, data.g, budget)
    rho = poly_mod(poly_mul(data.gamma, quotient, budget=budget), data.F, budget=budget)
    return [hex(first), hex(second)], hex(rho)


def classify_cyclic_residual(lift, certificate, error, *, correction=None, limits=CyclicQuotientLimits()):
    """Classify an error XOR correction over GF(2)[x]/(x^L+1) on the original sites.

    The input cap counts all error and correction entries. The output cap
    counts emitted syndrome indices. A closed result includes, in each
    sector, two residue classes modulo g and a stabilizer multiplier modulo
    F. Scientific inspection can reconstruct both supplied physical blocks.
    """
    if not isinstance(limits, CyclicQuotientLimits):
        raise TypeError("expected CyclicQuotientLimits")
    budget = ArithmeticBudget(limits.max_steps)
    result = dict(schema="qeclang.cyclic_quotient_residual.v1", status="invalid_record", reason=None, source=None,
                  chart_certificate=None, error=None, correction=None, weight=None, syndrome=None,
                  classification=None, coordinates=None, stabilizer_multipliers=None, steps=0, limits=asdict(limits))
    try:
        chart = admit_chart(lift, certificate, limits, budget)
        err, corr, blocks = admitted_paulis(error, correction, chart.order, limits, budget)
        words = {}
        for sector, row_key in (("x", "z_checks"), ("z", "x_checks")):
            data = chart.sectors[sector]
            u, v = blocks[sector]
            words[row_key] = cyclic_mul(data.s, u, chart.modulus, budget) ^ cyclic_mul(
                data.t, v, chart.modulus, budget)
        output_size = sum(w.bit_count() for w in words.values())
        if output_size > limits.max_output_sites:
            raise WorkLimitExceeded("emitted syndrome exceeds max_output_sites")
        budget.charge(output_size)
        syndrome = {key: list(set_bits(w)) for key, w in words.items()}
        coords = multipliers = None
        classification = "detectable"
        if not any(words.values()):
            coords, multipliers = {}, {}
            for sector in SECTORS:
                coords[sector], multipliers[sector] = _extract(
                    chart.sectors[sector], *blocks[sector], chart.modulus, budget)
            classification = "logical" if any(any(v != "0x0" for v in pair) for pair in coords.values()) else "stabilizer"
        result.update(status="checked", source=chart.source, chart_certificate=chart.certificate(), error=err,
                      correction=corr, weight=weight(blocks), syndrome=syndrome, classification=classification,
                      coordinates=coords, stabilizer_multipliers=multipliers)
    except UnsupportedChart as exc:
        result.update(status="unsupported", reason=str(exc))
    except WorkLimitExceeded as exc:
        result.update(status="budget_exhausted", reason=str(exc))
    except (ValueError, KeyError, TypeError) as exc:
        result.update(reason=str(exc))
    result["steps"] = budget.used
    return result


__all__ = ["classify_cyclic_residual", "check_cyclic_residual"]
