// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import type { SpectralIndexCode, SpectralTimeseriesResponse } from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import {
  LOAMGRID_AXIS_THEME,
  type LoamGridChartOption,
} from "@/lib/charts/loamgrid-echarts-theme";
import { LoamGridChart } from "@/components/charts/LoamGridChart";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";

export interface SpectralTrendChartProps {
  timeseries: SpectralTimeseriesResponse | null;
  indexCode: SpectralIndexCode;
}

export function SpectralTrendChart({
  timeseries,
  indexCode,
}: SpectralTrendChartProps) {
  const ttl = useTranslations("timeline");
  const tsp = useTranslations("spectral");

  const points = React.useMemo(() => timeseries?.data.points ?? [], [timeseries]);
  const is20m = indexCode === "ndmi" || indexCode === "ndre";

  const option = React.useMemo<LoamGridChartOption>(() => {
    const xLabels = points.map((p) => p.acquired_at.slice(0, 10));
    const medianSeries = points.map((p) =>
      p.status === "ready" && p.median_value !== null && p.median_value !== undefined
        ? Number(p.median_value.toFixed(3))
        : null,
    );
    const p10Series = points.map((p) =>
      p.status === "ready" && p.p10_value !== null && p.p10_value !== undefined
        ? Number(p.p10_value.toFixed(3))
        : null,
    );
    const p90Series = points.map((p) =>
      p.status === "ready" && p.p90_value !== null && p.p90_value !== undefined
        ? Number(p.p90_value.toFixed(3))
        : null,
    );

    const primaryColor = indexCode === "ndmi" ? "#0284C7" : "#155734";

    return {
      xAxis: {
        type: "category",
        data: xLabels,
        ...LOAMGRID_AXIS_THEME,
      },
      yAxis: {
        type: "value",
        min: -0.5,
        max: 1.0,
        ...LOAMGRID_AXIS_THEME,
      },
      series: [
        {
          name: ttl("seriesMedian", { index: indexCode.toUpperCase() }),
          type: "line",
          data: medianSeries,
          connectNulls: false,
          symbol: "circle",
          symbolSize: 7,
          lineStyle: {
            color: primaryColor,
            width: 2,
            type: "dashed",
          },
          itemStyle: {
            color: "#FFFFFF",
            borderColor: primaryColor,
            borderWidth: 2,
          },
        },
        {
          name: ttl("seriesP90"),
          type: "line",
          data: p90Series,
          connectNulls: false,
          symbol: "none",
          lineStyle: {
            color: "#94A3B8",
            width: 1,
            type: "dotted",
          },
          itemStyle: { color: "#94A3B8" },
        },
        {
          name: ttl("seriesP10"),
          type: "line",
          data: p10Series,
          connectNulls: false,
          symbol: "none",
          lineStyle: {
            color: "#94A3B8",
            width: 1,
            type: "dotted",
          },
          itemStyle: { color: "#94A3B8" },
        },
      ],
    };
  }, [points, indexCode, ttl]);

  return (
    <section className="overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)">
      <div className="flex flex-wrap items-start justify-between gap-2 px-3.5 py-3 text-xs">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <h4 className="font-display font-semibold text-(--lg-ink-primary)">
              {ttl("trendTitle")}
            </h4>
            {is20m ? (
              <span className="tabular-data rounded-full border border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) px-2 py-0.5 text-[10px] font-semibold text-(--lg-badge-estimated-text)">
                {tsp("native20mBadge")}
              </span>
            ) : null}
          </div>
          <p className="mt-0.5 text-[11px] text-(--lg-ink-secondary)">{ttl("trendSubtitle")}</p>
        </div>

        {timeseries ? (
          <EpistemicBadge badge={timeseries.provenance.epistemic_badge} />
        ) : null}
      </div>

      <div className="px-3.5 pb-3">
        {points.length === 0 ? (
          <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-4 text-xs text-(--lg-ink-secondary)">
            {ttl("trendEmpty")}
          </div>
        ) : (
          <LoamGridChart
            option={option}
            height={220}
            ariaLabel={ttl("trendChartAriaLabel")}
          />
        )}
      </div>

      {timeseries ? (
        <ProvenanceStrip provenance={normalizeProvenance(timeseries.provenance)} />
      ) : null}
    </section>
  );
}
