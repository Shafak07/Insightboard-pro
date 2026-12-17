"""Tests for dataset ownership on AI summaries and live API address checks."""

import uuid
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from api.routes import ai as ai_routes
from core.auth import CurrentUser, get_current_user
from core.database import get_db
from main import app
from services import live_data_service as live

USER_ID = str(uuid.uuid4())
CACHED_SUMMARY = {"executive_summary": "Secret findings", "key_findings": []}


@pytest.fixture
def client(monkeypatch):
    async def fake_db():
        yield None

    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id=USER_ID, email="user@example.com"
    )
    app.dependency_overrides[get_db] = fake_db

    async def cached(_key):
        return CACHED_SUMMARY

    monkeypatch.setattr(ai_routes, "cache_get", cached)
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_cached_summary_hidden_from_other_users(client, monkeypatch):
    async def not_owner(*_args):
        raise HTTPException(status_code=404, detail="Dataset not found")

    monkeypatch.setattr(ai_routes, "_get_dataset_for_user", not_owner)
    response = client.post(f"/api/v1/ai/dataset/{uuid.uuid4()}/summary")
    assert response.status_code == 404
    assert "Secret findings" not in response.text


def test_cached_summary_returned_to_owner(client, monkeypatch):
    async def owner(*_args):
        return SimpleNamespace(eda_profile={})

    monkeypatch.setattr(ai_routes, "_get_dataset_for_user", owner)
    response = client.post(f"/api/v1/ai/dataset/{uuid.uuid4()}/summary")
    assert response.status_code == 200
    assert '"cached": true' in response.text


@pytest.mark.parametrize(
    "host",
    ["127.0.0.1", "localhost", "10.0.0.5", "192.168.1.1", "169.254.169.254", "0.0.0.0", "::1", "239.1.1.1"],
)
def test_private_addresses_blocked(host):
    with pytest.raises(ValueError, match="private or internal"):
        live.resolve_public_address(host, 80)


def test_non_http_scheme_blocked():
    with pytest.raises(ValueError, match="http"):
        live.LiveDataService.validate_json_response("file:///etc/passwd")


PUBLIC_IP = "93.184.216.34"


def _fake_network(monkeypatch, handler):
    def resolve(host, _port):
        if host == "api.example.com":
            return PUBLIC_IP
        raise ValueError("API URL points to a private or internal network address, which is not allowed.")

    real_client = httpx.Client
    monkeypatch.setattr(live, "resolve_public_address", resolve)
    monkeypatch.setattr(
        live.httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )


def test_request_goes_to_checked_address(monkeypatch):
    seen = {}

    def handler(request):
        seen["host"] = request.url.host
        seen["header"] = request.headers["host"]
        return httpx.Response(200, json={"price": "1"})

    _fake_network(monkeypatch, handler)
    data = live.LiveDataService.validate_json_response("http://api.example.com/price")
    assert data == {"price": "1"}
    assert seen == {"host": PUBLIC_IP, "header": "api.example.com"}


def test_redirect_to_internal_address_blocked(monkeypatch):
    def handler(_request):
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data"})

    _fake_network(monkeypatch, handler)
    with pytest.raises(ValueError, match="private or internal"):
        live.LiveDataService.validate_json_response("http://api.example.com/price")
