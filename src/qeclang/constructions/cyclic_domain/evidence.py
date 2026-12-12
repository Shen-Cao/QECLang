"""Portable rank, construction and dimension evidence for a single domain choice."""
from dataclasses import asdict, fields

from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from .. import records
from .count import count_and_rank
from .index import CyclicDivisorDomain
from .model import CHOICE, COUNT, CyclicDivisorSpec, DivisorLimits, split_size, validate_spec


_FACTS = ("source", "count_a", "count_b", "size", "index", "n", "k", "rank_x", "rank_z", "dimension_floor")
_INSPECT = "qeclang.cyclic_divisor_choice_inspection.v1"


def _report(spec, limits, *, inspect=False):
    out = dict(schema=_INSPECT if inspect else CHOICE, spec=spec.to_dict(), status="invalid_record",
               reason=None, limits=asdict(limits), steps=0, chart_steps=0, **dict.fromkeys(_FACTS))
    if not inspect:
        out.update(construction=None, chart_certificate=None)
    return out


def _chart_limits(spec, limits):
    from qeclang.analysis.cyclic_quotient import CyclicQuotientLimits
    return CyclicQuotientLimits(max_order=spec.order, max_terms=spec.weight_a + spec.weight_b,
                                max_steps=limits.max_chart_steps)


def certify_cyclic_choice(domain, index):
    """Select a member and certify its exact ranks, including any extra common factors."""
    from qeclang.analysis.cyclic_quotient import certify_cyclic_quotient
    if not isinstance(domain, CyclicDivisorDomain):
        raise TypeError("expected a prepared cyclic divisor domain")
    lift = domain.select(index)
    spec, limits = domain.spec, domain.limits
    out = _report(spec, limits)
    chart = certify_cyclic_quotient(lift, limits=_chart_limits(spec, limits))
    out.update(steps=domain.steps, chart_steps=chart["steps"])
    if chart["status"] == "budget_exhausted":
        return {**out, "status": "budget_exhausted", "reason": chart["reason"]}
    if chart["status"] != "certified" or chart["k"] < spec.dimension_floor:
        raise ArithmeticError("selected lift contradicts the common polynomial divisor")
    return {**out, "status": "certified", "index": index, "source": chart["source"],
            "count_a": domain.count_a, "count_b": domain.count_b, "size": domain.size,
            "dimension_floor": spec.dimension_floor, "construction": records.to_dict(lift),
            "chart_certificate": chart["certificate"], **chart["certificate"]["claim"]}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _history(spec, row):
    _require(type(row["spec"]) is dict
             and row["spec"].get("order") == spec.order and CyclicDivisorSpec.from_dict(row["spec"]) == spec,
             "record is bound to a different domain")
    records.keys(row["limits"], tuple(f.name for f in fields(DivisorLimits)), "historical limits")
    historical = DivisorLimits(**row["limits"])
    records.integer(row["steps"], "steps", maximum=historical.max_steps)
    _require(spec.order <= historical.max_order and
             max(spec.weight_a, spec.weight_b) <= historical.max_terms, "domain exceeds historical limits")
    minimum = ArithmeticBudget(row["steps"])
    try:
        minimum.charge(2*spec.order + 1)
        for weight in dict.fromkeys((spec.weight_a, spec.weight_b)):
            split_size(spec.order, weight, spec.anchored, minimum, historical)
    except WorkLimitExceeded as exc:
        raise ValueError("domain could not fit the declared historical allowance") from exc
    return historical


def check_cyclic_count(spec, receipt, *, limits=DivisorLimits()):
    """Independently check both seed populations, including an empty domain."""
    if not isinstance(spec, CyclicDivisorSpec) or not isinstance(limits, DivisorLimits):
        raise TypeError("expected CyclicDivisorSpec and DivisorLimits")
    budget = ArithmeticBudget(limits.max_steps)
    facts = ("count_a", "count_b", "size", "dimension_floor")
    out = dict(schema="qeclang.cyclic_divisor_count_inspection.v1", spec=spec.to_dict(),
               status="invalid_record", limits=asdict(limits), reason=None, **dict.fromkeys(facts))
    try:
        validate_spec(spec, budget, limits)
        records.keys(receipt, ("schema", "spec", "status", "steps", "limits", *facts), "cyclic count")
        _require(receipt["schema"] == COUNT and receipt["status"] == "counted", "invalid count schema")
        _history(spec, receipt)
        counts = {w: count_and_rank(spec.order, spec.divisor, w, spec.anchored, None, budget, limits)[0]
                  for w in dict.fromkeys((spec.weight_a, spec.weight_b))}
        a, b = counts[spec.weight_a], counts[spec.weight_b]
        verified = dict(count_a=a, count_b=b, size=a*b, dimension_floor=spec.dimension_floor)
        _require(all(type(receipt[k]) is int and receipt[k] == v for k, v in verified.items()),
                 "population or dimension floor differs from the verified domain")
        out.update(status="checked", **verified)
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (TypeError, ValueError, KeyError) as exc:
        out.update(reason=str(exc))
    out["steps"] = budget.used
    return out


