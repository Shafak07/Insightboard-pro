"""Tests for queueing uploaded datasets."""

import os
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api.routes import datasets as dataset_routes
from core.auth import get_current_user
from core.database import get_db
from main import app
from models.dataset import DatasetStatus

USER_ID = str(uuid.uuid4())


class FakeSession:
    def __init__(self):
        self.added = []
        self.commits = 0

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.commits += 1


@pytest.fixture
def upload_client(monkeypatch, tmp_path):
    session = FakeSession()

    async def fake_db():
        yield session

    async def no_profile(*args, **kwargs):
        return None

    monkeypatch.setenv("UPLOAD_TEMP_DIR", str(tmp_path))
    dataset_routes.get_settings.cache_clear()
    monkeypatch.setattr(dataset_routes, "ensure_profile_async", no_profile)
    app.dependency_overrides[get_db] = fake_db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=USER_ID, email="user@example.com", full_name=None, avatar_url=None
    )
    yield TestClient(app), session, tmp_path
    app.dependency_overrides.clear()
    dataset_routes.get_settings.cache_clear()


def post_csv(client):
    return client.post(
        "/api/v1/datasets/upload",
        files={"file": ("sales.csv", b"a,b\n1,2\n", "text/csv")},
        data={"name": "Sales"},
    )


def test_upload_queues_processing(upload_client, monkeypatch):
    client, session, tmp_path = upload_client
    queued = []
    monkeypatch.setattr(
        dataset_routes.process_dataset_task, "delay", lambda *args: queued.append(args)
    )

    res = post_csv(client)

    assert res.status_code == 200
    assert res.json()["data"]["status"] == "processing"
    assert len(queued) == 1
    assert os.path.exists(queued[0][1])
    assert session.added[0].status == DatasetStatus.processing


def test_unreachable_queue_marks_upload_failed(upload_client, monkeypatch):
    client, session, tmp_path = upload_client

    def broken_delay(*args):
        raise ConnectionError("broker unreachable")

    monkeypatch.setattr(dataset_routes.process_dataset_task, "delay", broken_delay)

    res = post_csv(client)

    assert res.status_code == 503
    ds = session.added[0]
    assert ds.status == DatasetStatus.error
    assert ds.error_message
    assert session.commits == 2
    assert os.listdir(tmp_path) == []
