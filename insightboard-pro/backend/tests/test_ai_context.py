"""Tests for the compact profile sent to the AI."""

import json

from services.ai_context import MAX_CONTEXT_CHARS, compact_profile, compact_profile_json


def make_profile(rows=500, total=728, columns=7):
    sample = [
        {
            "date": f"2026-01-{(i % 28) + 1:02d}T00:00:00",
            "region": ["North", "South", "East", "West"][i % 4],
            "revenue": 1000 + i,
            **{f"extra_{c}": i * c for c in range(columns - 3)},
        }
        for i in range(rows)
    ]
    points = [{"date": f"2026-01-{(i % 28) + 1:02d}", "value": i, "ma7": i, "ma30": i, "trend": "up"} for i in range(total)]
    return {
        "summary": {"rows": total, "columns": columns},
        "quality": {"score": 92.8, "warnings": []},
        "chart_sample": sample,
        "preview_sample": sample[:100],
        "correlations": {"revenue": {"extra_1": 0.5}},
        "trends": {"trend": "up", "date_col": "date", "value_col": "revenue", "points": points},
    }


def test_profile_is_small():
    profile = make_profile()
    assert len(json.dumps(profile)) > 50_000
    assert len(compact_profile_json(profile)) < 6_000


def test_column_stats_by_type():
    stats = compact_profile(make_profile())["column_stats"]
    assert stats["revenue"]["type"] == "number"
    assert stats["revenue"]["min"] == 1000 and stats["revenue"]["max"] == 1499
    assert stats["region"]["type"] == "text"
    assert stats["region"]["top_values"] == {"North": 125, "South": 125, "East": 125, "West": 125}
    assert stats["date"]["type"] == "date"


def test_sample_note_warns_about_partial_totals():
    note = compact_profile(make_profile())["column_stats_note"]
    assert "500 of the 728" in note


def test_trend_thinned():
    trend = compact_profile(make_profile())["trend"]
    assert 10 <= len(trend["points"]) <= 13


def test_wide_dataset_stays_under_limit():
    profile = make_profile(rows=200, columns=60)
    assert len(compact_profile_json(profile)) <= MAX_CONTEXT_CHARS


def test_empty_profile():
    assert compact_profile(None) == {"column_stats_note": "column_stats cover all 0 rows."}
    assert compact_profile_json({}) == '{"column_stats_note": "column_stats cover all 0 rows."}'
