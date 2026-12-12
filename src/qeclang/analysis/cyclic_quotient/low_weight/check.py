"""Regenerate sparse coverage and check physical stabilizer and witness equations."""
from qeclang.algebra.polynomial import ArithmeticBudget, WorkLimitExceeded
from ..chart import admit_chart
from ..model import CyclicQuotientLimits, UnsupportedChart
from ..physical import (canonical_coordinate, coordinate_pair, expanded_boundary, keys, require, row_offsets,
                        site_blocks, syndrome_rows)
from ..residual_check import verify_reconstruction
from .coverage import coverage
from .model import (DISTANCE, PARAMETERS, SCHEMA, CyclicLowWeightLimits, bind_chart,
                    exclude, report, verdict)


def _bounded(value, maximum):
    return type(value) is int and 0 <= value <= maximum


def _metadata(receipt, limits):
    require(keys(receipt, report(limits)) and receipt["schema"] == SCHEMA,
            "unexpected low-weight receipt schema or fields")
    policy = receipt["limits"]
    require(keys(policy, ("quotient", "max_steps", "max_obligations"))
            and keys(policy["quotient"], CyclicQuotientLimits.__dataclass_fields__),
            "invalid historical limits")
    historical = CyclicLowWeightLimits(CyclicQuotientLimits(**policy["quotient"]),
                                       policy["max_steps"], policy["max_obligations"])
    require(_bounded(receipt["chart_steps"], historical.quotient.max_steps)
            and _bounded(receipt["steps"], historical.max_steps), "invalid historical work")
    if receipt["status"] in ("invalid_record", "unsupported", "budget_exhausted"):
        require(all(receipt[k] is None for k in (*PARAMETERS, *DISTANCE, "source", "through",
                                                "excluded_through", "chart_certificate", "proof"))
                and type(receipt["reason"]) is str and receipt["reason"],
                "an unadmitted chart carries scientific claims")
        return None
    require(receipt["status"] in ("exact", "bounded", "no_logicals")
            and _bounded(receipt["through"], 3) and receipt["through"]
            and _bounded(receipt["excluded_through"], receipt["through"]),
            "invalid status or low-weight depth")
    require((receipt["status"] == "bounded" and type(receipt["reason"]) is str and receipt["reason"])
            or (receipt["status"] != "bounded" and receipt["reason"] is None),
            "unexpected distance reason")
    return historical


def _declaration(receipt, chart, historical):
    require(receipt["source"] == chart.source and all(
        type(receipt[k]) is int and receipt[k] == v for k, v in chart.claim().items()),
        "cyclic source or dimensions differ from the chart")
    entry = chart.sectors["z"]
    require(chart.order <= historical.quotient.max_order and
            entry.s.bit_count() + entry.t.bit_count() <= historical.quotient.max_terms,
            "chart exceeds historical limits")
    proof = receipt["proof"]
    require(keys(proof, ("layers", "witness")) and type(proof["layers"]) is list
            and len(proof["layers"]) == receipt["excluded_through"]
            and all(type(layer) is list for layer in proof["layers"]), "invalid coverage layers")
    layers, witness = proof["layers"], proof["witness"]
    if layers or witness is not None:
        require(receipt["steps"] >= entry.s.bit_count() + entry.t.bit_count() + len(layers)
                + int(witness is not None), "impossible structural work count")
    require(sum(map(len, layers)) + int(witness is not None) <= historical.max_obligations,
            "obligations exceed historical limit")
    if not chart.k:
        require(not layers and witness is None and receipt["status"] == "no_logicals"
                and all(receipt[k] is None for k in DISTANCE), "zero logical dimension has no distance")
        return
    lower = len(layers) + 1
    upper = entry.s_prime.bit_count() + entry.t_prime.bit_count()
    if witness is not None:
        require(keys(witness, ("sites", "coordinates", "multiplier"))
                and lower <= receipt["through"] and lower <= upper, "unexpected logical witness")
        upper = lower
    require(lower <= upper and type(receipt["lower_bound"]) is int and lower == receipt["lower_bound"]
            and type(receipt["upper_bound"]) is int and upper == receipt["upper_bound"],
            "declared endpoints incompatible with layer count or witness")
    if lower == upper:
        require(receipt["status"] == "exact" and type(receipt["distance"]) is int
                and receipt["distance"] == lower, "invalid exact distance")
    else:
        require(receipt["status"] == "bounded" and receipt["distance"] is None,
                "open interval claimed as exact")


