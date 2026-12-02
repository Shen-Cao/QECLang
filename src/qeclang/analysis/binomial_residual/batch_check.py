"""Independent Euler inspection of a source-bound, ordered residual workload."""
from qeclang.algebra.polynomial import WorkLimitExceeded
from qeclang.constructions import LiftedProduct
from .batch_accounting import (completed_usage, counters, digest_field, historical_policy,
                               identity, job_sites, keys, require, terminal_usage, within)
from .check import _same
from .prepared_check import FACT_FIELDS, prepare_binomial_residual_reader
from .workload import BATCH_SCHEMA, ResidualBatchLimits, add_usage, admit_workload, remaining, zero_usage


_FIELDS = ("schema", "status", "reason", "source", "distance_certificate", "workload_digest", "declared_jobs",
           "basis", "limits", "preparation_usage", "usage", "rows", "stop")
_ROW = ("ordinal", "job_digest", *FACT_FIELDS, "usage")


def _setup_refusal(record):
    require(record["status"] in ("budget_exhausted", "invalid_record", "unsupported")
            and type(record["reason"]) is str and bool(record["reason"])
            and (record["source"] is None or digest_field(record["source"])),
            "invalid batch preparation or admission refusal")
    require(record["rows"] == [] and all(record[key] is None for key in (
        "distance_certificate", "basis", "stop", "workload_digest", "declared_jobs")),
        "batch refusal contains an unbound partial result")


def _header(receipt, lift, workload, limits, result):
    require(keys(receipt, _FIELDS) and receipt["schema"] == BATCH_SCHEMA, "invalid residual batch envelope")
    historical = historical_policy(receipt["limits"])
    reported_setup = counters(receipt["preparation_usage"])
    require(all(v == 0 for k, v in reported_setup.items() if k != "steps"),
            "batch setup cannot report processing a job")
    within(reported_setup, historical)
    reported_total = counters(receipt["usage"])
    within(reported_total, historical)
    if receipt["status"] not in ("complete", "stopped"):
        _setup_refusal(receipt)
        require(reported_total == reported_setup, "unprepared batch reports additional work")
        result.update(status="no_evidence", reason="no source-bound case results retained")
        return None
    require(receipt["reason"] is None and digest_field(receipt["source"]) and digest_field(receipt["workload_digest"])
            and type(receipt["declared_jobs"]) is int and receipt["declared_jobs"] >= 0
            and type(receipt["rows"]) is list, "invalid source, workload, count or rows")
    source = prepare_binomial_residual_reader(lift, receipt["distance_certificate"], limits=limits.analysis)
    result["preparation_usage"] = source.usage
    add_usage(result["usage"], source.usage)
    if source.status == "budget_exhausted":
        raise WorkLimitExceeded(source.reason)
    require(source.status == "prepared", source.reason or "invalid structural evidence")
    ctx = source.context
    require(receipt["source"] == ctx.source and _same(receipt["basis"], [list(v) for v in ctx.basis]),
            "batch source or HNF differs from independent preparation")
    admitted = admit_workload(workload, source=ctx.source, n=ctx.n, limits=limits)
    count = len(admitted.jobs)
    require(receipt["workload_digest"] == admitted.digest and receipt["declared_jobs"] == count,
            "batch differs from the caller's complete ordered workload")
    require(count <= historical.max_declared_jobs and admitted.declared_sites <= historical.max_declared_sites
            and ctx.n.bit_length() <= historical.analysis.max_integer_bits
            and len(lift.a.orders) <= historical.analysis.max_factors,
            "historical policy could not admit the source or complete workload")
    require(reported_setup["steps"] == ctx.cochain_setup_steps,
            "reported producer preparation disagrees with the bound proof, factor visits and section")
    produced = len(receipt["rows"])
    require(produced <= historical.max_cases, "batch exceeds the reported attempt ceiling")
    if receipt["status"] == "complete":
        require(produced == count and receipt["stop"] is None, "complete batch has missing or extra cases")
    else:
        require(produced < count and type(receipt["stop"]) is dict, "stopped batch needs an unprocessed next job")
    result.update(source=ctx.source, basis=[list(v) for v in ctx.basis], workload_digest=admitted.digest,
                  declared_jobs=count)
    return ctx, admitted.jobs, historical, reported_setup, reported_total


def check_residual_batch(lift, expected_workload, receipt, *, limits=ResidualBatchLimits(), allow_prefix=False):
    """Verify results in caller-declared order, preparing the Euler chart exactly once.

    Only complete coverage earns checked. An explicit producer stop can earn
    checked_prefix when allowed. On any reader refusal or invalid record,
    verified_count and classification_counts describe only rows already checked.
    Usage includes independent structural preparation and any failed reader
    attempt. Historical work counters are reconciled as declarations; a stop
    marker supplies no scientific fact for its job.
    """
    if (not isinstance(lift, LiftedProduct) or not isinstance(limits, ResidualBatchLimits)
            or type(allow_prefix) is not bool):
        raise TypeError("expected a LiftedProduct, ResidualBatchLimits and a boolean allow_prefix")
    result = dict(schema="qeclang.binomial_residual_batch_inspection.v1", status="invalid_record", reason=None,
                  source=None, basis=None, workload_digest=None, declared_jobs=None,
                  verified_count=0, classification_counts=dict(stabilizer=0, logical=0, detectable=0),
                  preparation_usage=zero_usage(), usage=zero_usage(), historical_stop=None)
    try:
        admitted = _header(receipt, lift, expected_workload, limits, result)
        if admitted is None:
            return result
        ctx, jobs, old_policy, accumulated, expected_total = admitted
        arity = len(lift.a.orders)
        for i, row in enumerate(receipt["rows"]):
            if i >= limits.max_cases:
                raise WorkLimitExceeded("batch reader reached max_cases")
            require(keys(row, _ROW), "invalid compact result fields")
            job = jobs[i]
            identity(row, i, job)
            policy = remaining(limits, result["usage"])
            if job_sites(job) > policy.max_input_sites:
                raise WorkLimitExceeded("batch reader exceeds aggregate max_input_sites")
            error, correction = job.inputs()
            checked = ctx.check(error, {k: row[k] for k in FACT_FIELDS}, correction=correction, limits=policy)
            add_usage(result["usage"], checked["usage"])
            if checked["status"] == "budget_exhausted":
                raise WorkLimitExceeded(checked["reason"])
            require(checked["status"] == "checked", checked["reason"] or "invalid compact physical result")
            completed_usage(row, checked["usage"], arity, accumulated, old_policy)
            result["classification_counts"][checked["classification"]] += 1
            result["verified_count"] += 1
        if receipt["status"] == "stopped":
            i = result["verified_count"]
            stop = receipt["stop"]
            terminal_usage(stop, i, jobs[i], arity, accumulated, old_policy)
        require(accumulated == expected_total, "aggregate work differs from setup, rows and terminal marker")
        if receipt["status"] == "complete":
            result["status"] = "checked"
        else:
            result.update(status="checked_prefix" if allow_prefix else "incomplete",
                          historical_stop={k: stop[k] for k in ("ordinal", "job_digest", "kind")})
    except WorkLimitExceeded as exc:
        result.update(status="budget_exhausted", reason=str(exc))
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        result.update(status="invalid_record", reason=str(exc))
    return result


__all__ = ["check_residual_batch"]
