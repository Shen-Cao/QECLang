"""Resumable proof-scored searches over scalar cyclic construction representatives."""
from contextlib import closing
from dataclasses import asdict, dataclass, field, replace
import json

from qeclang.constructions.cyclic_affine import AffineLimits, canonical_cyclic, check_cyclic_action
from qeclang.constructions.records import canonical_json, digest, fingerprint, to_dict
from qeclang.provenance import runtime_provenance
from qeclang.workflow import ExecutionLimits, InspectionLimits
from qeclang.workflow.import_artifact import ImportLimits
from qeclang.workflow.json_input import JSONLimits
from . import checked_study_storage as storage
from .assessment import AssessmentLimits
from .checked_score import evaluate_representative
from .study import _candidate, _proposal


@dataclass(frozen=True)
class CheckedStudyConfig:
    lift: int
    terms: int
    seed: int = 0
    strategy: str = "random"
    restart_interval: int = 10
    identity: str = "affine"
    max_trials: int = 10_000
    max_evaluations: int = 1_000
    max_total_exclusion_steps: int = 10_000_000
    max_proposal_sites: int = 100_000
    max_lift_comparison_units: int = 1_000_000
    max_storage_bytes: int = 128_000_000
    max_score_bytes: int = 8_000_000
    max_frontier: int = 100
    assessment: AssessmentLimits = field(default_factory=AssessmentLimits)
    affine: AffineLimits = field(default_factory=AffineLimits)

    def __post_init__(self):
        for key in ("lift", "terms", "restart_interval", "max_trials", "max_evaluations",
                    "max_total_exclusion_steps", "max_proposal_sites", "max_lift_comparison_units",
                    "max_storage_bytes", "max_score_bytes", "max_frontier"):
            value = getattr(self, key)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{key} must be a nonnegative SQLite integer")
        if type(self.seed) is not int or self.seed.bit_length() > 4096:
            raise ValueError("seed must be a portable integer")
        if not 1 <= self.lift <= self.max_proposal_sites or self.terms > self.lift:
            raise ValueError("lift/term count exceeds proposal domain")
        if self.restart_interval < 1 or self.strategy not in ("random", "mutate"):
            raise ValueError("invalid proposal strategy or restart_interval")
        if self.identity not in ("description", "affine"):
            raise ValueError("identity must be description or affine")
        if not isinstance(self.assessment, AssessmentLimits) or not isinstance(self.affine, AffineLimits):
            raise TypeError("expected AssessmentLimits and AffineLimits")


def assessment_from_dict(data):
    policy = dict(data)
    inspector = dict(policy["inspection"])
    inspector["record"] = JSONLimits(**inspector["record"])
    inspector["artifacts"] = ImportLimits(**inspector["artifacts"])
    policy["inspection"] = InspectionLimits(**inspector)
    policy["execution"] = ExecutionLimits(**policy["execution"])
    return AssessmentLimits(**policy)


def config_from_dict(data):
    """Recover the nested execution and admission policies of a checked study."""
    result = CheckedStudyConfig(**{**data, "affine": AffineLimits(**data["affine"]),
                                  "assessment": assessment_from_dict(data["assessment"])})
    if canonical_json(asdict(result)) != canonical_json(data):
        raise ValueError("study configuration is incomplete or noncanonical")
    return result


