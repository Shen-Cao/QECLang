"""Independent trajectory audit for portfolio-based selection and cache decisions."""
from dataclasses import replace
import sqlite3

from qeclang.constructions.records import canonical_json
from qeclang.provenance import runtime_provenance
from qeclang.workflow.json_input import JSONLimitExceeded
from .. import checked_study_storage as storage
from ..checked_study_audit import _audit, _require
from ..refinement_evidence import remaining_inspection
from .model import PortfolioReplayLimits


def check_score(rep, row, used, limits, config):
    """Inspect one distinct retained representative under remaining reader quotas."""
    from .score import inspect_portfolio_representative

    available = min(config.portfolio.max_steps, config.max_total_steps - used["historical_production_steps"])
    score, spent = row["score"], row["evaluation_steps"]
    _require(row["effective_production_steps"] == available and type(spent) is int and 0 <= spent <= available,
             "portfolio evaluation exceeds its historical production allowance")
    if score["status"] == "storage_limit":
        refusal = {"status": "storage_limit", "stage": "storage", "k": None, "pauli": None,
                   "reason": "retained proof exceeds storage allowance", "objective": None,
                   "representative": row["representative_fingerprint"], "production_steps": spent}
        _require(canonical_json(score) == canonical_json(refusal), "invalid unscored storage refusal")
        objective = None
    else:
        historical = replace(config.portfolio, max_steps=available)
        review = inspect_portfolio_representative(rep, score, historical=historical,
                    limits=remaining_inspection(limits.inspection, used), program_limits=limits.program)
        for key, amount in review["reader_usage"].items():
            used["workflow"][key] = used["workflow"].get(key, 0) + amount
        if review["reader_status"] == "budget_exhausted":
            raise JSONLimitExceeded(review["reason"])
        _require(review["reader_status"] == "checked", review["reason"] or "invalid portfolio score")
        _require(review["status"] == row["evaluation_status"], "indexed eligibility disagrees with the proof")
        objective = review["objective"]
    _require(canonical_json(objective) == canonical_json(row["objective"]),
             "indexed objective differs from the verified portfolio score")
    used["historical_production_steps"] += spent
    return objective


def audit_portfolio_study(path, *, limits=PortfolioReplayLimits()):
    """Regenerate proposals and parent decisions, inspecting each unique score once."""
    if not isinstance(limits, PortfolioReplayLimits):
        raise TypeError("expected PortfolioReplayLimits")
    usage = dict(selected_bytes=0, proposal_sites=0, affine_steps=0,
                 historical_production_steps=0, workflow={})
    result = dict(schema="qeclang.cyclic_portfolio_study_audit.v1", status="invalid_record",
                  reason=None, at_trial=None, verified_trials=0, verified_evaluations=0,
                  best_parent=None, reader=runtime_provenance(), reader_usage=usage)
    try:
        with storage.snapshot(path) as db:
            _audit(db, limits, result, schema=storage.PORTFOLIO_SCHEMA)
    except JSONLimitExceeded as exc:
        result.update(status="budget_exhausted", reason=str(exc))
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error) as exc:
        result.update(reason=str(exc))
    return result