def _residues(row, chart, *, witness=False):
    entry = chart.sectors["z"]
    try:
        rho = canonical_coordinate(row["multiplier"], entry.F, chart.order)
        pair = coordinate_pair(row["coordinates"], entry, chart.order) if witness else None
    except WorkLimitExceeded as exc:
        # Once the chart is admitted, the residue widths are mathematical constraints.
        raise ValueError("polynomial residue exceeds the admitted chart width") from exc
    return pair, rho


def _layer(rows, expected, chart, offsets, budget):
    require(len(rows) == len(expected), "incomplete or duplicated layer")
    for row, sites in zip(rows, expected, strict=True):
        require(keys(row, ("sites", "multiplier")) and type(row["sites"]) is list
                and len(row["sites"]) == len(sites)
                and all(type(i) is int and i == j for i, j in zip(row["sites"], sites, strict=True)),
                "membership sites differ from the required representatives")
        blocks = site_blocks(sites, chart.order, budget)
        _, rho = _residues(row, chart)
        require(expanded_boundary(rho, offsets["z"], chart.order, budget) == blocks,
                "original Z rows do not generate the claimed stabilizer")


def _verify(lift, chart, proof, limits, out, budget):
    if not proof["layers"] and proof["witness"] is None:
        return
    entry = chart.sectors["z"]
    budget.charge(entry.s.bit_count() + entry.t.bit_count())
    offsets = row_offsets(lift)
    columns = tuple(tuple(sorted(-s % chart.order for s in shifts)) for shifts in offsets["x"])
    remaining = limits.max_obligations
    for weight, rows in enumerate(proof["layers"], 1):
        if len(rows) > remaining:
            raise WorkLimitExceeded("cyclic exclusions exceed max_obligations")
        require(weight == 1 or all(columns), "higher layers require nonempty columns")
        expected = coverage(columns, chart.order, weight, budget, remaining)
        _layer(rows, expected, chart, offsets, budget)
        remaining -= len(rows)
        exclude(out, weight)
    witness = proof["witness"]
    if witness is not None:
        if not remaining:
            raise WorkLimitExceeded("logical witness exceeds max_obligations")
        sites = witness["sites"]
        require(type(sites) is list and len(sites) == out["lower_bound"], "wrong witness weight")
        blocks = site_blocks(sites, chart.order, budget)
        require(not syndrome_rows(blocks, offsets["x"], chart.order, budget),
                "logical witness has nonzero physical syndrome")
        pair, rho = _residues(witness, chart, witness=True)
        require(any(pair), "logical witness is a stabilizer")
        verify_reconstruction(chart, "z", pair, rho, offsets, blocks, budget)
        out.update(upper_bound=len(sites), distance=len(sites))


def check_cyclic_low_weight(lift, receipt, *, limits=CyclicLowWeightLimits()):
    """Inspect with independent limits. On a late refusal only checked layers count."""
    out = report(limits, inspection=True)
    chart_budget = ArithmeticBudget(limits.quotient.max_steps)
    budget = ArithmeticBudget(limits.max_steps)
    try:
        historical = _metadata(receipt, limits)
        if historical is None:
            return {**out, "status": "no_evidence", "reason": "producer retained no chart"}
        chart = admit_chart(lift, receipt["chart_certificate"], limits.quotient, chart_budget)
        require(receipt["chart_steps"] == chart_budget.used, "inconsistent chart admission work")
        _declaration(receipt, chart, historical)
        bind_chart(out, chart, receipt["through"])
        _verify(lift, chart, receipt["proof"], limits, out, budget)
        require(verdict(out) == receipt["status"] and all(out[k] == receipt[k] for k in DISTANCE),
                "verified interval differs from the claim")
        out.update(status="checked")
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except UnsupportedChart as exc:
        out.update(status="unsupported", reason=str(exc))
    except (ValueError, KeyError, TypeError) as exc:
        out = {**report(limits, inspection=True), "reason": str(exc)}
    out.update(steps=budget.used, chart_steps=chart_budget.used)
    return out