def recognize_candidate(lift, config):
    """Return the evaluation subject only after checking the raw support action."""
    raw = fingerprint(lift)
    report = {"mode": config.identity, "source": raw, "status": "verified", "reason": None,
              "canonical_key": None, "action": None, "representative": raw,
              "canonical_steps": 0, "verification_steps": 0}
    if config.identity == "description":
        return lift, report
    normal = canonical_cyclic(lift, limits=config.affine)
    report.update(canonical_steps=normal["steps"], representative=None, status="unresolved")
    if normal["status"] != "canonical":
        return None, {**report, "reason": normal["reason"]}
    supports = normal["canonical_supports"]
    rep = _candidate(supports["a"], supports["b"], config.lift)
    remaining = replace(config.affine, max_steps=config.affine.max_steps-normal["steps"])
    checked = check_cyclic_action(lift, rep, normal["action"], limits=remaining)
    report["verification_steps"] = checked["steps"]
    if checked["status"] == "invalid_action":
        raise ArithmeticError("normalizer produced an invalid cyclic action")
    if checked["status"] != "verified":
        return None, {**report, "reason": checked["reason"]}
    report.update(status="verified", action=normal["action"], canonical_key=normal["canonical_key"],
                  representative=fingerprint(rep))
    return rep, report


def _bounded_text(record, limit):
    """Encode admitted proof data up to the available canonical JSON bytes."""
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    chunks, total = [], 0
    for chunk in encoder.iterencode(record):
        total += len(chunk)
        if total > limit:
            return None
        chunks.append(chunk)
    return "".join(chunks)


def _take_trial(db, config, counts, *, history=None, schema=storage.SCHEMA):
    work_field = storage.work_field(schema)
    trial, evaluations, spent, occupied = counts
    if history is None:
        history = storage.best_parent(db) if config.strategy == "mutate" and trial % config.restart_interval else ()
    lift, proposal = _proposal(config, trial, history)
    rep, identity = recognize_candidate(lift, config)
    raw, fp = identity["source"], identity["representative"]
    repeat = db.execute("SELECT 1 FROM checked_trials WHERE raw=? LIMIT 1", (raw,)).fetchone() is not None
    manifest = None if rep is None else to_dict(rep)
    payload = canonical_json({"proposal": proposal, "identity": identity, "representative": manifest})
    size = len(payload)
    remaining = config.max_storage_bytes - occupied - size
    if remaining < 0:
        return False
    first = None
    new = steps = 0
    status = "identity_refused"
    if rep is not None:
        rep_text = canonical_json(manifest)
        existing = db.execute("SELECT first_trial,manifest FROM checked_evaluations WHERE fingerprint=?",
                              (fp,)).fetchone()
        if existing is not None:
            if rep_text != existing[1]:
                raise ValueError("cached representative manifest mismatch")
            status, first = "cached", existing[0]
        elif evaluations >= config.max_evaluations:
            status = "evaluation_limit"
        else:
            if schema == storage.PORTFOLIO_SCHEMA:
                allowance = min(config.portfolio.max_steps, config.max_total_steps - spent)
            else:
                allowance = min(config.assessment.max_exclusion_steps, config.max_total_exclusion_steps - spent)
            if allowance < 0:
                raise ValueError("recorded production exceeds the study allowance")
            refusal = {"status": "storage_limit", "objective": None, "k": None, "pauli": None, "representative": fp,
                       "stage": "storage", "reason": "retained proof exceeds storage allowance",
                       work_field: allowance}
            # Reserve enough bytes to persist an ineligible result and its producer spend.
            room = remaining - len(rep_text)
            if room < len(canonical_json(refusal)):
                return False
            if schema == storage.PORTFOLIO_SCHEMA:
                from .portfolio_study.score import evaluate_portfolio_representative
                score = evaluate_portfolio_representative(rep, limits=replace(config.portfolio, max_steps=allowance))
            else:
                score = evaluate_representative(rep, limits=replace(config.assessment, max_exclusion_steps=allowance),
                                                max_lift_comparison_units=config.max_lift_comparison_units)
            steps = score[work_field]
            if (type(steps) is not int or not 0 <= steps <= allowance or
                    score["representative"] != fp or (score["objective"] is not None) != (score["status"] == "scored")):
                raise ArithmeticError("representative score violates its declaration or work budget")
            text = _bounded_text(score, min(config.max_score_bytes, room))
            if text is None:
                score = {**refusal, work_field: steps}
                text = canonical_json(score)
            storage.insert_score(db, trial, fp, rep_text, score, text, allowance, schema=schema)
            size += len(rep_text) + len(text)
            new, first, status = 1, trial, "evaluated"
    storage.insert_trial(db, trial, raw, fp, first, repeat, status, payload, new, steps, size)
    return True


