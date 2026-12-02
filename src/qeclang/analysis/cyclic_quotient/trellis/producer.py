"""Bounded physical-weight minimization in one specified cyclic quotient class."""
from dataclasses import asdict

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from ..model import UnsupportedChart
from ..words import cyclic_mul
from .forward import TrellisWork, solve
from .geometry import SCHEMA, CosetTrellisLimits, admit_coordinates, admit_coset, plan_layout


def minimize_cyclic_coset(lift, chart_certificate, *, sector, coordinates, limits=CosetTrellisLimits()):
    """Minimize over r+(t,s)*rho using unique multipliers modulo F.

    The canonical representative r supplies an immediate upper witness.
    All starts are solved with two rolling metric arrays; a separate rerun
    reconstructs the winning start only when its cost improves on r. A
    subsequent resource refusal keeps a previously verified physical interval.
    Multipliers always refer to the original, unrotated stabilizer rows.
    """
    return _minimize(lift, chart_certificate, sector, coordinates, limits, None, plan_layout)


def minimize_admitted_coset(chart, *, sector, coordinates, limits, planner=plan_layout):
    """Produce a compact leaf in a cover whose outer record retains the checked chart."""
    return _minimize(None, None, sector, coordinates, limits, chart, planner)


def _minimize(lift, certificate, sector, coordinates, limits, admitted, planner):
    if not isinstance(limits, CosetTrellisLimits):
        raise TypeError("expected CosetTrellisLimits")
    budget = ArithmeticBudget(limits.quotient.max_steps)
    work = TrellisWork(limits)
    out = {"schema": SCHEMA, "status": "invalid_record", "source": None,
           "sector": sector if sector in ("x", "z") else None, "coordinates": None, "lower_bound": None,
           "upper_bound": None, "boundary_multiplier": None, "geometry": None, "reason": None,
           "limits": asdict(limits), "usage": work.usage}
    if admitted is None:
        out["chart_certificate"] = None
    try:
        if admitted is None:
            chart, entry, (a,b), base = admit_coset(lift, certificate, sector, coordinates, limits, budget)
            out["chart_certificate"] = chart.certificate()
        else:
            chart, entry, (a,b), base = admit_coordinates(admitted, sector, coordinates, budget)
        upper = base[0].bit_count()+base[1].bit_count()
        # When F=1 the boundary submodule is zero and the coset is a singleton.
        lower = upper if entry.F == 1 else int(bool(a or b))
        if upper < lower:
            raise ArithmeticError("canonical representative contradicts its checked logical class")
        out.update(source=chart.source, coordinates=[hex(a),hex(b)],
                   lower_bound=lower, upper_bound=upper, boundary_multiplier="0x0", status="exact")
        if upper > lower:
            layout = planner(entry, base, chart, budget)
            out["geometry"] = layout.wire()
            value, rho = solve(layout, upper, limits, work)
            if rho:
                u = base[0] ^ cyclic_mul(entry.t, rho, chart.modulus, budget)
                v = base[1] ^ cyclic_mul(entry.s, rho, chart.modulus, budget)
                if u.bit_count()+v.bit_count() != value:
                    raise ArithmeticError("boundary witness disagrees with the trellis optimum on physical sites")
            if value < lower:
                raise ArithmeticError("computed minimum contradicts the admitted logical class")
            out.update(lower_bound=value, upper_bound=value, boundary_multiplier=hex(rho))
    except UnsupportedChart as exc:
        out.update(status="unsupported", reason=str(exc))
    except WorkLimitExceeded as exc:
        out.update(status="bounded" if out["upper_bound"] is not None else "budget_exhausted", reason=str(exc))
    except ValueError as exc:
        out.update(status="invalid_record", reason=str(exc))
    work.usage["algebra_steps"] = budget.used
    return out
