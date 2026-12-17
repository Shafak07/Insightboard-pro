"""Server-side chart aggregation with Pandas, over every row of a dataset.

Aggregated rows use the dataset's own column names, for example
{"region": "East", "revenue": 25555500}, so the chart renderer, the dashboard
cards and the public share page can all read them the same way.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

# "avg" is what the frontend sends; it means the same as "mean"
AGGREGATIONS = frozenset({"sum", "mean", "avg", "count", "min", "max", "median"})
# Bar-style charts show at most this many groups, largest first
TOP_GROUPS = 50


def _agg_func(name: str | None) -> str:
    n = (name or "sum").lower()
    if n == "avg":
        return "mean"
    return n if n in AGGREGATIONS else "sum"


def _is_ordered_axis(values: pd.Series) -> bool:
    """True for dates and numbers, which should be plotted in order, not by size."""
    sample = values.dropna().head(200)
    if sample.empty:
        return False
    if pd.api.types.is_numeric_dtype(sample) or pd.api.types.is_datetime64_any_dtype(sample):
        return True
    parsed = pd.to_datetime(sample.astype(str), errors="coerce", format="mixed")
    return bool(parsed.notna().mean() > 0.9)


def _sort_key(values: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(values):
        return values
    parsed = pd.to_datetime(values.astype(str), errors="coerce", format="mixed")
    return parsed if parsed.notna().any() else values.astype(str)


def _coarser_dates(work: pd.DataFrame, x: str, limit: int, group) -> pd.DataFrame | None:
    """Regroup a date axis by week, then month, until it fits in `limit` points.

    Grouping again from the raw rows keeps averages and counts correct.
    """
    dates = pd.to_datetime(work[x].astype(str), errors="coerce", format="mixed")
    if dates.notna().mean() < 0.9:
        return None
    for period in ("W", "M", "Q", "Y"):
        bucketed = work.assign(**{x: dates.dt.to_period(period).dt.start_time.dt.strftime("%Y-%m-%d")})
        out = group(bucketed.dropna(subset=[x]))
        if len(out) <= limit:
            return out
    return None


def aggregate_total(df: pd.DataFrame, *, y_col: str, aggregation: str = "sum") -> list[dict[str, Any]]:
    """One row holding the aggregate of y_col over every row (for metric cards)."""
    agg = _agg_func(aggregation)
    if y_col not in df.columns:
        return []
    if agg == "count":
        value = int(df[y_col].count())
    else:
        numeric = pd.to_numeric(df[y_col], errors="coerce").dropna()
        value = numeric.agg(agg) if len(numeric) else None
    return [{y_col: _json_safe(value)}]


def aggregate_chart_data(
    df: pd.DataFrame,
    *,
    x_col: str | None,
    y_col: str | None,
    group_by: str | None,
    aggregation: str = "sum",
    limit: int = 500,
) -> tuple[list[dict[str, Any]], bool]:
    """
    Group every row by the x column (and group_by, for multi-series charts) and
    aggregate y. Returns (rows, aggregated_flag). Rows that cannot be grouped
    fall back to the first `limit` raw rows with aggregated_flag False.
    """
    agg = _agg_func(aggregation)
    x = x_col if x_col and x_col in df.columns else None
    series = group_by if group_by and group_by in df.columns and group_by != x else None
    if x is None and series is not None:
        x, series = series, None

    if x is None or not y_col or y_col not in df.columns:
        n = min(limit, len(df))
        return [
            {k: _json_safe(v) for k, v in rec.items()}
            for rec in df.head(n).to_dict(orient="records")
        ], False

    keys = [x] + ([series] if series else [])
    work = df[keys + [y_col]] if y_col not in keys else df[keys].assign(**{f"__{y_col}": df[y_col]})
    value_col = y_col if y_col not in keys else f"__{y_col}"
    if agg != "count":
        work = work.assign(**{value_col: pd.to_numeric(work[value_col], errors="coerce")})
        work = work.dropna(subset=[value_col])

    def group(frame: pd.DataFrame) -> pd.DataFrame:
        grouped = frame.groupby(keys, dropna=False)[value_col]
        result = (grouped.count() if agg == "count" else grouped.agg(agg)).reset_index()
        return result.rename(columns={value_col: y_col}) if value_col != y_col else result

    out = group(work)

    if _is_ordered_axis(df[x]):
        # Dates and numbers: keep axis order so line charts read left to right
        if len(out) > limit:
            coarser = _coarser_dates(work, x, limit, group)
            if coarser is not None:
                out = coarser
        out = out.assign(_order=_sort_key(out[x])).sort_values("_order").drop(columns="_order")
        out = out.head(limit)
    else:
        # Categories: largest groups first
        totals = out.groupby(x, dropna=False)[y_col].sum().sort_values(ascending=False)
        top = set(totals.head(TOP_GROUPS).index)
        out = out[out[x].isin(top)]
        out = out.assign(_rank=out[x].map({k: i for i, k in enumerate(totals.index)}))
        out = out.sort_values(["_rank"] + ([series] if series else [])).drop(columns="_rank")
        out = out.head(limit)

    rows = [
        {col: _json_safe(val) for col, val in rec.items()}
        for rec in out.to_dict(orient="records")
    ]
    return rows, True


def _json_safe(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, (np.floating, float)):
        if np.isnan(val) or np.isinf(val):
            return None
        return float(val)
    if isinstance(val, (np.integer, int)):
        return int(val)
    if isinstance(val, (pd.Timestamp,)):
        return val.isoformat()
    if pd.isna(val):
        return None
    return val