def study_metadata(config, runtime):
    settings = asdict(config)
    return {"schema": storage.SCHEMA, "config": settings, "config_fingerprint": digest(settings),
            "provenance": {**runtime, "proposal_algorithm": "cyclic-scalar-fixed-support.v1",
                           "evaluation_algorithm": "checked-representative.v1"}}


def run_checked_study(path, config: CheckedStudyConfig, *, target_trials: int):
    """Reach a total proposal count within aggregate work and JSON storage limits.

    Each committed trial retains the actual proposal and identity decision. A
    cached assessment belongs to the representative recorded in the trial.
    An oversized proof becomes an unscored storage refusal with recorded work.
    SQLite pages/indices, scalar columns and fixed metadata are outside the
    cumulative JSON payload count. Interrupted uncommitted attempts roll back.
    """
    if not isinstance(config, CheckedStudyConfig):
        raise TypeError("config must be CheckedStudyConfig")
    if type(target_trials) is not int or not 0 <= target_trials <= config.max_trials:
        raise ValueError("target_trials must lie within max_trials")
    meta = study_metadata(config, runtime_provenance())
    return _run_trials(path, config, meta, target_trials)


def _run_trials(path, config, meta, target_trials):
    """Commit each raw proposal, checked score and budget update atomically."""
    with closing(storage.connect(path)) as db:
        storage.initialize(db, meta)
        while True:
            db.execute("BEGIN IMMEDIATE")
            try:
                counts = storage.totals(db)
                if counts[0] >= target_trials:
                    return storage.summary(db, meta, stop_reason="target_reached", max_frontier=config.max_frontier)
                if not _take_trial(db, config, counts, schema=meta["schema"]):
                    return storage.summary(db, meta, stop_reason="storage_limit", max_frontier=config.max_frontier)
                db.commit()
            except BaseException:
                db.rollback()
                raise


def read_checked_study(path, *, max_frontier=100):
    """Read a compact historical summary in one snapshot."""
    return _summary(path, max_frontier, storage.SCHEMA)


def _summary(path, max_frontier, schema):
    if type(max_frontier) is not int or not 0 <= max_frontier < 2**63:
        raise ValueError("max_frontier must be a nonnegative SQLite integer")
    with storage.snapshot(path) as db:
        meta = storage.metadata(db, schema=schema)
        return storage.summary(db, meta, stop_reason="snapshot",
                               max_frontier=min(max_frontier, meta["config"]["max_frontier"]))


def read_checked_trial(path, trial, *, max_bytes=10_000_000):
    """Read one saved decision and its representative's proof under a shared byte cap.

    Returned records are historical inputs to independent trajectory and score inspection.
    """
    return _trial(path, trial, max_bytes, storage.SCHEMA)


def _trial(path, trial, max_bytes, schema):
    if type(max_bytes) is not int or max_bytes < 0:
        raise ValueError("max_bytes must be a nonnegative integer")
    with storage.snapshot(path) as db:
        meta = storage.metadata(db, max_bytes=max_bytes, schema=schema)
        size = db.execute("SELECT length(CAST(payload AS BLOB)) FROM checked_metadata WHERE id=1").fetchone()[0]
        row = storage.stored_trial(db, trial, max_bytes=max_bytes-size, schema=schema)
    return {**row, "config": meta["config"], "config_fingerprint": meta["config_fingerprint"],
            "provenance": meta["provenance"], "selected_bytes": size+row["selected_bytes"]}


__all__ = ["CheckedStudyConfig", "run_checked_study", "read_checked_study", "read_checked_trial"]
