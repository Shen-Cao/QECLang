"""SQLite storage for representative-scored searches over scalar cyclic proposals."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3

from qeclang.constructions.records import canonical_json, digest
from qeclang.workflow.json_input import JSONLimitExceeded, JSONLimits, loads_json

SCHEMA = "qeclang.checked_cyclic_study.v1"
PORTFOLIO_SCHEMA = "qeclang.cyclic_portfolio_study.v1"


def work_field(schema):
    """The shared SQLite step column has a distinct unit in each study protocol."""
    if schema == SCHEMA:
        return "exclusion_steps"
    if schema == PORTFOLIO_SCHEMA:
        return "production_steps"
    raise ValueError("unknown representative study protocol")


SQL = {
    "checked_metadata": """CREATE TABLE checked_metadata (
        id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL)""",
    "checked_totals": """CREATE TABLE checked_totals (
        id INTEGER PRIMARY KEY CHECK(id=1), trials INTEGER NOT NULL, evaluations INTEGER NOT NULL,
        exclusion_steps INTEGER NOT NULL, stored_bytes INTEGER NOT NULL)""",
    "checked_evaluations": """CREATE TABLE checked_evaluations (
        first_trial INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL UNIQUE, manifest TEXT NOT NULL,
        score TEXT NOT NULL, score_digest TEXT NOT NULL, status TEXT NOT NULL, allowance INTEGER NOT NULL,
        steps INTEGER NOT NULL, k INTEGER, lower_bound INTEGER, neg_weight INTEGER, neg_degree INTEGER)""",
    "checked_trials": """CREATE TABLE checked_trials (
        trial INTEGER PRIMARY KEY, raw TEXT NOT NULL, representative TEXT, first_trial INTEGER,
        exact_repeat INTEGER NOT NULL CHECK(exact_repeat IN (0,1)), status TEXT NOT NULL,
        payload TEXT NOT NULL, FOREIGN KEY(first_trial) REFERENCES checked_evaluations(first_trial))""",
    "checked_raw": "CREATE INDEX checked_raw ON checked_trials(raw)",
    "checked_parent": """CREATE INDEX checked_parent ON checked_evaluations
        (lower_bound DESC,k DESC,neg_weight DESC,neg_degree DESC,first_trial) WHERE k IS NOT NULL""",
}


def connect(path, *, readonly=False):
    uri = Path(path).resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rwc")
    db = sqlite3.connect(uri, uri=True, isolation_level=None, timeout=30)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    if readonly:
        db.execute("PRAGMA query_only=ON")
    return db


def _exists(db, schema=SQL):
    rows = db.execute("""SELECT substr(name,1,128),length(name),substr(sql,1,1024),length(sql)
        FROM sqlite_master WHERE name NOT GLOB 'sqlite_*' LIMIT ?""", (len(schema)+1,)).fetchall()
    if not rows:
        return False
    if (len(rows) != len(schema) or any(name not in schema or len(name) != n or
            sql != schema[name] or len(sql) != size for name, n, sql, size in rows)):
        raise ValueError("unrelated or modified checked study schema")
    return True


@contextmanager
def snapshot(path):
    with closing(connect(path, readonly=True)) as db:
        db.execute("BEGIN")
        if not _exists(db):
            raise ValueError("missing checked study schema")
        yield db


def metadata(db, *, max_bytes=64_000, schema=SCHEMA):
    row = db.execute("SELECT length(CAST(payload AS BLOB)) FROM checked_metadata WHERE id=1").fetchone()
    if row is None:
        raise ValueError("missing checked study metadata")
    if row[0] > max_bytes:
        raise JSONLimitExceeded("checked study metadata exceeds max_bytes")
    raw, = db.execute("SELECT payload FROM checked_metadata WHERE id=1").fetchone()
    value = loads_json(raw, limits=JSONLimits(max_bytes=max_bytes, max_integer_bits=4096))
    if (type(value) is not dict or canonical_json(value) != raw or value.get("schema") != schema or
            digest(value.get("config")) != value.get("config_fingerprint")):
        raise ValueError("checked study metadata binding mismatch")
    return value


def initialize(db, meta):
    db.execute("BEGIN IMMEDIATE")
    try:
        if _exists(db):
            if metadata(db, schema=meta["schema"]) != meta:
                raise ValueError("checked study configuration or provenance mismatch")
        else:
            for statement in SQL.values():
                db.execute(statement)
            db.execute("INSERT INTO checked_metadata VALUES (1,?)", (canonical_json(meta),))
            db.execute("INSERT INTO checked_totals VALUES (1,0,0,0,0)")
        db.commit()
    except BaseException:
        db.rollback()
        raise


def totals(db):
    row = db.execute("""SELECT trials,evaluations,exclusion_steps,stored_bytes FROM checked_totals
        WHERE id=1 AND typeof(trials)='integer' AND typeof(evaluations)='integer'
        AND typeof(exclusion_steps)='integer' AND typeof(stored_bytes)='integer'""").fetchone()
    if row is None or any(count < 0 for count in row):
        raise ValueError("invalid or missing checked study totals")
    return row


def best_parent(db):
    row = db.execute("""SELECT first_trial,manifest,k,lower_bound,neg_weight,neg_degree
        FROM checked_evaluations WHERE k IS NOT NULL ORDER BY lower_bound DESC,k DESC,
        neg_weight DESC,neg_degree DESC,first_trial LIMIT 1""").fetchone()
    if row is None:
        return ()
    return ({"trial": row[0], "construction": json.loads(row[1]),
             "evaluation": {"objective": list(row[2:])}},)


def insert_score(db, trial, fp, manifest, score, text, allowance, *, schema=SCHEMA):
    objective = score["objective"] if score["objective"] is not None else (None,)*4
    db.execute("INSERT INTO checked_evaluations VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
               (trial, fp, manifest, text, digest(score), score["status"], allowance,
                score[work_field(schema)], *objective))


def insert_trial(db, trial, raw, rep, first, repeat, status, payload, evaluations, steps, size):
    db.execute("INSERT INTO checked_trials VALUES (?,?,?,?,?,?,?)",
               (trial, raw, rep, first, int(repeat), status, payload))
    db.execute("""UPDATE checked_totals SET trials=trials+1,evaluations=evaluations+?,
        exclusion_steps=exclusion_steps+?,stored_bytes=stored_bytes+? WHERE id=1""",
               (evaluations, steps, size))


def stored_trial(db, trial, *, max_bytes, include_score=True, schema=SCHEMA):
    steps_field = work_field(schema)
    if type(trial) is not int or not 0 <= trial < 2**63:
        raise ValueError("trial must be a nonnegative SQLite integer")
    policy = JSONLimits(max_bytes=max_bytes, max_payload_items=8_000_000, max_integer_bits=4096)
    join = """FROM checked_trials t LEFT JOIN checked_evaluations e ON t.first_trial=e.first_trial
              WHERE t.trial=?"""
    texts = ["t.payload", "t.raw", "t.representative", "t.status", "e.fingerprint", "e.status"]
    if include_score:
        texts.extend(["e.score", "e.score_digest", "e.manifest"])
    size = "+".join("coalesce(length(CAST("+column+" AS BLOB)),0)" for column in texts)
    numeric = ('t.first_trial', 'e.allowance', 'e.steps', 'e.k', 'e.lower_bound', 'e.neg_weight', 'e.neg_degree')
    valid = ' AND '.join(f"typeof({col}) IN ('integer','null')" for col in numeric)
    row = db.execute(f"SELECT {size},({valid}),typeof(t.exact_repeat)='integer' {join}", (trial,)).fetchone()
    if row is None:
        raise KeyError(f"checked study trial {trial} was not found")
    if not row[1] or not row[2]:
        raise ValueError("checked trial has malformed indexed integer fields")
    if row[0] > max_bytes:
        raise JSONLimitExceeded("checked study trial exceeds max_bytes")
    payload, raw, rep, status, scored_fp, evaluation_status, first, repeat, allowance, steps, *axes = db.execute(
        """SELECT t.payload,t.raw,t.representative,t.status,e.fingerprint,e.status,
                  t.first_trial,t.exact_repeat,e.allowance,e.steps,e.k,e.lower_bound,e.neg_weight,e.neg_degree """
        + join, (trial,)).fetchone()
    objective = None if all(axis is None for axis in axes) else axes
    value = loads_json(payload, limits=policy)
    if (type(value) is not dict or canonical_json(value) != payload
            or set(value) != {"proposal", "identity", "representative"} or repeat not in (0, 1)):
        raise ValueError("invalid checked trial payload")
    if (value.get("representative") is None) != (rep is None) or (
            rep is not None and digest(value["representative"]) != rep):
        raise ValueError("checked trial representative binding mismatch")
    if first is not None and (scored_fp is None or scored_fp != rep or first > trial):
        raise ValueError("checked trial evaluation binding mismatch")
    score = None
    if first is not None and include_score:
        text, checksum, manifest = db.execute(
            "SELECT score,score_digest,manifest FROM checked_evaluations WHERE first_trial=?", (first,)).fetchone()
        score = loads_json(text, limits=policy)
        if (type(score) is not dict or canonical_json(score) != text or canonical_json(value["representative"]) != manifest or
                digest(score) != checksum or score.get("representative") != rep or
                score.get("status") != evaluation_status or score.get("objective") != objective or
                score.get(steps_field) != steps):
            raise ValueError("saved representative score binding mismatch")
    return {**value, "schema": schema, "trial": trial, "raw_fingerprint": raw,
            "representative_fingerprint": rep, "first_trial": first, "exact_repeat": bool(repeat),
            "trial_status": status, "effective_" + steps_field: allowance, "evaluation_steps": steps,
            "evaluation_status": evaluation_status, "objective": objective, "score": score,
            "selected_bytes": row[0]}


def summary(db, meta, *, stop_reason, max_frontier):
    trials, evaluations, steps, size = totals(db)
    trial_counts = dict(db.execute("SELECT status,COUNT(*) FROM checked_trials GROUP BY status"))
    score_counts = dict(db.execute("SELECT status,COUNT(*) FROM checked_evaluations GROUP BY status"))
    repeats, hits = db.execute("""SELECT COUNT(*) FILTER (WHERE exact_repeat=1),
        COUNT(*) FILTER (WHERE exact_repeat=0 AND status='cached') FROM checked_trials""").fetchone()
    dominated = """FROM checked_evaluations a WHERE a.k IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM checked_evaluations b WHERE b.k>=a.k AND b.lower_bound>=a.lower_bound
        AND b.neg_weight>=a.neg_weight AND b.neg_degree>=a.neg_degree AND
        (b.k>a.k OR b.lower_bound>a.lower_bound OR b.neg_weight>a.neg_weight OR b.neg_degree>a.neg_degree))"""
    count, = db.execute("SELECT COUNT(*) "+dominated).fetchone()
    front = db.execute("SELECT first_trial,fingerprint,k,lower_bound,neg_weight,neg_degree "+dominated+
                       " ORDER BY first_trial LIMIT ?", (max_frontier,))
    return {"schema": meta["schema"], "config_fingerprint": meta["config_fingerprint"],
            "provenance": meta["provenance"], "identity": meta["config"]["identity"],
            "trials": trials, "evaluations": evaluations, work_field(meta["schema"]): steps, "stored_bytes": size,
            "exact_repeats": repeats, "distinct_proposals": trials-repeats,
            "representative_cache_hits": trial_counts.get("cached", 0), "orbit_hits": hits,
            "trial_statuses": trial_counts, "evaluation_statuses": score_counts, "pareto_count": count,
            "pareto": [{"first_trial": row[0], "representative_fingerprint": row[1],
                        "objective": list(row[2:])} for row in front], "stop_reason": stop_reason}
