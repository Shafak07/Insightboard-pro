"""Run AI-written SQL against one dataset, safely, with DuckDB.

Questions are answered by running a real query over the whole dataset rather
than by the AI guessing from sample rows. The query comes from the AI, so it is
treated as untrusted:

- only a single SELECT (or WITH ... SELECT) statement is accepted;
- the DuckDB connection is in-memory, with file, network and extension access
  turned off and its settings locked, so a query can only read the one table;
- each query runs under a time limit, a memory cap and a row limit.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Any

import duckdb
import pandas as pd

TABLE_NAME = "data"
MAX_RESULT_ROWS = 200
QUERY_TIMEOUT_SECONDS = 10
MEMORY_LIMIT = "512MB"

_COMMENT_RE = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)
_STRING_RE = re.compile(r"'(?:[^']|'')*'")


class QueryError(ValueError):
    """The query was rejected or failed; the message is safe to show the AI."""


@dataclass
class QueryResult:
    sql: str
    columns: list[str]
    rows: list[dict[str, Any]]
    truncated: bool
    row_count: int = field(default=0)


def clean_sql(sql: str) -> str:
    """Return the statement if it is a single read-only SELECT, else raise QueryError."""
    text = _COMMENT_RE.sub(" ", sql or "").strip().rstrip(";").strip()
    if not text:
        raise QueryError("The query is empty.")
    # Look for keywords and semicolons outside string literals only
    bare = _STRING_RE.sub("''", text)
    if ";" in bare:
        raise QueryError("Only one statement is allowed.")
    first = bare.split(None, 1)[0].lower()
    if first not in ("select", "with"):
        raise QueryError("Only SELECT queries are allowed.")
    return text


def _connect(df: pd.DataFrame) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(
        ":memory:",
        config={
            "enable_external_access": False,
            "autoload_known_extensions": False,
            "autoinstall_known_extensions": False,
            "python_enable_replacements": False,
            "threads": 2,
            "memory_limit": MEMORY_LIMIT,
        },
    )
    con.register(TABLE_NAME, df)
    con.execute("SET lock_configuration = true")
    return con


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return None if value != value else round(value, 4)  # NaN -> None
    return str(value)


def run_query(df: pd.DataFrame, sql: str, *, max_rows: int = MAX_RESULT_ROWS) -> QueryResult:
    """Run one read-only query over df (as table `data`) and return up to max_rows rows."""
    statement = clean_sql(sql)
    con = _connect(df)
    timer = threading.Timer(QUERY_TIMEOUT_SECONDS, con.interrupt)
    timer.start()
    try:
        cursor = con.execute(statement)
        columns = [d[0] for d in cursor.description or []]
        fetched = cursor.fetchmany(max_rows + 1)
    except duckdb.InterruptException as exc:
        raise QueryError(f"The query took longer than {QUERY_TIMEOUT_SECONDS} seconds.") from exc
    except duckdb.Error as exc:
        raise QueryError(str(exc).splitlines()[0][:300]) from exc
    finally:
        timer.cancel()
        con.close()

    truncated = len(fetched) > max_rows
    rows = [
        {col: _json_value(val) for col, val in zip(columns, record)}
        for record in fetched[:max_rows]
    ]
    return QueryResult(sql=statement, columns=columns, rows=rows, truncated=truncated, row_count=len(rows))


def describe_schema(df: pd.DataFrame, *, max_columns: int = 60, examples: int = 3) -> list[dict[str, Any]]:
    """Column names, DuckDB-facing types and a few example values, for the AI prompt."""
    schema = []
    for col in list(df.columns)[:max_columns]:
        series = df[col]
        if pd.api.types.is_bool_dtype(series):
            kind = "BOOLEAN"
        elif pd.api.types.is_integer_dtype(series):
            kind = "BIGINT"
        elif pd.api.types.is_float_dtype(series):
            kind = "DOUBLE"
        elif pd.api.types.is_datetime64_any_dtype(series):
            kind = "TIMESTAMP"
        else:
            kind = "VARCHAR"
        values = series.dropna().astype(str).unique()[:examples]
        schema.append({"name": str(col), "type": kind, "examples": [v[:40] for v in values]})
    return schema
