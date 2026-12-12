"""Validation and sandboxed execution of user-defined feature SQL templates.

Feature definitions are SQL written by users, so they are treated as untrusted.
Several independent layers protect the database:

1. Static validation (this module): a single SELECT/WITH statement, no comments,
   no statement separators, no write/DDL/admin keywords, no dangerous functions,
   only allow-listed source tables, and only the bind parameters we provide.
2. Execution in a READ ONLY transaction with a statement timeout (Postgres) or
   ``PRAGMA query_only`` (SQLite), always rolled back.
3. Optional dedicated connection (FEATURE_DATABASE_URL) using a database role
   that can only SELECT the source tables. Use it in production.
4. Result shape checks: exactly ``entity_id`` and ``value`` columns, numeric
   values, bounded row count.

Values are only ever passed as bind parameters, never interpolated.
"""

from __future__ import annotations

import math
import re
from datetime import datetime

from sqlalchemy import DateTime, bindparam, text
from sqlalchemy.engine import Engine

ALLOWED_SOURCE_TABLES = frozenset({"events", "labels"})
ALLOWED_PARAMS = frozenset({"as_of", "window_start"})

# Internal tables (and system catalogs) that feature SQL must never touch.
DENIED_IDENTIFIERS = frozenset(
    {
        "feature_sets",
        "features",
        "feature_set_versions",
        "offline_feature_values",
        "online_feature_values",
        "jobs",
        "models",
        "prediction_logs",
        "consistency_reports",
        "alembic_version",
        "information_schema",
        "pg_catalog",
        "sqlite_master",
        "sqlite_schema",
        "sqlite_temp_master",
    }
)

FORBIDDEN_KEYWORDS = frozenset(
    {
        "insert", "update", "delete", "merge", "upsert", "replace",
        "drop", "alter", "create", "truncate", "rename",
        "grant", "revoke", "owner",
        "copy", "vacuum", "analyze", "reindex", "cluster", "refresh",
        "execute", "exec", "call", "do", "prepare", "deallocate",
        "set", "reset", "lock", "listen", "notify", "unlisten",
        "comment", "security", "into",
        "attach", "detach", "pragma",
        "begin", "commit", "rollback", "savepoint", "release", "transaction",
    }
)  # fmt: skip

# Functions that can read files, open connections, change settings, sleep, etc.
FORBIDDEN_FUNCTION_PATTERNS = (
    r"pg_\w+",
    r"lo_\w+",
    r"dblink\w*",
    r"current_setting",
    r"set_config",
    r"query_to_xml\w*",
    r"\w*_to_xml\w*",
    r"nextval",
    r"setval",
    r"txid_\w+",
    r"load_extension",
    r"readfile",
    r"writefile",
    r"randomblob",
    r"zeroblob",
    r"generate_series",
)

_IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
_STRING_LITERAL = re.compile(r"'(?:[^']|'')*'")
_PARAM = re.compile(r"(?<![:\w]):(" + _IDENT + r")(?!:)")
_FROM_JOIN = re.compile(r"\b(?:from|join)\s+(" + _IDENT + r"(?:\s*\.\s*" + _IDENT + r")?)", re.I)
_CTE_NAME = re.compile(r"(?:\bwith|,)\s*(?:recursive\s+)?(" + _IDENT + r")\s+as\s*\(", re.I)
_EXTRACT_FROM = re.compile(r"\bextract\s*\(\s*" + _IDENT + r"\s+from\b", re.I)
_FORBIDDEN_FN = re.compile(
    r"\b(?:" + "|".join(FORBIDDEN_FUNCTION_PATTERNS) + r")\s*\(", re.I
)


class SqlSafetyError(ValueError):
    """Raised when a feature SQL template is rejected or misbehaves."""


