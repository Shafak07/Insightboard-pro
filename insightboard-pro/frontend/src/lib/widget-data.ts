import type { DashboardWidget } from "@/lib/dashboards";

/** Chart-data request options; the server groups and totals every row with them. */
export interface ChartDataQuery {
  x_col?: string;
  y_col?: string;
  group_by?: string;
  aggregation?: string;
}

/** Chart types drawn from values grouped by the x column. Scatter and heatmap use raw rows. */
const GROUPED_CHART_TYPES = new Set(["bar", "line", "area"]);

/**
 * The chart-data parameters a dashboard widget needs, so charts and metric
 * cards show totals over the whole dataset rather than a sample.
 * Mirrors chart_query_for_widget in backend/services/dashboard_service.py,
 * which the public share page uses.
 */
export function chartQueryForWidget(widget: DashboardWidget): ChartDataQuery | undefined {
  const cfg = widget.chart_config;
  if (!cfg) return undefined;
  const aggregation = cfg.aggregation || "sum";

  if (widget.type === "metric" || cfg.chart_type === "metric") {
    const column = cfg.y_col || cfg.x_col;
    return column ? { y_col: column, aggregation } : undefined;
  }
  if (
    widget.type === "chart" &&
    GROUPED_CHART_TYPES.has(String(cfg.chart_type)) &&
    cfg.x_col &&
    cfg.y_col
  ) {
    return {
      x_col: cfg.x_col,
      y_col: cfg.y_col,
      group_by: cfg.group_by || undefined,
      aggregation,
    };
  }
  return undefined;
}