def _header(spec, row, limits):
    records.keys(row, _report(spec, limits), "cyclic choice")
    _require(row["schema"] == CHOICE, "invalid choice schema")
    historical = _history(spec, row)
    records.integer(row["chart_steps"], "chart_steps", maximum=historical.max_chart_steps)
    if row["status"] == "budget_exhausted":
        _require(type(row["reason"]) is str and row["reason"] and
                 all(row[k] is None for k in (*_FACTS, "construction", "chart_certificate")),
                 "refused selection asserts an unchecked result")
        return False
    _require(row["status"] == "certified" and row["reason"] is None, "invalid choice status")
    _require(row["chart_steps"] >= spec.order + spec.weight_a + spec.weight_b,
             "reported chart work is below source admission cost")
    cap = max(historical.max_half_tuples, 1)**2
    for name in ("count_a", "count_b"):
        records.integer(row[name], name, 1, cap)
    for name in _FACTS[1:]:
        records.integer(row[name], name)
    _require(0 <= row["index"] < row["size"] == row["count_a"] * row["count_b"],
             "inconsistent domain size or index")
    return True


def _source(spec, row, budget):
    budget.charge(spec.weight_a + spec.weight_b + 1)
    policy = records.ConstructionLimits(max_factors=1, max_order=spec.order, max_group_size=spec.order,
                                        max_rows=1, max_columns=1, max_entries=2, max_sites=2*spec.order,
                                        max_terms=spec.weight_a+spec.weight_b, max_exponent=spec.order)
    lift = records.from_dict(row["construction"], limits=policy)
    _require(lift.a.orders == (spec.order,) and lift.a.shape == lift.b.shape == (1, 1)
             and records.to_dict(lift) == row["construction"], "expected canonical scalar construction")
    _require(records.fingerprint(lift) == row["source"], "choice fingerprint differs from construction")
    return lift


def check_cyclic_choice(spec, receipt, *, limits=DivisorLimits()):
    """Verify both lexicographic counts and exact quotient ranks without a producer index."""
    from qeclang.analysis.cyclic_quotient.chart import admit_chart
    if not isinstance(spec, CyclicDivisorSpec) or not isinstance(limits, DivisorLimits):
        raise TypeError("expected CyclicDivisorSpec and DivisorLimits")
    out = _report(spec, limits, inspect=True)
    budget = ArithmeticBudget(limits.max_steps)
    chart_work = ArithmeticBudget(limits.max_chart_steps)
    try:
        validate_spec(spec, budget, limits)
        if not _header(spec, receipt, limits):
            out.update(status="no_evidence", reason="selection retained no chart")
        else:
            lift = _source(spec, receipt, budget)
            a = tuple(sorted(-i % spec.order for i, in lift.a.rows[0][0].terms))
            b = tuple(sorted(i for i, in lift.b.rows[0][0].terms))
            na, i = count_and_rank(spec.order, spec.divisor, spec.weight_a, spec.anchored, a, budget, limits)
            nb, j = count_and_rank(spec.order, spec.divisor, spec.weight_b, spec.anchored, b, budget, limits)
            _require((na, nb, i*nb+j) == (receipt["count_a"], receipt["count_b"], receipt["index"]),
                     "declared counts or pair index differ from independent enumeration")
            chart = admit_chart(lift, receipt["chart_certificate"], _chart_limits(spec, limits), chart_work)
            _require(chart.k >= spec.dimension_floor == receipt["dimension_floor"]
                     and all(receipt[k] == v for k, v in chart.claim().items()),
                     "dimension floor or exact parameters differ from verified evidence")
            out.update(status="checked", source=chart.source, count_a=na, count_b=nb, size=na*nb,
                       index=i*nb+j, dimension_floor=spec.dimension_floor, **chart.claim())
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (TypeError, ValueError, KeyError) as exc:
        out.update(reason=str(exc))
    out.update(steps=budget.used, chart_steps=chart_work.used)
    return out
