"""Bounded syntax and historical accounting checks for the residual batch envelope."""
from dataclasses import fields

from .producer import BinomialResidualLimits
from .workload import ResidualBatchLimits, USAGE_KEYS, add_usage, zero_usage


def require(condition, message):
    if not condition:
        raise ValueError(message)


def keys(data, names):
    return type(data) is dict and len(data) == len(names) and all(k in data for k in names)


def digest_field(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def historical_policy(value):
    require(keys(value, tuple(f.name for f in fields(ResidualBatchLimits))), "invalid historical batch policy")
    policy = value["analysis"]
    require(keys(policy, tuple(f.name for f in fields(BinomialResidualLimits))), "invalid historical analysis policy")
    return ResidualBatchLimits(**{**value, "analysis": BinomialResidualLimits(**policy)})


def counters(value):
    require(keys(value, USAGE_KEYS) and all(type(v) is int and 0 <= v < 2**63 for v in value.values()),
            "invalid residual usage counters")
    return dict(value)


def within(total, limits):
    p = limits.analysis
    require(total["steps"] <= p.max_steps and total["coordinate_steps"] <= p.max_coordinate_steps
            and total["input_sites"] <= p.max_input_sites and total["residual_sites"] <= total["input_sites"],
            "historical work exceeds its declared allowances")


def job_sites(job):
    total = len(job.error.x)+len(job.error.z)
    if job.correction is not None:
        total += len(job.correction.x)+len(job.correction.z)
    return total


def _residual_sites(job):
    # Both tuples were already admitted in the complete external manifest.
    if job.correction is None:
        return job_sites(job)
    common = 0
    for left, right in ((job.error.x, job.correction.x), (job.error.z, job.correction.z)):
        i = j = 0
        while i < len(left) and j < len(right):
            if left[i] == right[j]:
                common += 1
                i += 1
                j += 1
            elif left[i] < right[j]:
                i += 1
            else:
                j += 1
    return job_sites(job)-2*common


def identity(row, ordinal, job):
    require(type(row["ordinal"]) is int and row["ordinal"] == ordinal and type(row["job_digest"]) is str
            and row["job_digest"] == job.digest,
            "batch row does not match the ordinal and digest of its caller-declared job")


def completed_usage(row, actual, arity, total, limits):
    used = counters(row["usage"])
    sites, roots = used["residual_sites"], used["located_vertices"]
    require(all(used[k] == actual[k] for k in ("input_sites", "residual_sites")),
            "row site counters differ from the bound physical inputs")
    require(used["steps"] == 0 and roots <= 2*sites, "invalid prepared cochain row charges")
    if row["classification"] == "detectable":
        require(roots == 0, "open residual has a reported logical location")
        coordinates = arity*sites
    else:
        coordinates = arity*(2*sites+roots)
    require(used["coordinate_steps"] == coordinates, "inconsistent reported sparse coordinate charges")
    add_usage(total, used)
    within(total, limits)


def terminal_usage(stop, ordinal, job, arity, total, limits):
    require(keys(stop, ("ordinal", "job_digest", "kind", "reason", "usage")),
            "a stopped batch needs exactly one terminal marker")
    identity(stop, ordinal, job)
    require(type(stop["reason"]) is str and bool(stop["reason"]), "missing historical stop reason")
    used = counters(stop["usage"])
    if stop["kind"] == "case_limit":
        require(ordinal == limits.max_cases and used == zero_usage(), "invalid historical case-limit marker")
    elif stop["kind"] == "budget_exhausted":
        require(ordinal < limits.max_cases, "an attempted job exceeds the declared case limit")
        count = job_sites(job)
        if count > limits.analysis.max_input_sites-total["input_sites"]:
            require(used == zero_usage(), "input-layout refusal cannot report processing the job")
        else:
            # At most two incident vertices require location per sector edge.
            # These are necessary conditions on a partial report, not a replay of the old loop.
            sites = used["residual_sites"]
            room = limits.analysis.max_coordinate_steps-total["coordinate_steps"]
            require(used["steps"] == 0 and used["input_sites"] == count and sites == _residual_sites(job) and
                    used["located_vertices"] <= 2*sites and used["coordinate_steps"] % arity == 0
                    and used["coordinate_steps"] == (room//arity)*arity and room < 4*arity*sites,
                    "terminal work refusal is incompatible with the remaining allowance")
    else:
        raise ValueError("unknown batch terminal marker")
    add_usage(total, used)
    within(total, limits)
