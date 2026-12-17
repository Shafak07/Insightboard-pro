"""Tests for answering questions with real queries over the whole dataset."""

import asyncio
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from services import ask_service
from services.data_query_service import QueryError, clean_sql, run_query

DF = pd.DataFrame(
    {
        "region": ["East", "East", "North", "West"],
        "revenue": [100, 50, 120, 10],
        "date": ["2026-01-05", "2026-04-02", "2026-04-20", "2026-07-01"],
    }
)


def test_query_runs_on_all_rows():
    result = run_query(DF, 'SELECT region, SUM(revenue) AS total FROM data GROUP BY region ORDER BY total DESC')
    assert result.rows[0] == {"region": "East", "total": 150}
    assert result.columns == ["region", "total"]


def test_date_text_can_be_cast():
    result = run_query(
        DF, "SELECT SUM(revenue) AS q2 FROM data WHERE TRY_CAST(date AS DATE) BETWEEN DATE '2026-04-01' AND DATE '2026-06-30'"
    )
    assert result.rows == [{"q2": 170}]


def test_row_limit():
    result = run_query(DF, "SELECT * FROM data", max_rows=2)
    assert len(result.rows) == 2 and result.truncated


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE data",
        "SELECT 1; DROP TABLE data",
        "COPY data TO 'out.csv'",
        "ATTACH 'x.db'",
        "INSTALL httpfs",
        "PRAGMA version",
        "SET enable_external_access = true",
        "",
    ],
)
def test_only_single_select_allowed(sql):
    with pytest.raises(QueryError):
        clean_sql(sql)


def test_semicolon_inside_string_allowed():
    assert clean_sql("SELECT * FROM data WHERE region = 'a;b';") == "SELECT * FROM data WHERE region = 'a;b'"


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM 'https://example.com/data.csv'",
        "SELECT getenv('PATH')",
        "SELECT * FROM DF",
    ],
)
def test_no_access_outside_the_table(sql):
    with pytest.raises(QueryError):
        run_query(DF, sql)


class ScriptedCompletions:
    """Returns the given JSON replies in order and records the prompts."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    async def create(self, **kwargs):
        self.prompts.append(kwargs["messages"][-1]["content"])
        content = json.dumps(self.replies.pop(0))
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def ask(monkeypatch, replies, question="Which region has the highest revenue?"):
    completions = ScriptedCompletions(replies)
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    monkeypatch.setattr(ask_service, "get_openai_client", lambda: client)
    return asyncio.run(ask_service.answer_with_query(question, DF)), completions


def test_answer_uses_query_result(monkeypatch):
    sql = 'SELECT region, SUM(revenue) AS total FROM data GROUP BY region ORDER BY total DESC LIMIT 1'
    result, completions = ask(
        monkeypatch,
        [{"sql": sql}, {"answer": "East has the highest revenue: 150.", "follow_up_questions": ["a", "b", "c"]}],
    )
    assert result["answer"] == "East has the highest revenue: 150."
    assert result["sql_query"] == sql
    assert result["confidence"] == 0.9
    assert '"East", "total": 150' in completions.prompts[1].replace("'", '"')


def test_failed_query_retried_with_error(monkeypatch):
    result, completions = ask(
        monkeypatch,
        [
            {"sql": "SELECT nope FROM data"},
            {"sql": "SELECT COUNT(*) AS n FROM data"},
            {"answer": "There are 4 rows."},
        ],
    )
    assert result["answer"] == "There are 4 rows."
    assert "failed with" in completions.prompts[1]


def test_gives_up_after_two_failed_queries(monkeypatch):
    result, _ = ask(monkeypatch, [{"sql": "SELECT nope FROM data"}, {"sql": "DROP TABLE data"}])
    assert result["confidence"] == 0.0
    assert "couldn't build a working query" in result["answer"]


def test_unanswerable_question(monkeypatch):
    result, _ = ask(monkeypatch, [{"sql": "", "reason": "There is no cost column."}], "What is the margin?")
    assert result["answer"] == "There is no cost column."
    assert result["confidence"] == 0.0


def test_ask_endpoint_queries_full_dataset(monkeypatch):
    import uuid

    from fastapi.testclient import TestClient

    from api.routes import ai as ai_routes
    from core.auth import CurrentUser, get_current_user
    from core.database import get_db
    from main import app

    async def fake_db():
        yield None

    async def owner(*_args):
        return SimpleNamespace(eda_profile={}, storage_path="user/file.csv", columns_metadata=[], row_count=4)

    loaded = []

    def fake_load(path):
        loaded.append(path)
        return DF

    async def fake_answer(question, df):
        return {"answer": f"{len(df)} rows", "sql_query": "SELECT 1", "confidence": 0.9, "follow_up_questions": []}

    app.dependency_overrides[get_db] = fake_db
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id=str(uuid.uuid4()), email="u@example.com")
    monkeypatch.setattr(ai_routes, "_get_dataset_for_user", owner)
    monkeypatch.setattr(ai_routes, "load_dataframe", fake_load)
    monkeypatch.setattr(ai_routes, "answer_with_query", fake_answer)
    try:
        res = TestClient(app).post(
            "/api/v1/ai/ask", json={"dataset_id": str(uuid.uuid4()), "question": "How many rows?"}
        )
    finally:
        app.dependency_overrides.clear()
    assert res.status_code == 200
    assert res.json()["data"]["answer"] == "4 rows"
    assert loaded == ["user/file.csv"]
