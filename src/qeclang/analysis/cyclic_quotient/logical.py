"""Synthesize a physical representative and an odd-pairing witness from quotient coordinates."""
from dataclasses import asdict

from qeclang.algebra.binary import set_bits
from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from .chart import admit_chart
from .model import CyclicQuotientLimits, UnsupportedChart
from .words import cyclic_mul, decode_word, star

SCHEMA = "qeclang.cyclic_quotient_logical.v1"
TRANSLATE_SCHEMA = "qeclang.cyclic_coset_witness.v1"


def representative(entry, a, b, modulus, budget):
    """Apply U to (F*a,b) in the cyclic ring, on admitted coordinate words."""
    first = cyclic_mul(entry.F, a, modulus, budget)
    return (cyclic_mul(entry.alpha, first, modulus, budget) ^ cyclic_mul(entry.t_prime,b,modulus,budget),
            cyclic_mul(entry.beta, first, modulus, budget) ^ cyclic_mul(entry.s_prime,b,modulus,budget))


def _dual_for_images(entry, w, c, order, modulus, budget):
    if w:
        marker = w
        left, right = entry.s_prime, entry.t_prime
    else:
        marker = cyclic_mul(entry.F, c, modulus, budget)
        if not marker:
            raise ValueError("zero logical class has no anticommuting witness")
        left = cyclic_mul(entry.F, entry.beta, modulus, budget)
        right = cyclic_mul(entry.F, entry.alpha, modulus, budget)
    # Multiplying both involuted words by this monomial picks a nonzero
    # coefficient of the projected input under the physical binary pairing.
    monomial = marker & -marker
    return (cyclic_mul(star(left,order,budget), monomial, modulus, budget),
            cyclic_mul(star(right,order,budget), monomial, modulus, budget))


def dual_for_nonzero(entry, u, v, order, modulus, budget):
    """Return an opposite-sector witness for a closed input with nonzero class."""
    w = cyclic_mul(entry.s_prime,u,modulus,budget) ^ cyclic_mul(entry.t_prime,v,modulus,budget)
    c = cyclic_mul(entry.beta,u,modulus,budget) ^ cyclic_mul(entry.alpha,v,modulus,budget)
    return _dual_for_images(entry, w, c, order, modulus, budget)


def _sites(pair, order):
    return [*set_bits(pair[0]), *(order+i for i in set_bits(pair[1]))]


def synthesize_cyclic_logical(lift, certificate, *, sector, coordinates, limits=CyclicQuotientLimits()):
    """Produce a canonical representative on raw VV/CC sites for [a,b] modulo g.

    Nonzero coordinates also return a deterministic opposite-sector witness
    with odd physical overlap. Both weights are upper bounds on logical
    distance. The zero class has empty support and no conjugate.
    """
    if not isinstance(limits,CyclicQuotientLimits):
        raise TypeError("expected CyclicQuotientLimits")
    result = {"schema":SCHEMA, "status":"invalid_record", "source":None, "chart_certificate":None,
              "sector":sector if sector in ("x","z") else None, "coordinates":None, "operator":None,
              "dual":None, "weight":None, "dual_weight":None, "steps":0, "limits":asdict(limits), "reason":None}
    budget = ArithmeticBudget(limits.max_steps)
    try:
        chart = admit_chart(lift,certificate,limits,budget)
        result["source"] = chart.source
        if sector not in ("x","z") or type(coordinates) is not list or len(coordinates) != 2:
            raise ValueError("synthesis requires sector x or z and a pair of quotient coordinates")
        entry = chart.sectors[sector]
        a, b = (decode_word(value,chart.order) for value in coordinates)
        if max(a.bit_length(),b.bit_length()) > entry.g.bit_length()-1:
            raise ValueError("logical coordinate is not a reduced residue modulo the sector divisor")
        if a or b:
            operator = representative(entry,a,b,chart.modulus,budget)
            dual = dual_for_nonzero(entry,*operator,chart.order,chart.modulus,budget)
            weight, partner = sum(v.bit_count() for v in operator), sum(v.bit_count() for v in dual)
            if weight+partner > limits.max_output_sites:
                raise WorkLimitExceeded("logical and dual supports exceed max_output_sites")
            budget.charge(weight+partner)
            op_sites, dual_sites = _sites(operator,chart.order), _sites(dual,chart.order)
            result.update(status="logical", operator=op_sites, dual=dual_sites, weight=weight, dual_weight=partner)
        else:
            result.update(status="zero_class", operator=[], weight=0)
        result.update(coordinates=[hex(a),hex(b)], chart_certificate=chart.certificate())
    except UnsupportedChart as exc:
        result.update(status="unsupported", reason=str(exc))
    except WorkLimitExceeded as exc:
        result.update(status="budget_exhausted", reason=str(exc))
    except ValueError as exc:
        result["reason"] = str(exc)
    result["steps"] = budget.used
    return result
