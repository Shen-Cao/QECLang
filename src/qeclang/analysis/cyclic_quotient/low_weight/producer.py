"""Structural distance bounds from the first three physical weight layers."""
from qeclang.algebra.binary import set_bits
from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from .. import residual
from ..chart import admit_chart
from ..model import UnsupportedChart
from ..physical import site_blocks
from .model import CyclicLowWeightLimits, bind_chart, exclude, report, verdict
from .patterns import representatives


def _search(chart, out, limits, budget):
    proof = out["proof"]
    entry = chart.sectors["z"]
    budget.charge(entry.s.bit_count() + entry.t.bit_count())
    columns = tuple(tuple(set_bits(word)) for word in (entry.s, entry.t))
    remaining = limits.max_obligations
    for weight in range(1, out["through"] + 1):
        layer = []
        for sites in representatives(columns, chart.order, weight, budget, remaining):
            blocks = site_blocks(sites, chart.order, budget)
            coords, rho = residual._extract(entry, *blocks, chart.modulus, budget)
            item = dict(sites=list(sites), multiplier=rho)
            if coords != ["0x0", "0x0"]:
                proof["witness"] = {**item, "coordinates": coords}
                out.update(upper_bound=weight, distance=weight)
                return
            layer.append(item)
        # Until every obligation has a multiplier, the layer supplies no lower bound.
        proof["layers"].append(layer)
        remaining -= len(layer)
        exclude(out, weight)
        if out["distance"] is not None:
            return


def certify_cyclic_low_weight(lift, chart_certificate, *, through=3, limits=CyclicLowWeightLimits()):
    """Bound full Pauli distance via Z-sector supports, without binary expansion.

    The cyclic block swap and inversion identify the two sector minima.
    A resource stop after chart admission retains only fully proved exclusions
    and an attainable upper bound. A zero-dimensional chart has no distance.
    """
    out = report(limits)
    if type(through) is not int or not 1 <= through <= 3:
        return {**out, "reason": "through must be an integer between one and three"}
    chart_budget = ArithmeticBudget(limits.quotient.max_steps)
    try:
        chart = admit_chart(lift, chart_certificate, limits.quotient, chart_budget)
    except UnsupportedChart as exc:
        out.update(status="unsupported", reason=str(exc))
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (ValueError, KeyError, TypeError) as exc:
        out.update(reason=str(exc))
    out["chart_steps"] = chart_budget.used
    if out["reason"] is not None:
        return out

    bind_chart(out, chart, through)
    out.update(chart_certificate=chart.certificate(), proof={"layers": [], "witness": None})
    if chart.k and out["distance"] is None:
        budget = ArithmeticBudget(limits.max_steps)
        try:
            _search(chart, out, limits, budget)
        except WorkLimitExceeded as exc:
            out["reason"] = str(exc)
        out["steps"] = budget.used
    out["status"] = verdict(out)
    if out["status"] == "bounded" and out["reason"] is None:
        out["reason"] = "requested layers leave a nontrivial distance interval"
    return out
