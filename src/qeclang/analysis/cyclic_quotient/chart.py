"""Produce and independently verify Bezout quotient charts for scalar cyclic CSS codes."""
from dataclasses import asdict
from types import MappingProxyType

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded, poly_gcd, poly_mul
from .model import (SCHEMA, SECTOR_FIELDS, Chart, CyclicQuotientLimits, SectorChart,
                    UnsupportedChart, admit_source)
from .words import coprime_bezout, decode_word, exact_div


def _fields(value, keys):
    return type(value) is dict and len(value) == len(keys) and all(key in value for key in keys)


def _produce_sector(s, t, modulus, budget):
    h = poly_gcd(s, t, budget=budget)
    # The zero map has two freely specified coordinates. Use the identity chart.
    sp, tp = (exact_div(s,h,budget), exact_div(t,h,budget)) if h else (1,0)
    alpha, beta = coprime_bezout(sp, tp, budget)
    g = poly_gcd(h, modulus, budget=budget)
    hp, F = exact_div(h,g,budget), exact_div(modulus,g,budget)
    gamma, delta = coprime_bezout(hp, F, budget)
    return SectorChart(s,t,h,sp,tp,alpha,beta,g,hp,F,gamma,delta)


def _check_bezout(a, b, left, right, budget):
    if b == 0:
        if (a, left, right) != (1, 1, 0):
            raise ValueError("invalid one-sided Bezout normalization")
    elif left.bit_length() >= b.bit_length():
        raise ValueError("noncanonical Bezout coefficient degree")
    if poly_mul(left, a, budget=budget) ^ poly_mul(right, b, budget=budget) != 1:
        raise ValueError("ordinary polynomial Bezout identity failed")


def _check_sector(entry, seeds, modulus, budget):
    """Only ordinary GF(2)[x] products and comparisons are needed here."""
    budget.charge()
    if (entry.s,entry.t) != seeds:
        raise ValueError("chart polynomials differ from the original syndrome convention")
    if not entry.h and (entry.s_prime,entry.t_prime) != (1,0):
        raise ValueError("zero syndrome map requires identity coordinates")
    if (poly_mul(entry.h, entry.s_prime, budget=budget) != entry.s or
            poly_mul(entry.h, entry.t_prime, budget=budget) != entry.t):
        raise ValueError("seed factorization failed")
    _check_bezout(entry.s_prime, entry.t_prime, entry.alpha, entry.beta, budget)
    if (poly_mul(entry.g, entry.F, budget=budget) != modulus or
            poly_mul(entry.g, entry.h_prime, budget=budget) != entry.h):
        raise ValueError("modulus or common-divisor factorization failed")
    _check_bezout(entry.h_prime, entry.F, entry.gamma, entry.delta, budget)


def _chart(source, sectors):
    if sectors["x"].g.bit_length() != sectors["z"].g.bit_length():
        raise ValueError("sector divisors have incompatible reciprocal degrees")
    return Chart(source.order, source.modulus, source.fingerprint, MappingProxyType(sectors))


def _inspect(source, certificate, budget):
    if (not _fields(certificate, ("schema","source","order","claim","sectors"))
            or certificate["schema"] != SCHEMA or certificate["source"] != source.fingerprint
            or type(certificate["order"]) is not int or certificate["order"] != source.order):
        raise ValueError("invalid cyclic quotient certificate or source binding")
    records, claim = certificate["sectors"], certificate["claim"]
    keys = ("n","k","rank_x","rank_z")
    if not _fields(records, ("x","z")) or not _fields(claim, keys) or any(type(claim[k]) is not int for k in keys):
        raise ValueError("invalid chart sector or parameter fields")
    sectors = {}
    for label in ("x","z"):
        raw = records[label]
        if not _fields(raw, SECTOR_FIELDS):
            raise ValueError("invalid polynomial chart fields")
        budget.charge(len(SECTOR_FIELDS))
        entry = SectorChart(**{key:decode_word(raw[key], source.order) for key in SECTOR_FIELDS})
        _check_sector(entry, source.checks[label], source.modulus, budget)
        sectors[label] = entry
    chart = _chart(source, sectors)
    if claim != chart.claim():
        raise ValueError("claimed dimensions differ from the verified chart")
    return chart


def admit_chart(lift, certificate, limits, budget):
    """Admit and check the exact source-bound chart under a caller's shared ledger."""
    return _inspect(admit_source(lift, limits, budget), certificate, budget)


def _report(schema, limits):
    if not isinstance(limits,CyclicQuotientLimits):
        raise TypeError("expected CyclicQuotientLimits")
    return {"schema":schema, "status":None, "source":None, "n":None, "k":None,
            "rank_x":None, "rank_z":None, "steps":0, "reason":None, "limits":asdict(limits)}


def certify_cyclic_quotient(lift, *, limits=CyclicQuotientLimits()):
    """Construct canonical sector charts and verify both sets of polynomial identities."""
    result = {**_report("qeclang.cyclic_quotient_production.v1", limits), "certificate":None}
    budget = ArithmeticBudget(limits.max_steps)
    try:
        source = admit_source(lift, limits, budget)
        result["source"] = source.fingerprint
        sectors = {}
        for label, seeds in source.checks.items():
            entry = _produce_sector(*seeds, source.modulus, budget)
            _check_sector(entry, seeds, source.modulus, budget)
            sectors[label] = entry
        chart = _chart(source, sectors)
        result.update(status="certified", certificate=chart.certificate(), **chart.claim())
    except UnsupportedChart as exc:
        result.update(status="unsupported", reason=str(exc))
    except WorkLimitExceeded as exc:
        result.update(status="budget_exhausted", reason=str(exc))
    result["steps"] = budget.used
    return result


def check_cyclic_quotient(lift, certificate, *, limits=CyclicQuotientLimits()):
    """Verify the chart by exact identities without gcd, inverse, rank or factorization."""
    result = _report("qeclang.cyclic_quotient_inspection.v1", limits)
    budget = ArithmeticBudget(limits.max_steps)
    try:
        source = admit_source(lift, limits, budget)
        result["source"] = source.fingerprint
        chart = _inspect(source, certificate, budget)
        result.update(status="checked", **chart.claim())
    except UnsupportedChart as exc:
        result.update(status="unsupported", reason=str(exc))
    except WorkLimitExceeded as exc:
        result.update(status="budget_exhausted", reason=str(exc))
    except ValueError as exc:
        result.update(status="invalid_record", reason=str(exc))
    result["steps"] = budget.used
    return result
