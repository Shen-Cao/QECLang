"""Atomic SQLite parent selections and bounded comparison receipts."""
from contextlib import closing, contextmanager
from hashlib import sha256

from qeclang.constructions.records import canonical_json, digest
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, loads_json
from . import checked_study_storage as base

SCHEMA = "qeclang.feedback_cyclic_study.v1"
SQL = {
    **base.SQL,
    "feedback_metadata": """CREATE TABLE feedback_metadata (
        id INTEGER PRIMARY KEY CHECK(id=1),payload TEXT NOT NULL)""",
    "feedback_totals": """CREATE TABLE feedback_totals (
        id INTEGER PRIMARY KEY CHECK(id=1),winner_trial INTEGER,comparisons INTEGER NOT NULL,
        steps INTEGER NOT NULL,receipt_bytes INTEGER NOT NULL,
        FOREIGN KEY(winner_trial) REFERENCES checked_evaluations(first_trial))""",
    "feedback_events": """CREATE TABLE feedback_events (
        trial INTEGER PRIMARY KEY,incumbent_before INTEGER,winner_after INTEGER,reason TEXT NOT NULL,
        comparison_status TEXT,decision TEXT,allowance INTEGER,steps INTEGER NOT NULL,
        receipt TEXT,receipt_digest TEXT,receipt_bytes INTEGER NOT NULL,
        FOREIGN KEY(trial) REFERENCES checked_trials(trial),
        FOREIGN KEY(incumbent_before) REFERENCES checked_evaluations(first_trial),
        FOREIGN KEY(winner_after) REFERENCES checked_evaluations(first_trial))""",
}


@contextmanager
def snapshot(path):
    with closing(base.connect(path, readonly=True)) as db:
        db.execute("BEGIN")
        if not base._exists(db, SQL):
            raise ValueError("missing feedback study schema")
        yield db


def metadata(db, *, max_bytes=64_000):
    row = db.execute("SELECT length(CAST(payload AS BLOB)) FROM feedback_metadata WHERE id=1").fetchone()
    if row is None:
        raise ValueError("missing feedback metadata")
    if row[0] > max_bytes:
        raise JSONLimitExceeded("feedback policy metadata exceeds max_bytes")
    text, = db.execute("SELECT payload FROM feedback_metadata WHERE id=1").fetchone()
    meta = loads_json(text, limits=JSONLimits(max_bytes=max_bytes, max_integer_bits=4096))
    if (type(meta) is not dict or canonical_json(meta) != text or meta.get("schema") != SCHEMA
            or digest(meta.get("policy")) != meta.get("policy_fingerprint")):
        raise ValueError("invalid feedback policy binding")
    return meta


def initialize(db, study, meta):
    db.execute("BEGIN IMMEDIATE")
    try:
        if base._exists(db, SQL):
            if metadata(db) != meta or base.metadata(db) != study:
                raise ValueError("feedback study policy, configuration or provenance mismatch")
        else:
            for statement in SQL.values():
                db.execute(statement)
            db.execute("INSERT INTO checked_metadata VALUES (1,?)", (canonical_json(study),))
            db.execute("INSERT INTO checked_totals VALUES (1,0,0,0,0)")
            db.execute("INSERT INTO feedback_metadata VALUES (1,?)", (canonical_json(meta),))
            db.execute("INSERT INTO feedback_totals VALUES (1,NULL,0,0,0)")
        db.commit()
    except BaseException:
        db.rollback()
        raise


def totals(db):
    row = db.execute("""SELECT winner_trial,comparisons,steps,receipt_bytes FROM feedback_totals
        WHERE id=1 AND typeof(winner_trial) IN ('integer','null') AND typeof(comparisons)='integer'
        AND typeof(steps)='integer' AND typeof(receipt_bytes)='integer'""").fetchone()
    if row is None or any(n is not None and n < 0 for n in row):
        raise ValueError("invalid feedback totals")
    return row


def insert_event(db, event, receipt_text):
    size = len(receipt_text) if receipt_text is not None else 0
    checksum = sha256(receipt_text.encode("ascii")).hexdigest() if receipt_text is not None else None
    fields = ("trial", "incumbent_before", "winner_after", "reason", "comparison_status", "decision", "allowance", "steps")
    db.execute("INSERT INTO feedback_events VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (*[event[k] for k in fields], receipt_text, checksum, size))
    db.execute("""UPDATE feedback_totals SET winner_trial=?,comparisons=comparisons+?,
        steps=steps+?,receipt_bytes=receipt_bytes+? WHERE id=1""",
               (event["winner_after"], int(event["comparison_status"] is not None), event["steps"], size))


def stored_event(db, trial, *, max_bytes, include_receipt=True):
    if type(trial) is not int or not 0 <= trial < 2**63:
        raise ValueError("trial must be a nonnegative SQLite integer")
    limits = JSONLimits(max_bytes=max_bytes, max_payload_items=8_000_000, max_integer_bits=4096)
    texts = ("reason", "comparison_status", "decision", "receipt_digest") + (("receipt",) if include_receipt else ())
    sizes = "+".join("coalesce(length(CAST("+key+" AS BLOB)),0)" for key in texts)
    ints = ("incumbent_before", "winner_after", "allowance", "steps", "receipt_bytes")
    numeric = " AND ".join("typeof("+key+") IN ('integer','null')" for key in ints)
    row = db.execute("SELECT "+sizes+",("+numeric+"),coalesce(length(CAST(receipt AS BLOB)),0),receipt_bytes "
                     "FROM feedback_events WHERE trial=?", (trial,)).fetchone()
    if row is None:
        raise KeyError(f"missing feedback event for trial {trial}")
    if not row[1] or row[2] != row[3]:
        raise ValueError("invalid feedback event numeric fields or receipt size")
    if row[0] > max_bytes:
        raise JSONLimitExceeded("feedback event exceeds max_bytes")
    keys = ("trial", "incumbent_before", "winner_after", "reason", "comparison_status", "decision", "allowance",
            "steps", "receipt_digest", "receipt_bytes")
    data = dict(zip(keys, db.execute("SELECT "+",".join(keys)+" FROM feedback_events WHERE trial=?",
                                    (trial,)).fetchone()))
    receipt = None
    if include_receipt:
        text, = db.execute("SELECT receipt FROM feedback_events WHERE trial=?", (trial,)).fetchone()
        if text is not None:
            receipt = loads_json(text, limits=limits)
            if canonical_json(receipt) != text or digest(receipt) != data["receipt_digest"]:
                raise ValueError("invalid feedback receipt content or digest")
        elif data["receipt_digest"] is not None:
            raise ValueError("feedback receipt digest requires a retained receipt")
    return {**data, "receipt": receipt, "selected_bytes": row[0]}
