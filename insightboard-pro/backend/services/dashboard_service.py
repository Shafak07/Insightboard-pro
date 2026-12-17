"""Dashboard helpers: slug generation, serialization."""

from __future__ import annotations

import secrets
import string
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.dashboard import Dashboard, DashboardTheme

_SLUG_ALPHABET = string.ascii_lowercase + string.digits


def generate_public_slug(length: int = 8) -> str:
    return "".join(secrets.choice(_SLUG_ALPHABET) for _ in range(length))


async def ensure_unique_slug(db: AsyncSession, length: int = 8) -> str:
    for _ in range(32):
        slug = generate_public_slug(length)
        exists = (
            await db.execute(select(Dashboard.id).where(Dashboard.public_slug == slug))
        ).scalar_one_or_none()
        if exists is None:
            return slug
    raise RuntimeError("Could not allocate unique public slug")


def widgets_to_layout(widgets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build react-grid-layout items from widget grid_position fields."""
    layout: list[dict[str, Any]] = []
    for w in widgets:
        wid = str(w.get("id", ""))
        pos = w.get("grid_position") or {}
        layout.append(
            {
                "i": wid,
                "x": int(pos.get("x", 0)),
                "y": int(pos.get("y", 0)),
                "w": int(pos.get("w", 4)),
                "h": int(pos.get("h", 3)),
                "minW": 2,
                "minH": 2,
            }
        )
    return layout


def sync_widgets_from_layout(
    widgets: list[dict[str, Any]],
    layout: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Update widget grid_position from layout drag/resize events."""
    by_id = {str(item.get("i")): item for item in layout}
    updated: list[dict[str, Any]] = []
    for w in widgets:
        wid = str(w.get("id", ""))
        item = by_id.get(wid)
        if item:
            w = {**w, "grid_position": {
                "x": int(item.get("x", 0)),
                "y": int(item.get("y", 0)),
                "w": int(item.get("w", 4)),
                "h": int(item.get("h", 3)),
            }}
        updated.append(w)
    return updated


def dashboard_to_detail(row: Dashboard) -> dict[str, Any]:
    layout = row.layout if isinstance(row.layout, list) else []
    widgets = row.widgets if isinstance(row.widgets, list) else []
    if not layout and widgets:
        layout = widgets_to_layout(widgets)
    return {
        "id": row.id,
        "title": row.title,
        "description": row.description,
        "layout": layout,
        "widgets": widgets,
        "is_public": row.is_public,
        "public_slug": row.public_slug,
        "theme": row.theme,
        "refresh_interval": row.refresh_interval,
        "view_count": row.view_count,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def clone_dashboard_row(row: Dashboard, *, new_user_id: uuid.UUID | None = None) -> dict[str, Any]:
    layout = row.layout if isinstance(row.layout, list) else []
    widgets = row.widgets if isinstance(row.widgets, list) else []
    return {
        "user_id": new_user_id or row.user_id,
        "title": f"{row.title} (copy)",
        "description": row.description,
        "layout": layout,
        "widgets": widgets,
        "is_public": False,
        "theme": row.theme,
        "refresh_interval": row.refresh_interval,
        "view_count": 0,
    }


# Chart types drawn from values grouped by the x column; scatter plots and
# heatmaps need the raw rows instead.
GROUPED_CHART_TYPES = frozenset({"bar", "line", "area"})


def chart_query_for_widget(widget: dict[str, Any]) -> dict[str, Any]:
    """The chart-data parameters a widget needs, so totals cover every row.

    The frontend builds the same parameters (lib/widget-data.ts) for the owner's view.
    """
    config = widget.get("chart_config") if isinstance(widget.get("chart_config"), dict) else {}
    aggregation = config.get("aggregation") or "sum"
    if widget.get("type") == "metric" or config.get("chart_type") == "metric":
        column = config.get("y_col") or config.get("x_col")
        return {"y_col": column, "aggregation": aggregation} if column else {}
    if (
        widget.get("type") == "chart"
        and config.get("chart_type") in GROUPED_CHART_TYPES
        and config.get("x_col")
        and config.get("y_col")
    ):
        return {
            "x_col": config["x_col"],
            "y_col": config["y_col"],
            "group_by": config.get("group_by") or None,
            "aggregation": aggregation,
        }
    return {}


PUBLIC_TABLE_ROWS = 12
PUBLIC_TABLE_COLUMNS = 8


def public_widget_payload(widget: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """Trim chart data to what a widget shows, for public (signed-out) viewers.

    Charts and metrics keep only their configured columns; tables keep the rows
    and columns the table displays. Correlations are only kept for heatmaps.
    """
    rows = [r for r in (data.get("rows") or []) if isinstance(r, dict)]
    config = widget.get("chart_config") if isinstance(widget.get("chart_config"), dict) else {}
    correlations = None

    if widget.get("type") == "table":
        columns = list(rows[0].keys())[:PUBLIC_TABLE_COLUMNS] if rows else []
        rows = rows[:PUBLIC_TABLE_ROWS]
    else:
        columns = [
            c for c in (config.get("x_col"), config.get("y_col"), config.get("group_by")) if c
        ]
        if config.get("chart_type") == "heatmap":
            correlations = data.get("correlations")

    keep = set(columns)
    metadata = [
        m
        for m in (data.get("columns_metadata") or [])
        if isinstance(m, dict) and m.get("column_name") in keep
    ]
    return {
        "rows": [{k: v for k, v in r.items() if k in keep} for r in rows],
        "total_rows": data.get("total_rows", 0),
        "columns_metadata": metadata,
        "correlations": correlations,
        "source": data.get("source", "storage"),
        "aggregated": bool(data.get("aggregated")),
    }
