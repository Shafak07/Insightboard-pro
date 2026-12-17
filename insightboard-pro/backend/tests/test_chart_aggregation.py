"""Tests for chart data grouped over every row."""

import pandas as pd

from services.chart_aggregation_service import aggregate_chart_data, aggregate_total
from services.dashboard_service import chart_query_for_widget, public_widget_payload

DF = pd.DataFrame(
    {
        "region": ["East", "East", "North", "West", "West", "West"],
        "product": ["A", "B", "A", "A", "B", "B"],
        "revenue": [100, 50, 120, 10, 20, 30],
        "date": ["2026-01-03", "2026-01-01", "2026-01-02", "2026-01-02", "2026-01-01", "2026-01-03"],
    }
)


def bar_widget(**config):
    return {"type": "chart", "chart_config": {"chart_type": "bar", "x_col": "region", "y_col": "revenue", **config}}


def test_bar_groups_every_row_largest_first():
    rows, aggregated = aggregate_chart_data(DF, **chart_query_for_widget(bar_widget()))
    assert aggregated
    assert rows == [
        {"region": "East", "revenue": 150},
        {"region": "North", "revenue": 120},
        {"region": "West", "revenue": 60},
    ]


def test_avg_means_mean():
    rows, _ = aggregate_chart_data(DF, x_col="region", y_col="revenue", group_by=None, aggregation="avg")
    assert {"region": "West", "revenue": 20.0} in rows


def test_count():
    rows, _ = aggregate_chart_data(DF, x_col="region", y_col="revenue", group_by=None, aggregation="count")
    assert {"region": "West", "revenue": 3} in rows


def test_date_axis_kept_in_order():
    rows, _ = aggregate_chart_data(DF, x_col="date", y_col="revenue", group_by=None)
    assert [r["date"] for r in rows] == ["2026-01-01", "2026-01-02", "2026-01-03"]
    assert sum(r["revenue"] for r in rows) == DF.revenue.sum()


def test_long_date_axis_regrouped_not_cut_off():
    days = pd.date_range("2026-01-01", periods=400, freq="D")
    df = pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "revenue": 1})
    rows, _ = aggregate_chart_data(df, x_col="date", y_col="revenue", group_by=None, limit=100)
    assert len(rows) <= 100
    assert sum(r["revenue"] for r in rows) == 400


def test_multi_series():
    rows, _ = aggregate_chart_data(DF, x_col="region", y_col="revenue", group_by="product")
    assert {"region": "West", "product": "B", "revenue": 50} in rows
    assert rows[0]["region"] == "East"


def test_metric_total_over_all_rows():
    query = chart_query_for_widget({"type": "metric", "chart_config": {"y_col": "revenue", "aggregation": "sum"}})
    assert query == {"y_col": "revenue", "aggregation": "sum"}
    assert aggregate_total(DF, **query) == [{"revenue": 330}]
    assert aggregate_total(DF, y_col="revenue", aggregation="count") == [{"revenue": 6}]


def test_scatter_and_heatmap_use_raw_rows():
    assert chart_query_for_widget(bar_widget(chart_type="scatter")) == {}
    assert chart_query_for_widget(bar_widget(chart_type="heatmap")) == {}


def test_public_view_keeps_grouped_rows():
    widget = bar_widget()
    rows, aggregated = aggregate_chart_data(DF, **chart_query_for_widget(widget))
    payload = public_widget_payload(widget, {"rows": rows, "aggregated": aggregated})
    assert payload["rows"] == rows
    assert payload["aggregated"] is True
