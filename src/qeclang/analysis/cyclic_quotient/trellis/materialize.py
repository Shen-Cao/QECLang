"""Materialize an attained coset weight without depending on a search lower bound."""
from dataclasses import asdict

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from ..logical import TRANSLATE_SCHEMA, _sites, dual_for_nonzero
from ..model import UnsupportedChart
from .evidence import admit_attainment
from .geometry import CosetTrellisLimits


def materialize_cyclic_coset(lift, receipt, *, limits=CosetTrellisLimits()):
    """Export the original physical upper witness, including its boundary multiplier.

    The source chart and attainable weight are checked before any support
    lists are emitted. The output certifies class membership and pairing.
    Independent minimum inspection separately establishes an exact lower bound.
    """
    if not isinstance(limits, CosetTrellisLimits):
        raise TypeError("expected CosetTrellisLimits")
    return _materialize(lift, receipt, limits, limits.quotient, admit_attainment)


def _materialize(lift, receipt, limits, policy, admit):
    """Share physical output checks for fixed-class and code-wide attained weights."""
    budget = ArithmeticBudget(policy.max_steps)
    result = dict(schema=TRANSLATE_SCHEMA, status="invalid_record", reason=None, source=None,
                  chart_certificate=None, sector=None, coordinates=None, boundary_multiplier=None,
                  operator=None, dual=None, weight=None, dual_weight=None, steps=0, limits=asdict(policy))
    try:
        item = admit(lift, receipt, limits, budget)
        if any(item.coordinates):
            if item.weight > policy.max_output_sites:
                raise WorkLimitExceeded("attained primary exceeds max_output_sites")
            dual = dual_for_nonzero(item.entry, *item.operator, item.chart.order, item.chart.modulus, budget)
            dual_weight = sum(word.bit_count() for word in dual)
            if item.weight + dual_weight > policy.max_output_sites:
                raise WorkLimitExceeded("attained primary and dual exceed max_output_sites")
            budget.charge(item.weight + dual_weight)
            result.update(status="logical", operator=_sites(item.operator, item.chart.order),
                          dual=_sites(dual, item.chart.order), dual_weight=dual_weight)
        else:
            if item.weight or item.rho:
                raise ValueError("zero-class minimum witness must be the empty representative")
            result.update(status="zero_class", operator=[])
        result.update(source=item.chart.source, chart_certificate=item.chart.certificate(),
                      sector=item.sector, coordinates=[hex(v) for v in item.coordinates],
                      boundary_multiplier=hex(item.rho), weight=item.weight)
    except UnsupportedChart as error:
        result.update(status="unsupported", reason=str(error))
    except WorkLimitExceeded as error:
        result.update(status="budget_exhausted", reason=str(error))
    except (ValueError, TypeError, KeyError) as error:
        result["reason"] = str(error)
    result["steps"] = budget.used
    return result