def validate_feature_sql(sql: str, max_length: int = 4000) -> set[str]:
    """Validate a feature SQL template. Returns the set of bind params it uses."""
    if not isinstance(sql, str) or not sql.strip():
        raise SqlSafetyError("SQL template is empty")
    if len(sql) > max_length:
        raise SqlSafetyError(f"SQL template exceeds {max_length} characters")
    if "\x00" in sql:
        raise SqlSafetyError("SQL template contains a NUL byte")

    if sql.count("'") % 2:
        raise SqlSafetyError("Unbalanced string quote")
    stripped = _STRING_LITERAL.sub("''", sql)
    lowered = stripped.lower()

    if ";" in stripped:
        raise SqlSafetyError("Only a single statement is allowed (remove ';')")
    if "--" in stripped or "/*" in stripped or "*/" in stripped or "#" in stripped:
        raise SqlSafetyError("Comments are not allowed in feature SQL")
    if "$" in stripped:
        raise SqlSafetyError("Dollar-quoting / positional parameters are not allowed")
    if '"' in stripped or "`" in stripped or "[" in stripped:
        raise SqlSafetyError("Quoted identifiers are not allowed")
    if "\\" in stripped:
        raise SqlSafetyError("Backslashes are not allowed")

    first_word = lowered.lstrip().split(None, 1)[0] if lowered.strip() else ""
    if first_word not in ("select", "with"):
        raise SqlSafetyError("Feature SQL must start with SELECT or WITH")

    words = set(re.findall(_IDENT, lowered))
    bad_kw = sorted(words & FORBIDDEN_KEYWORDS)
    if bad_kw:
        raise SqlSafetyError(f"Forbidden keyword(s): {', '.join(bad_kw)}")
    bad_ids = sorted(words & DENIED_IDENTIFIERS)
    if bad_ids:
        raise SqlSafetyError(f"Access to internal object(s) not allowed: {', '.join(bad_ids)}")
    if _FORBIDDEN_FN.search(stripped):
        raise SqlSafetyError("Use of a forbidden function")

    cte_names = {m.group(1).lower() for m in _CTE_NAME.finditer(stripped)}
    # "EXTRACT(EPOCH FROM ts)" uses FROM without naming a table.
    table_scan = _EXTRACT_FROM.sub("extract(", stripped)
    for m in _FROM_JOIN.finditer(table_scan):
        name = re.sub(r"\s+", "", m.group(1)).lower()
        if "." in name:
            raise SqlSafetyError("Schema-qualified table names are not allowed")
        if name not in ALLOWED_SOURCE_TABLES and name not in cte_names:
            raise SqlSafetyError(
                f"Table '{name}' is not an allowed source table "
                f"(allowed: {', '.join(sorted(ALLOWED_SOURCE_TABLES))})"
            )
    # Comma joins ("FROM a, b") are not covered by the FROM/JOIN check above.
    if re.search(
        r"\bfrom\s+" + _IDENT + r"(?:\s+(?:as\s+)?" + _IDENT + r")?\s*,", table_scan.lower()
    ):
        raise SqlSafetyError("Comma joins are not allowed; use explicit JOIN")

    params = {p.lower() for p in _PARAM.findall(stripped)}
    unknown = params - ALLOWED_PARAMS
    if unknown:
        raise SqlSafetyError(
            f"Unknown bind parameter(s): {', '.join(sorted(unknown))} "
            f"(allowed: :as_of, :window_start)"
        )
    if "as_of" not in params:
        raise SqlSafetyError("SQL must filter on :as_of to be point-in-time correct")
    return params

def run_feature_query(
    engine: Engine,
    sql: str,
    *,
    as_of: datetime,
    window_start: datetime,
    timeout_ms: int,
    max_rows: int,
    max_length: int = 4000,
) -> dict[str, float]:
    """Run a validated feature template and return {entity_id: value}."""
    params = validate_feature_sql(sql, max_length=max_length)
    values = {"as_of": as_of, "window_start": window_start}
    stmt = text(sql).bindparams(
        *[bindparam(p, value=values[p], type_=DateTime(timezone=True)) for p in params]
    )
    dialect = engine.dialect.name
    timeout_ms = int(timeout_ms)

    with engine.connect() as conn:
        trans = conn.begin()
        result = None
        try:
            if dialect == "postgresql":
                conn.exec_driver_sql("SET TRANSACTION READ ONLY")
                conn.exec_driver_sql(f"SET LOCAL statement_timeout = {timeout_ms}")
                conn.exec_driver_sql(f"SET LOCAL lock_timeout = {min(timeout_ms, 5000)}")
            elif dialect == "sqlite":
                conn.exec_driver_sql("PRAGMA query_only = ON")
            try:
                result = conn.execute(stmt)
            except Exception as exc:  # surface DB errors without internals
                msg = str(getattr(exc, "orig", exc)).splitlines()[0][:300]
                raise SqlSafetyError(f"Feature query failed: {msg}") from None

            cols = [c.lower() for c in result.keys()]
            if sorted(cols) != ["entity_id", "value"]:
                raise SqlSafetyError(
                    "Feature SQL must return exactly two columns: entity_id, value "
                    f"(got: {', '.join(cols) or 'none'})"
                )
            rows = result.fetchmany(max_rows + 1)
            if len(rows) > max_rows:
                raise SqlSafetyError(f"Feature query returned more than {max_rows} rows")
        finally:
            if result is not None:
                result.close()  # release the cursor even when we bail out early
            trans.rollback()
            if dialect == "sqlite":
                conn.exec_driver_sql("PRAGMA query_only = OFF")

    eid_idx, val_idx = cols.index("entity_id"), cols.index("value")
    out: dict[str, float] = {}
    for row in rows:
        entity_id, raw = row[eid_idx], row[val_idx]
        if entity_id is None or raw is None:
            continue
        entity = str(entity_id)
        if len(entity) > 64:
            raise SqlSafetyError("entity_id values must be at most 64 characters")
        try:
            value = float(raw)
        except (TypeError, ValueError):
            raise SqlSafetyError("Feature 'value' column must be numeric") from None
        if not math.isfinite(value):
            continue
        if entity in out:
            raise SqlSafetyError(f"Duplicate entity_id '{entity}' in results (missing GROUP BY?)")
        out[entity] = value
    return out


__all__ = [
    "SqlSafetyError",
    "validate_feature_sql",
    "run_feature_query",
]
