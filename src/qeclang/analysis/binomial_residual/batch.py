"""Classify the ordered prefix of an independently declared residual workload."""
from dataclasses import asdict

from qeclang.algebra.polynomial import WorkLimitExceeded
from .prepared import prepare_binomial_residual
from .workload import BATCH_SCHEMA, ResidualBatchLimits, add_usage, admit_workload, remaining, zero_usage

ROW_FACTS = ("weight", "syndrome", "classification", "logical_components")


def run_residual_batch(lift, certificate, workload, *, limits=ResidualBatchLimits()):
    """Prepare once and classify in order until completion or the first work refusal.

    The entire caller-supplied workload is bound before any scientific rows
    are released. Admission caps govern the complete manifest. The case,
    arithmetic, processed-site and coordinate caps govern processing its prefix.
    """
    if not isinstance(limits, ResidualBatchLimits):
        raise TypeError("expected ResidualBatchLimits")
    total = zero_usage()
    result = dict(schema=BATCH_SCHEMA, status="invalid_record", reason=None, source=None,
                  distance_certificate=None, workload_digest=None, declared_jobs=None,
                  basis=None, limits=asdict(limits), preparation_usage=zero_usage(), usage=total,
                  rows=[], stop=None)
    preparation = prepare_binomial_residual(lift, certificate, limits=limits.analysis)
    result.update(source=preparation.source, preparation_usage=preparation.usage)
    add_usage(total, preparation.usage)
    if preparation.status != "prepared":
        result.update(status=preparation.status, reason=preparation.reason)
        return result
    context = preparation.context
    try:
        admitted = admit_workload(workload, source=context.source, n=context.n, limits=limits)
    except WorkLimitExceeded as error:
        return {**result, "status": "budget_exhausted", "reason": str(error)}
    except (ValueError, TypeError) as error:
        return {**result, "reason": str(error)}
    result.update(distance_certificate=context.distance_certificate, basis=[list(v) for v in context.basis],
                  declared_jobs=len(admitted.jobs), workload_digest=admitted.digest)
    for ordinal, job in enumerate(admitted.jobs):
        identity = {"ordinal": ordinal, "job_digest": job.digest}
        if ordinal == limits.max_cases:
            result.update(status="stopped", stop={**identity, "kind": "case_limit", "usage": zero_usage(),
                          "reason": "batch reached its maximum number of case attempts"})
            return result
        error, correction = job.inputs()
        row = context.classify(error, correction=correction, limits=remaining(limits, total))
        add_usage(total, row["usage"])
        if row["status"] == "budget_exhausted":
            result.update(status="stopped", stop={**identity, "kind": "budget_exhausted",
                          "reason": row["reason"], "usage": row["usage"]})
            return result
        if row["status"] != "checked":
            raise ArithmeticError("admitted residual job did not produce a classification or work refusal")
        result["rows"].append({**identity, **{key: row[key] for key in ROW_FACTS}, "usage": row["usage"]})
    result["status"] = "complete"
    return result


__all__ = ["ResidualBatchLimits", "run_residual_batch"]
