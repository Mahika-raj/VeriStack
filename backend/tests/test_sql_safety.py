from datetime import timedelta

import pytest

from app.db import get_engine
from app.seed import DEMO_FEATURES
from app.sql_safety import SqlSafetyError, run_feature_query, validate_feature_sql
from app.timeutil import now_utc

GOOD = DEMO_FEATURES[0]["sql_template"]


@pytest.mark.parametrize("feat", DEMO_FEATURES, ids=lambda f: f["name"])
def test_demo_templates_are_valid(feat):
    assert validate_feature_sql(feat["sql_template"]) == {"as_of", "window_start"}


@pytest.mark.parametrize(
    "sql",
    [
        "WITH x AS (SELECT entity_id, value FROM events WHERE ts <= :as_of) "
        "SELECT entity_id, SUM(value) AS value FROM x GROUP BY entity_id",
        "SELECT e.entity_id, COUNT(*) AS value FROM events e "
        "JOIN labels l ON l.entity_id = e.entity_id WHERE e.ts <= :as_of GROUP BY e.entity_id",
        "SELECT entity_id, MAX(EXTRACT(EPOCH FROM ts)) AS value FROM events "
        "WHERE ts <= :as_of GROUP BY entity_id",
        "SELECT entity_id, COUNT(*) AS value FROM events "
        "WHERE event_type = 'drop; delete -- not code' AND ts <= :as_of GROUP BY entity_id",
    ],
)
def test_accepts_reasonable_queries(sql):
    validate_feature_sql(sql)


@pytest.mark.parametrize(
    "sql, reason",
    [
        ("", "empty"),
        ("DELETE FROM events WHERE ts <= :as_of", "SELECT or WITH"),
        (GOOD + "; DROP TABLE events", "single statement"),
        (GOOD + " -- comment", "Comments"),
        (GOOD + " /* x */", "Comments"),
        ("SELECT entity_id, 1 AS value FROM feature_sets WHERE created_at <= :as_of", "internal"),
        ("SELECT entity_id, 1 AS value FROM models WHERE created_at <= :as_of", "internal"),
        ("SELECT entity_id, 1 AS value FROM pg_catalog.pg_user WHERE 1=1 AND :as_of IS NOT NULL",
         "internal"),
        ("SELECT name AS entity_id, 1 AS value FROM sqlite_master WHERE :as_of IS NOT NULL",
         "internal"),
        ("SELECT entity_id, 1 AS value FROM secrets WHERE ts <= :as_of", "not an allowed"),
        ("SELECT entity_id, 1 AS value FROM public.events WHERE ts <= :as_of", "Schema-qualified"),
        ("SELECT entity_id, pg_read_file('/etc/passwd') AS value FROM events WHERE ts <= :as_of",
         "forbidden function"),
        ("SELECT entity_id, pg_sleep(100) AS value FROM events WHERE ts <= :as_of",
         "forbidden function"),
        ("SELECT entity_id, current_setting('x') AS value FROM events WHERE ts <= :as_of",
         "forbidden function"),
        ("SELECT entity_id, 1 AS value INTO evil FROM events WHERE ts <= :as_of", "into"),
        ("WITH d AS (DELETE FROM events RETURNING *) SELECT entity_id, 1 AS value FROM d "
         "WHERE :as_of IS NOT NULL", "delete"),
        ("SELECT entity_id, COUNT(*) AS value FROM events GROUP BY entity_id", ":as_of"),
        ("SELECT entity_id, 1 AS value FROM events WHERE ts <= :as_of AND x = :password",
         "Unknown bind"),
        ('SELECT entity_id, 1 AS value FROM "feature_sets" WHERE ts <= :as_of', "Quoted"),
        ("SELECT entity_id, 1 AS value FROM events WHERE ts <= :as_of AND $1 = 1", "Dollar"),
        ("SELECT e.entity_id, 1 AS value FROM events e, labels l WHERE e.ts <= :as_of",
         "Comma joins"),
        ("SELECT entity_id, 1 AS value FROM events WHERE ts <= :as_of AND x = 'unterminated",
         "quote"),
        ("SELECT " + "x" * 5000 + " FROM events WHERE ts <= :as_of", "exceeds"),
    ],
)
def test_rejects_unsafe_queries(sql, reason):
    with pytest.raises(SqlSafetyError, match=f"(?i){reason}"):
        validate_feature_sql(sql)


def _run(sql, **kw):
    now = now_utc()
    return run_feature_query(
        get_engine(), sql, as_of=now, window_start=now - timedelta(days=7),
        timeout_ms=5000, max_rows=kw.get("max_rows", 1000),
    )


def test_runs_feature_query(seeded):
    values = _run(GOOD)
    assert values
    assert all(isinstance(v, float) and v >= 1 for v in values.values())


def test_requires_entity_id_and_value_columns(seeded):
    with pytest.raises(SqlSafetyError, match="exactly two columns"):
        _run("SELECT entity_id, ts, value FROM events WHERE ts <= :as_of")


def test_rejects_duplicate_entities(seeded):
    with pytest.raises(SqlSafetyError, match="Duplicate entity_id"):
        _run("SELECT entity_id, value FROM events WHERE ts <= :as_of", max_rows=100_000)


def test_row_limit(seeded):
    with pytest.raises(SqlSafetyError, match="more than 5 rows"):
        _run("SELECT entity_id, COUNT(*) AS value FROM events WHERE ts <= :as_of "
             "GROUP BY entity_id", max_rows=5)


def test_db_errors_are_sanitized(seeded):
    with pytest.raises(SqlSafetyError, match="Feature query failed"):
        _run("SELECT entity_id, no_such_column AS value FROM events WHERE ts <= :as_of")


def test_connection_is_read_only_during_execution(seeded, db):
    """Even if validation were bypassed, the sandbox connection cannot write."""
    from sqlalchemy import text

    engine = get_engine()
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA query_only = ON")
        with pytest.raises(Exception, match="readonly|read-only|query_only"):
            conn.execute(text("DELETE FROM events"))
        conn.exec_driver_sql("PRAGMA query_only = OFF")
    # And the query_only flag is reset afterwards so normal writes still work.
    _run(GOOD)
    db.execute(text("DELETE FROM labels"))
    db.commit()
