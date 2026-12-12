"""Transactional fixed-support search with an explicit portfolio work allowance."""
from dataclasses import asdict

from qeclang.constructions.records import digest
from qeclang.provenance import runtime_provenance
from ..checked_study import _run_trials, _summary, _trial
from ..checked_study_storage import PORTFOLIO_SCHEMA
from .model import EVALUATOR, PortfolioStudyConfig


def run_portfolio_study(path, config, *, target_trials):
    """Commit proposals and their verified representative scores up to target_trials.

    Production steps cover all attempts, including discarded certificates. Affine
    identification, workflow execution and independent verification are separate.
    """
    if not isinstance(config, PortfolioStudyConfig):
        raise TypeError("expected PortfolioStudyConfig")
    if type(target_trials) is not int or not 0 <= target_trials <= config.max_trials:
        raise ValueError("target_trials must lie within max_trials")
    settings = asdict(config)
    meta = {"schema": PORTFOLIO_SCHEMA, "config": settings, "config_fingerprint": digest(settings),
            "provenance": {**runtime_provenance(), "proposal_algorithm": "cyclic-scalar-fixed-support.v1",
                           "evaluation_algorithm": EVALUATOR}}
    return _run_trials(path, config, meta, target_trials)


def read_portfolio_study(path, *, max_frontier=100):
    """Read the stored frontier without rerunning the scientific audit."""
    return _summary(path, max_frontier, PORTFOLIO_SCHEMA)


def read_portfolio_trial(path, trial, *, max_bytes=10_000_000):
    """Read the proposal, affine decision and original representative evidence."""
    return _trial(path, trial, max_bytes, PORTFOLIO_SCHEMA)
