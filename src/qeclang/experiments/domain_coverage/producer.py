"""Combine a verified affine prefix with one cumulative portfolio schedule."""
from copy import deepcopy
from dataclasses import replace

from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.analysis.divisor_bound import certify_divisor_bound
from qeclang.constructions.cyclic_cover import cover_cyclic_domain
from qeclang.workflow.json_input import JSONLimitExceeded, measure_json_data, validate_json_data
from ..cyclic_portfolio import certify_cyclic_portfolio
from .aggregate import admit_cover, aggregate, inspect_assessment, representative, upper_limit
from .model import CoverageLimits, report


def _attempts(spec, groups, out, limits):
    verified = []
    reader = limits.reader
    entries = out["assessments"]
    room = reader.wire.max_bytes - measure_json_data(out, limits=reader.wire)
    for group in groups:
        if len(entries) >= min(limits.max_evaluations, reader.max_evaluations):
            out["reason"] = "representative evaluation limit reached"
            break
        allowance = min(limits.portfolio.max_steps, limits.max_total_steps - out["production_steps"])
        if not allowance:
            out["reason"] = "portfolio production allowance exhausted"
            break
        lift = representative(spec, group)
        current = certify_cyclic_portfolio(lift, limits=replace(limits.portfolio, max_steps=allowance))
        entry = dict(index=group["maps"][0][0], allowance=allowance, steps=current["steps"],
                     receipt=None, reason=None)
        out["production_steps"] += current["steps"]
        entries.append(entry)
        if current["status"] == "budget_exhausted":
            entry["reason"] = current["reason"]
            out["reason"] = "at least one portfolio retained no parent output"
            continue
        try:
            size = measure_json_data(current, limits=reader.wire)
            if size > room:
                raise JSONLimitExceeded("representative receipts exceed the wire budget")
            checked = inspect_assessment(lift, current, reader, out["reader_usage"])
        except (WorkLimitExceeded, JSONLimitExceeded) as exc:
            entry["reason"] = out["reason"] = str(exc)
            break
        entry["receipt"] = current
        room -= size
        verified.append((group, checked, entry))
    return verified


def _finish(out, counts, ceiling, verified, limits):
    """Allow final JSON metadata to displace a late proof without losing the prefix."""
    while True:
        out.update(aggregate(counts, ceiling, [(group, item) for group, item, _ in verified]))
        try:
            return validate_json_data(out, limits=limits.wire)
        except JSONLimitExceeded as exc:
            if not verified:
                raise
            _, _, removed = verified.pop()
            removed.update(receipt=None, reason=str(exc))
            out["reason"] = str(exc)


def evaluate_domain_coverage(spec, *, cover=None, limits=CoverageLimits()):
    """Assess a verified prefix, retaining complete earlier proofs on a later refusal."""
    out = report(spec, limits)
    try:
        if cover is None:
            cover = cover_cyclic_domain(spec, limits=limits.cover)
            if cover["status"] == "budget_exhausted":
                raise WorkLimitExceeded(cover["reason"])
        validate_json_data(cover, limits=limits.reader.wire)
        cover = deepcopy(cover)
        counts = admit_cover(spec, cover, limits.reader, out["reader_usage"])
        out["cover"] = cover
        if not counts["complete"]:
            out["reason"] = "partial affine coverage"
        ceiling = 2*spec.order
        if counts["size"]:
            bound = certify_divisor_bound(spec, limits=limits.bound)
            if bound["status"] == "bounded":
                try:
                    ceiling = upper_limit(spec, bound, limits.reader, out["reader_usage"])
                    out["bound"] = bound
                except WorkLimitExceeded:
                    # Without a checked divisor word, physical width remains a valid upper.
                    pass
        verified = _attempts(spec, cover["groups"], out, limits)
        return _finish(out, counts, ceiling, verified, limits.reader)
    except (JSONLimitExceeded, WorkLimitExceeded) as exc:
        status, reason = "budget_exhausted", str(exc)
    except (TypeError, ValueError, KeyError) as exc:
        status, reason = "invalid_record", str(exc)
    return {**report(spec, limits), "status": status, "reason": reason,
            "production_steps": out["production_steps"], "reader_usage": out["reader_usage"]}
