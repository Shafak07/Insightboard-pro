"use client";

import { useQuery } from "@tanstack/react-query";

import { getDatasetChartData } from "@/lib/datasets";
import type { ChartDataQuery } from "@/lib/widget-data";

export function useDatasetChartData(
  datasetId: string,
  enabled = true,
  options?: ChartDataQuery
) {
  return useQuery({
    queryKey: ["dataset-chart-data", datasetId, options ?? null],
    queryFn: () => getDatasetChartData(datasetId, options),
    enabled: enabled && Boolean(datasetId),
    staleTime: 5 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
  });
}
