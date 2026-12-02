"""Independently inspect a cyclic representative and its physical odd-pairing witness."""
from dataclasses import asdict

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded, poly_mul
from .chart import admit_chart
from .logical import SCHEMA, TRANSLATE_SCHEMA
from .model import CyclicQuotientLimits, UnsupportedChart
from .physical import (canonical_coordinate, coordinate_pair, keys, metadata, refusal, require,
                       row_offsets, site_blocks, syndrome_rows)
from .words import cyclic_mul


_FIELDS = ("schema", "status", "source", "chart_certificate", "sector", "coordinates", "operator",
           "dual", "weight", "dual_weight", "steps", "limits", "reason")
_EVIDENCE = ("chart_certificate", "operator", "dual", "weight", "dual_weight", "coordinates")


def check_cyclic_logical(lift, receipt, *, limits=CyclicQuotientLimits()):
    """Check the forward image of the supplied sites and the actual physical dual.

    A canonical receipt identifies the canonical representative. A translated
    receipt additionally specifies its stabilizer multiplier. A nonzero class
    accepts any opposite-sector support with zero syndrome and odd physical
    overlap. Neither support is presumed to have minimum weight.
    """
    if not isinstance(limits, CyclicQuotientLimits):
        raise TypeError("expected CyclicQuotientLimits")
    budget = ArithmeticBudget(limits.max_steps)
    out = dict(schema="qeclang.cyclic_quotient_logical_inspection.v1", status="invalid_record", reason=None,
               source=None, kind=None, sector=None, coordinates=None, weight=None, dual_weight=None,
               steps=0, limits=asdict(limits))
    try:
        translated = type(receipt) is dict and receipt.get("schema") == TRANSLATE_SCHEMA
        require(keys(receipt, (*_FIELDS, "boundary_multiplier") if translated else _FIELDS)
                and receipt["schema"] in (SCHEMA, TRANSLATE_SCHEMA), "invalid cyclic logical schema or fields")
        metadata(receipt, limits)
        kind, sector = receipt["status"], receipt["sector"]
        if kind not in ("logical", "zero_class"):
            refusal(receipt, (*_EVIDENCE, "boundary_multiplier") if translated else _EVIDENCE)
            return {**out, "status": "no_evidence", "reason": "producer retained no cyclic logical representative"}
        require(receipt["reason"] is None and sector in ("x", "z"), "invalid successful sector or reason")
        chart = admit_chart(lift, receipt["chart_certificate"], limits, budget)
        require(receipt["source"] == chart.source, "logical witness binds a different construction")
        data = chart.sectors[sector]
        first, second = coordinate_pair(receipt["coordinates"], data, chart.order)
        require((kind == "logical") == bool(first or second), "status differs from the declared zero/nonzero class")
        operator, dual = receipt["operator"], receipt["dual"]
        require(type(operator) is list and (type(dual) is list if kind == "logical" else dual is None),
                "a nonzero class requires an explicit opposite-sector dual")
        w, dw = len(operator), None if dual is None else len(dual)
        if w + (dw or 0) > limits.max_input_sites:
            raise WorkLimitExceeded("supplied operator and dual exceed max_input_sites")
        require(type(receipt["weight"]) is int and receipt["weight"] == w and
                (receipt["dual_weight"] is None if dw is None else
                 type(receipt["dual_weight"]) is int and receipt["dual_weight"] == dw),
                "declared physical weights differ from the supplied supports")
        u, v = site_blocks(operator[:w], chart.order, budget)
        require(u.bit_count()+v.bit_count() == w, "physical operator changed during admission")
        # Apply the chart to the given operator. Both equalities are needed
        # to distinguish the canonical representative from a stabilizer translate.
        transformed = cyclic_mul(data.s_prime, u, chart.modulus, budget) ^ cyclic_mul(
            data.t_prime, v, chart.modulus, budget)
        companion = cyclic_mul(data.beta, u, chart.modulus, budget) ^ cyclic_mul(
            data.alpha, v, chart.modulus, budget)
        expected_companion = second
        if translated:
            rho = canonical_coordinate(receipt["boundary_multiplier"], data.F, chart.order)
            require(kind == "logical" or rho == 0, "the zero-class witness must be empty")
            expected_companion ^= cyclic_mul(data.h, rho, chart.modulus, budget)
        require(transformed == poly_mul(data.F, first, budget=budget) and companion == expected_companion,
                "physical operator differs from the canonical coordinate representative")
        if dual is not None:
            dual_u, dual_v = site_blocks(dual[:dw], chart.order, budget)
            require(dual_u.bit_count()+dual_v.bit_count() == dw, "physical dual changed during admission")
            offsets = row_offsets(lift)
            opposite = "z" if sector == "x" else "x"
            require(not syndrome_rows((u, v), offsets[opposite], chart.order, budget)
                    and not syndrome_rows((dual_u, dual_v), offsets[sector], chart.order, budget),
                    "physical witness has a nonzero syndrome")
            require(((u & dual_u).bit_count()+(v & dual_v).bit_count()) % 2 == 1,
                    "physical witness does not have odd overlap")
        out.update(status="checked", source=chart.source, kind=kind, sector=sector,
                   coordinates=[hex(first), hex(second)], weight=w, dual_weight=dw)
        if translated:
            out["boundary_multiplier"] = hex(rho)
    except UnsupportedChart as exc:
        out.update(status="unsupported", reason=str(exc))
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (ValueError, KeyError, TypeError) as exc:
        out.update(reason=str(exc))
    out["steps"] = budget.used
    return out


__all__ = ["check_cyclic_logical"]
