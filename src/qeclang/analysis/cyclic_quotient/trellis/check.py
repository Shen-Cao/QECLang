"""Inspect one fixed logical class by raw physical reconstruction and backward minimization."""
from dataclasses import asdict

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from ..model import UnsupportedChart
from ..physical import refusal, require
from .backward import backward_minimum, checked_layout
from .evidence import admit_attainment, validate_envelope
from .geometry import CosetTrellisLimits


def verify_attained_interval(item, receipt, limits, algebra, used):
    """Validate a supplied leaf's geometry and independently prove its claimed exactness."""
    single = item.entry.F == 1
    if receipt["geometry"] is None:
        base_weight = sum(word.bit_count() for word in item.reference)
        require(receipt["status"] == "bounded" or single or base_weight == item.trivial_lower,
                "nontrivial exact search omitted its rotation geometry")
        plan = None
    else:
        plan = checked_layout(item, receipt["geometry"], algebra)
    if receipt["status"] == "exact" and not single and item.weight != item.trivial_lower:
        found = backward_minimum(plan, limits, used)
        require(found == item.weight, "backward minimum differs from the claimed attained weight")


def check_cyclic_coset_minimum(lift, receipt, *, limits=CosetTrellisLimits()):
    """Verify the stated upper and, when exactness is claimed, the fixed-class minimum.

    The canonical multiplier selects a stabilizer translate on original sites.
    A bounded receipt certifies only the universal class lower bound and that
    attainable weight. For an exact search, backward suffix costs range over
    every allowed initial history and terminate at that same history, with
    the high multiplier coefficients fixed to zero. No traceback is needed.
    The empty multiplier domain (degree F zero) has one representative, and
    an upper equal to the universal lower is already optimal. Late resource
    exhaustion releases the verified upper but no search lower bound.
    """
    if not isinstance(limits, CosetTrellisLimits):
        raise TypeError("limits must be CosetTrellisLimits")
    algebra = ArithmeticBudget(limits.quotient.max_steps)
    used = dict(algebra_steps=0, state_visits=0, transitions=0, traceback_entries=0, starts_completed=0)
    result = dict(schema="qeclang.cyclic_coset_inspection.v1", scope="one_sector_one_logical_class",
                  status="invalid_record", reason=None, source=None, sector=None, coordinates=None, exact=False,
                  attainable=False, boundary_multiplier=None, lower_bound=None, upper_bound=None, minimum=None,
                  usage=used, limits=asdict(limits))
    item = None
    try:
        if type(receipt) is dict and receipt.get("status") in ("unsupported", "invalid_record", "budget_exhausted"):
            validate_envelope(receipt)
            refusal(receipt, ("chart_certificate", "coordinates", "lower_bound", "upper_bound",
                              "boundary_multiplier", "geometry"))
            return {**result, "status": "no_evidence", "reason": "producer retained no fixed-class interval"}
        item = admit_attainment(lift, receipt, limits, algebra)
        verify_attained_interval(item, receipt, limits, algebra, used)
        if receipt["status"] == "exact":
            result.update(exact=True, minimum=item.weight)
        result.update(status="checked", source=item.chart.source, sector=item.sector,
                      coordinates=[hex(v) for v in item.coordinates], attainable=True,
                      boundary_multiplier=hex(item.rho), lower_bound=receipt["lower_bound"], upper_bound=item.weight)
    except WorkLimitExceeded as error:
        result.update(status="budget_exhausted", reason=str(error))
        if item is not None:
            result.update(source=item.chart.source, sector=item.sector, coordinates=[hex(v) for v in item.coordinates],
                          attainable=True, boundary_multiplier=hex(item.rho),
                          lower_bound=item.trivial_lower, upper_bound=item.weight)
    except UnsupportedChart as error:
        result.update(status="unsupported", reason=str(error))
    except (TypeError, ValueError, KeyError) as error:
        result["reason"] = str(error)
    used["algebra_steps"] = algebra.used
    return result


__all__ = ["check_cyclic_coset_minimum"]
