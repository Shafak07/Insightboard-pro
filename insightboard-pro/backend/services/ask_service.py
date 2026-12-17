"""Answer questions about a dataset by running a real query over all its rows.

1. The AI sees the table's columns and writes one DuckDB SQL query.
2. The query runs on the full dataset (services/data_query_service.py).
   If it fails, the AI gets the error and one chance to correct the query.
3. The AI writes the answer from the query result only.

The answer therefore comes from the actual data, and the SQL shown to the user
is the query that produced it.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import pandas as pd

from services.ai_service import AI_UNAVAILABLE_MESSAGE, _parse_json_object
from services.data_query_service import (
    TABLE_NAME,
    QueryError,
    QueryResult,
    describe_schema,
    run_query,
)
from services.openai_service import get_llm_model, get_openai_client

logger = logging.getLogger(__name__)

MAX_QUERY_ATTEMPTS = 2
RESULT_ROWS_FOR_ANSWER = 50
MAX_RESULT_CHARS = 6_000

QUERY_SYSTEM = f"""You write DuckDB SQL to answer questions about one table named {TABLE_NAME}.
Rules:
- Write exactly one SELECT query (WITH is allowed). No other statements.
- Use only the columns listed. Quote column names with double quotes.
- Columns marked as date text must be converted with TRY_CAST("col" AS DATE) or TRY_CAST("col" AS TIMESTAMP).
- Aggregate over the whole table: use SUM, AVG, COUNT, GROUP BY, ORDER BY and LIMIT as needed.
- Return only the rows needed to answer, at most 50.
- If the question cannot be answered from this table, set sql to an empty string and explain why.
Reply with JSON: {{"sql": "...", "reason": "one short sentence"}}"""

ANSWER_SYSTEM = """You answer a question about a dataset using only the query result given.
Rules:
- Use the exact numbers from the result. Do not estimate or invent values.
- Answer in 1-3 short sentences. Format large numbers with thousands separators.
- If the result is empty, say that no rows matched.
- If the result says it was truncated, say the answer covers the rows shown.
Reply with JSON: {"answer": "...", "follow_up_questions": ["...", "...", "..."]}"""


def _schema_for_prompt(df: pd.DataFrame) -> list[dict[str, Any]]:
    schema = describe_schema(df)
    for col in schema:
        if col["type"] == "VARCHAR" and col["examples"]:
            parsed = pd.to_datetime(pd.Series(col["examples"]), errors="coerce", format="mixed")
            if parsed.notna().all():
                col["type"] = "VARCHAR (date text)"
    return schema


def _result_for_prompt(result: QueryResult) -> str:
    payload = {
        "columns": result.columns,
        "rows": result.rows[:RESULT_ROWS_FOR_ANSWER],
        "truncated": result.truncated or len(result.rows) > RESULT_ROWS_FOR_ANSWER,
    }
    return json.dumps(payload, default=str)[:MAX_RESULT_CHARS]


async def _chat_json(client: Any, system: str, user: str, max_tokens: int) -> dict[str, Any]:
    response = await client.chat.completions.create(
        model=get_llm_model(),
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        response_format={"type": "json_object"},
        temperature=0.1,
        max_tokens=max_tokens,
    )
    return _parse_json_object(response.choices[0].message.content or "{}")


def _failure(answer: str, sql: str = "") -> dict[str, Any]:
    return {
        "answer": answer,
        "sql_query": sql or "--",
        "confidence": 0.0,
        "follow_up_questions": [],
    }


async def answer_with_query(question: str, df: pd.DataFrame) -> dict[str, Any]:
    client = get_openai_client()
    if client is None:
        return _failure("AI is not set up on this server (GROQ_API_KEY is missing).")

    schema = json.dumps(
        {"table": TABLE_NAME, "row_count": len(df), "columns": _schema_for_prompt(df)},
        default=str,
    )
    user = f"Table:\n{schema}\n\nQuestion: {question}"
    sql = ""
    result: QueryResult | None = None

    try:
        for attempt in range(MAX_QUERY_ATTEMPTS):
            plan = await _chat_json(client, QUERY_SYSTEM, user, max_tokens=900)
            sql = str(plan.get("sql") or "").strip()
            if not sql:
                reason = str(plan.get("reason") or "").strip()
                return _failure(
                    reason or "That question can't be answered from the columns in this dataset."
                )
            try:
                result = await asyncio.to_thread(run_query, df, sql)
                break
            except QueryError as exc:
                logger.info("Query attempt %d failed: %s", attempt + 1, exc)
                user += f"\n\nYour previous query:\n{sql}\nfailed with: {exc}\nWrite a corrected query."
        if result is None:
            return _failure(
                "I couldn't build a working query for that question. Try rephrasing it, "
                "or name the columns you mean.",
                sql,
            )

        reply = await _chat_json(
            client,
            ANSWER_SYSTEM,
            f"Question: {question}\n\nQuery:\n{result.sql}\n\nResult:\n{_result_for_prompt(result)}",
            max_tokens=700,
        )
    except Exception:
        logger.exception("answer_with_query failed")
        return _failure(AI_UNAVAILABLE_MESSAGE, sql)

    follow_ups = reply.get("follow_up_questions")
    if not isinstance(follow_ups, list):
        follow_ups = []
    return {
        "answer": str(reply.get("answer") or "No answer generated."),
        "sql_query": result.sql,
        # The numbers come from running the query on every row
        "confidence": 0.9,
        "follow_up_questions": [str(q) for q in follow_ups[:3]],
    }
