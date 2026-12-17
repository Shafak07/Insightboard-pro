"""Build a compact version of a dataset's EDA profile to send to the AI.

The stored profile holds hundreds of sample rows and a point for every day of
the trend. Sent whole, a 700-row CSV comes to about 59,000 tokens, far above
the 8,000 tokens per minute that Groq's free tier allows. The AI only needs
per-column statistics, a thinned trend and a few example rows, which fit in a
few thousand tokens.
"""

from __future__ import annotations

import json
from typing import Any

import pandas as pd

MAX_COLUMNS = 40
TOP_VALUES = 5
TREND_POINTS = 12
EXAMPLE_ROWS = 5
# About 3,000 tokens; keeps a request well under the free tier's 8,000-token limit
MAX_CONTEXT_CHARS = 12_000


def _round(value: Any) -> Any:
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return value


def _column_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {}
    df = pd.DataFrame(rows).iloc[:, :MAX_COLUMNS]
    stats: dict[str, Any] = {}
    for col in df.columns:
        series = df[col]
        info: dict[str, Any] = {"missing": int(series.isna().sum())}
        non_null = series.dropna()
        numeric = pd.to_numeric(non_null, errors="coerce")
        if len(non_null) and numeric.notna().all():
            info.update(
                type="number",
                min=_round(numeric.min()),
                max=_round(numeric.max()),
                mean=_round(numeric.mean()),
                median=_round(numeric.median()),
                sum=_round(numeric.sum()),
            )
        else:
            dates = pd.to_datetime(non_null, errors="coerce", utc=True, format="mixed")
            if len(non_null) and dates.notna().all():
                info.update(
                    type="date",
                    min=str(dates.min().date()),
                    max=str(dates.max().date()),
                )
            else:
                counts = non_null.astype(str).value_counts()
                info.update(
                    type="text",
                    distinct=int(counts.size),
                    top_values={str(k): int(v) for k, v in counts.head(TOP_VALUES).items()},
                )
        stats[str(col)] = info
    return stats


def _thin_trend(trends: Any) -> Any:
    if not isinstance(trends, dict):
        return None
    points = trends.get("points")
    if not isinstance(points, list) or not points:
        return {k: v for k, v in trends.items() if k != "points"} or None
    step = max(1, len(points) // TREND_POINTS)
    thinned = points[::step][:TREND_POINTS]
    if thinned[-1] is not points[-1]:
        thinned.append(points[-1])
    return {
        "date_column": trends.get("date_col"),
        "value_column": trends.get("value_col"),
        "direction": trends.get("trend"),
        "points": [
            {
                "date": str(p.get("date", ""))[:10],
                "value": _round(p.get("value")),
                "avg_30": _round(p.get("ma30")),
            }
            for p in thinned
            if isinstance(p, dict)
        ],
    }


def _sample_note(sample_rows: int, summary: Any) -> str:
    total = summary.get("rows") if isinstance(summary, dict) else None
    if isinstance(total, int) and total > sample_rows:
        return (
            f"column_stats come from a sample of {sample_rows} of the {total} rows. "
            "Counts and sums cover the sample only: do not present them as totals "
            "for the whole dataset, and compute shares against the sample size."
        )
    return f"column_stats cover all {sample_rows} rows."


def compact_profile(eda_profile: dict[str, Any] | None) -> dict[str, Any]:
    """Return the parts of an EDA profile the AI needs, in a few thousand tokens."""
    eda = eda_profile if isinstance(eda_profile, dict) else {}
    sample = eda.get("chart_sample") or eda.get("preview_sample") or []
    sample = [r for r in sample if isinstance(r, dict)]
    examples = eda.get("preview_sample") or sample

    context: dict[str, Any] = {
        "summary": eda.get("summary"),
        "quality": eda.get("quality"),
        "column_stats": _column_stats(sample),
        "column_stats_note": _sample_note(len(sample), eda.get("summary")),
        "correlations": eda.get("correlations"),
        "trend": _thin_trend(eda.get("trends")),
        "example_rows": [r for r in examples if isinstance(r, dict)][:EXAMPLE_ROWS],
    }
    context = {k: v for k, v in context.items() if v not in (None, {}, [])}

    # Drop the least important parts first if a very wide dataset is still too big
    for key in ("example_rows", "trend", "correlations"):
        if len(json.dumps(context, default=str)) <= MAX_CONTEXT_CHARS:
            break
        context.pop(key, None)
    return context


def compact_profile_json(eda_profile: dict[str, Any] | None) -> str:
    text = json.dumps(compact_profile(eda_profile), default=str)
    return text[:MAX_CONTEXT_CHARS]
