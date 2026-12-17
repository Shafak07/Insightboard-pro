"""Tests for how AI summary failures are shown and cached."""

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api.routes import ai as ai_routes
from core.auth import CurrentUser, get_current_user
from core.database import get_db
from main import app
from services import ai_service
from services.ai_service import AI_UNAVAILABLE_MESSAGE, AIInsightService

EDA = {"summary": {"rows": 10, "columns": 2}, "quality": {"score": 90, "warnings": []}}


class BrokenCompletions:
    async def create(self, **kwargs):
        raise RuntimeError("Error code: 404 - model_not_found secret-internal-detail")


@pytest.fixture
def broken_llm(monkeypatch):
    client = SimpleNamespace(chat=SimpleNamespace(completions=BrokenCompletions()))
    monkeypatch.setattr(ai_service, "get_openai_client", lambda: client)


@pytest.mark.asyncio
async def test_failed_summary_hides_raw_error(broken_llm):
    summary, _ = await AIInsightService.generate_dataset_summary_stream(EDA)
    text = str(summary)
    assert summary["ai_unavailable"] is True
    assert AI_UNAVAILABLE_MESSAGE in summary["executive_summary"]
    assert "404" not in text and "secret-internal-detail" not in text


@pytest.fixture
def summary_client(monkeypatch):
    async def fake_db():
        yield None

    async def owner(*_args):
        return SimpleNamespace(eda_profile=EDA)

    async def nothing_cached(_key):
        return None

    app.dependency_overrides[get_db] = fake_db
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id=str(uuid.uuid4()), email="user@example.com"
    )
    monkeypatch.setattr(ai_routes, "_get_dataset_for_user", owner)
    monkeypatch.setattr(ai_routes, "cache_get", nothing_cached)
    saved = []

    async def record_cache_set(key, value, ttl=None):
        saved.append(key)

    monkeypatch.setattr(ai_routes, "cache_set", record_cache_set)
    yield TestClient(app), saved
    app.dependency_overrides.clear()


def test_failed_summary_not_cached(summary_client, broken_llm):
    client, saved = summary_client
    res = client.post(f"/api/v1/ai/dataset/{uuid.uuid4()}/summary")
    assert res.status_code == 200
    assert AI_UNAVAILABLE_MESSAGE.split()[0] in res.text
    assert saved == []


def test_successful_summary_cached(summary_client, monkeypatch):
    client, saved = summary_client

    async def good_summary(_eda):
        return {"executive_summary": "East leads revenue.", "ai_unavailable": False}, ""

    monkeypatch.setattr(AIInsightService, "generate_dataset_summary_stream", good_summary)
    res = client.post(f"/api/v1/ai/dataset/{uuid.uuid4()}/summary")
    assert res.status_code == 200
    assert len(saved) == 1
