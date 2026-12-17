"""Tests for public (signed-out) dashboard widget data."""

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api.routes import dashboards as dash_routes
from core.database import get_db
from main import app
from services.dashboard_service import public_widget_payload
from services.dataset_data_service import build_chart_payload

OWNER_ID = uuid.uuid4()
DATASET_ID = uuid.uuid4()

ROWS = [
    {"month": f"M{i}", "sales": i * 10, "region": "North", "email": f"user{i}@example.com", **{f"c{j}": j for j in range(10)}}
    for i in range(20)
]
METADATA = [{"column_name": c} for c in ROWS[0]]
CHART_DATA = {
    "rows": ROWS,
    "total_rows": 20,
    "columns_metadata": METADATA,
    "correlations": {"sales": {"c1": 0.5}},
    "source": "stored_sample",
}


def chart_widget(**config):
    return {
        "id": "w1",
        "type": "chart",
        "dataset_id": str(DATASET_ID),
        "chart_config": {"chart_type": "bar", "x_col": "month", "y_col": "sales", **config},
    }


def test_chart_keeps_only_its_columns():
    out = public_widget_payload(chart_widget(), CHART_DATA)
    assert all(set(r) == {"month", "sales"} for r in out["rows"])
    assert len(out["rows"]) == 20
    assert [m["column_name"] for m in out["columns_metadata"]] == ["month", "sales"]
    assert out["correlations"] is None


def test_group_by_column_kept():
    out = public_widget_payload(chart_widget(group_by="region"), CHART_DATA)
    assert set(out["rows"][0]) == {"month", "sales", "region"}


def test_heatmap_keeps_correlations():
    out = public_widget_payload(chart_widget(chart_type="heatmap"), CHART_DATA)
    assert out["correlations"] == CHART_DATA["correlations"]


def test_table_limited_to_displayed_rows_and_columns():
    widget = {"id": "t1", "type": "table", "dataset_id": str(DATASET_ID)}
    out = public_widget_payload(widget, CHART_DATA)
    assert len(out["rows"]) == 12
    assert list(out["rows"][0]) == list(ROWS[0])[:8]


def test_build_chart_payload_uses_stored_sample():
    row = SimpleNamespace(
        eda_profile={"chart_sample": ROWS, "correlations": {"a": {"b": 1.0}}},
        storage_path="unused",
        row_count=20,
        columns_metadata=METADATA,
    )
    out = build_chart_payload(row)
    assert out["source"] == "stored_sample"
    assert out["rows"] == ROWS
    assert out["correlations"] == {"a": {"b": 1.0}}


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class FakeSession:
    def __init__(self, results):
        self.results = list(results)
        self.statements = []

    async def execute(self, stmt):
        self.statements.append(stmt)
        return FakeResult(self.results.pop(0))


@pytest.fixture
def run(monkeypatch):
    async def no_cache(_key):
        return None

    async def store(*_args, **_kwargs):
        return None

    monkeypatch.setattr(dash_routes, "cache_get", no_cache)
    monkeypatch.setattr(dash_routes, "cache_set", store)
    monkeypatch.setattr(dash_routes, "build_chart_payload", lambda _row, **_kw: CHART_DATA)

    def call(results, widget_id="w1"):
        session = FakeSession(results)

        async def fake_db():
            yield session

        app.dependency_overrides[get_db] = fake_db
        try:
            response = TestClient(app).get(
                f"/api/v1/dashboards/public/abc12345/widgets/{widget_id}/data"
            )
        finally:
            app.dependency_overrides.clear()
        return response, session

    return call


DASHBOARD = SimpleNamespace(user_id=OWNER_ID, widgets=[chart_widget()])
DATASET = SimpleNamespace(storage_path="owner/file.csv")


def test_unknown_or_private_dashboard_404(run):
    response, _ = run([None])
    assert response.status_code == 404


def test_widget_not_on_dashboard_404(run):
    response, _ = run([DASHBOARD], widget_id="other")
    assert response.status_code == 404


def test_dataset_not_owned_by_dashboard_owner_404(run):
    response, _ = run([DASHBOARD, None])
    assert response.status_code == 404


def test_returns_trimmed_data_for_owner_dataset(run):
    response, session = run([DASHBOARD, DATASET])
    assert response.status_code == 200
    rows = response.json()["data"]["rows"]
    assert rows and all(set(r) == {"month", "sales"} for r in rows)
    assert "user0@example.com" not in response.text

    params = session.statements[1].compile().params
    assert OWNER_ID in params.values()
    assert DATASET_ID in params.values()
