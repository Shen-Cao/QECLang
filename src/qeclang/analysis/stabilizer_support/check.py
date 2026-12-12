"""Reconstruct the complete minimum support spectrum under independent limits."""
from dataclasses import fields

from qeclang.algebra.polynomial import WorkLimitExceeded
from ..certificate_io import presentation_fingerprint
from .model import (ATTRIBUTES, SupportLimits, admit, basis_work, charge, conclusion, result,
                    summary_work, usage)
from .replay import replay_profile


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _keys(value, expected):
    return type(value) is dict and len(value) == len(expected) and all(k in value for k in expected)


def _same(actual, expected):
    """Compare a bounded expected list tree, distinguishing booleans from counts."""
    if type(actual) is not type(expected):
        return False
    if type(expected) is list:
        return len(actual) == len(expected) and all(_same(x, y) for x, y in zip(actual, expected))
    return actual == expected


def _header(receipt, compare, limits):
    base = result(limits, compare=compare)
    _require(_keys(receipt, base) and receipt["schema"] == base["schema"]
             and receipt["scope"] == base["scope"], "invalid stabilizer support envelope")
    policy, used = receipt["limits"], receipt["usage"]
    _require(_keys(policy, tuple(f.name for f in fields(SupportLimits))) and _keys(used, usage()),
             "invalid historical budget fields")
    historical = SupportLimits(**policy)
    _require(all(type(v) is int and 0 <= v <= policy["max_" + key] for key, v in used.items()
                 if key != "peak_table_entries") and type(used["peak_table_entries"]) is int
             and used["peak_table_entries"] == 0, "invalid producer work counters")
    if receipt["status"] == "budget_exhausted":
        facts = ("left", "right") if compare else ATTRIBUTES
        _require(type(receipt["reason"]) is str and receipt["reason"]
                 and all(receipt[k] is None for k in facts), "refusal contains a support claim")
        return None
    if compare:
        _require(receipt["status"] in ("inequivalent", "unresolved"), "invalid support comparison status")
    else:
        _require(receipt["status"] == "certified" and receipt["reason"] is None, "missing support evidence")
    return historical


def _profile(code, supplied, limits, used, historical):
    method = admit(code, limits)
    try:
        admit(code, historical)
    except WorkLimitExceeded as exc:
        raise ValueError("source exceeds the declared producer shape limits") from exc
    charge(limits, used, "steps", 1)
    source = presentation_fingerprint(code)
    _require(supplied["source"] == source and supplied["method"] == method
             and _same(supplied["n"], code.n), "different stabilizer presentation or method")
    actual = replay_profile(code, limits, used)
    _require(len(actual["supports"]) <= historical.max_supports,
             "minimum support count exceeds historical limit")
    _require(all(_same(supplied[key], value) for key, value in actual.items()),
             "incorrect or incomplete minimum stabilizer support profile")
    return dict(source=source, method=method, **actual)


def _read(codes, receipt, limits):
    compare = len(codes) == 2
    out = result(limits, compare=compare, inspect=True)
    used = out["usage"]
    try:
        historical = _header(receipt, compare, limits)
        if historical is None:
            return {**out, "status": "no_evidence", "reason": "no complete support data retained"}
        if compare:
            _require(all(_keys(receipt[side], ATTRIBUTES) for side in ("left", "right")),
                     "missing comparison profiles")
            left = _profile(codes[0], receipt["left"], limits, used, historical)
            right = _profile(codes[1], receipt["right"], limits, used, historical)
            status, criterion = conclusion(left, right)
            _require(receipt["status"] == status and receipt["reason"] == criterion,
                     "comparison conclusion differs from the verified invariants")
            facts = dict(left=left, right=right, criterion=criterion)
        else:
            status = "certified"
            facts = _profile(codes[0], receipt, limits, used, historical)
        _require(all(used[key] == receipt["usage"][key] for key in ("words", "pairs")),
                 "historical word or pair count differs from the complete traversal")
        profiles = (left, right) if compare else (facts,)
        expected = sum(basis_work(code) + summary_work(len(profile["supports"]))
                       for code, profile in zip(codes, profiles, strict=True))
        _require(expected == receipt["usage"]["steps"], "inconsistent producer work")
        out.update(status="checked", result_status=status, **facts)
    except WorkLimitExceeded as exc:
        out.update(status="budget_exhausted", reason=str(exc))
    except (ValueError, TypeError, KeyError) as exc:
        out.update(reason=str(exc))
    return out


def check_support_profile(code, receipt, *, limits=SupportLimits()):
    """Rebuild the minimum-weight support classes from the supplied code."""
    return _read((code,), receipt, limits)


def check_support_comparison(left, right, receipt, *, limits=SupportLimits()):
    """Check both profiles. A match leaves equivalence unresolved."""
    return _read((left, right), receipt, limits)
