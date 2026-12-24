// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import type {
  SoilComparisonResponse,
  SoilDepthInterval,
  SoilPropertyCode,
} from "@/lib/api/client";
import {
  LOAMGRID_AXIS_THEME,
  modeledLineSeries,
  type LoamGridChartOption,
} from "@/lib/charts/loamgrid-echarts-theme";
import { LoamGridChart } from "@/components/charts/LoamGridChart";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";

export interface SoilComparisonChartProps {
  comparison: SoilComparisonResponse | null;
  selectedProperty: SoilPropertyCode;
}

const DEPTH_INTERVALS: readonly SoilDepthInterval[] = [
  "0-5cm",
  "5-15cm",
  "15-30cm",
  "30-60cm",
  "60-100cm",
  "100-200cm",
];

export function SoilComparisonChart({
  comparison,
  selectedProperty,
}: SoilComparisonChartProps) {
  const t = useTranslations("soil");

  const baselineProps = comparison?.modeled_baseline.data.properties ?? [];
  const activeBaseline =
    baselineProps.find((p) => p.property_code === selectedProperty) ?? baselineProps[0] ?? null;
  const activePropCode = activeBaseline?.property_code ?? selectedProperty;

  const deltasForProp = React.useMemo(
    () =>
      (comparison?.depth_aligned_deltas ?? []).filter(
        (d) => d.property_code === activePropCode,
      ),
    [comparison, activePropCode],
  );

  const hasBaselinePoints = Boolean(
    activeBaseline?.depths?.some((d) => d.status === "available" && d.mean_value !== null),
  );
  const hasMeasuredPoints = deltasForProp.length > 0;

  const chartOption = React.useMemo<LoamGridChartOption>(() => {
    const byDepth = new Map(
      (activeBaseline?.depths ?? []).map((d) => [d.depth_label, d]),
    );
    const meanSeries = DEPTH_INTERVALS.map((label) => {
      const item = byDepth.get(label);
      return item && item.status === "available" ? (item.mean_value ?? null) : null;
    });
    const q05Series = DEPTH_INTERVALS.map((label) => {
      const item = byDepth.get(label);
      return item && item.status === "available" ? (item.q05_value ?? null) : null;
    });
    const q95Series = DEPTH_INTERVALS.map((label) => {
      const item = byDepth.get(label);
      return item && item.status === "available" ? (item.q95_value ?? null) : null;
    });

    // Plot verified lab points strictly unblended (no connecting line) aligned to matched depth interval
    const measuredSeries: Array<number | null> = DEPTH_INTERVALS.map((label) => {
      const match = deltasForProp.find((d) => d.matched_soilgrids_depth_label === label);
      return match ? match.lab_measured_value : null;
    });

    const unitSuffix = activeBaseline?.unit ?? deltasForProp[0]?.unit ?? "";

    return {
      xAxis: {
        type: "category",
        data: [...DEPTH_INTERVALS],
        ...LOAMGRID_AXIS_THEME,
      },
      yAxis: {
        type: "value",
        name: unitSuffix,
        nameTextStyle: { color: "#4A554E", fontSize: 11 },
        ...LOAMGRID_AXIS_THEME,
      },
      series: [
        modeledLineSeries({
          name: t("seriesEstimated"),
          data: meanSeries,
        }),
        {
          name: t("seriesEstimatedQ05"),
          type: "line",
          data: q05Series,
          connectNulls: false,
          symbol: "none",
          lineStyle: { color: "#94A3B8", width: 1, type: "dotted" },
        },
        {
          name: t("seriesEstimatedQ95"),
          type: "line",
          data: q95Series,
          connectNulls: false,
          symbol: "none",
          lineStyle: { color: "#94A3B8", width: 1, type: "dotted" },
        },
        {
          name: t("seriesMeasured"),
          type: "line",
          data: measuredSeries,
          connectNulls: false,
          symbol: "circle",
          symbolSize: 10,
          lineStyle: { width: 0, opacity: 0 },
          itemStyle: {
            color: "#155734",
            borderColor: "#FFFFFF",
            borderWidth: 2,
          },
        },
      ],
    };
  }, [activeBaseline, deltasForProp, t]);

  return (
    <section
      aria-label={t("comparisonTitle")}
      className="min-w-0 max-w-full overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)"
    >
      <div className="border-b border-(--lg-border) px-3.5 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
            {t("comparisonTitle")}
          </h3>
          <div className="flex items-center gap-1">
            <EpistemicBadge badge="ESTIMATED" />
            <EpistemicBadge badge="MEASURED" />
          </div>
        </div>
        <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("comparisonSubtitle")}</p>
      </div>

      <div className="min-w-0 max-w-full space-y-3 p-3.5">
        {!hasBaselinePoints && !hasMeasuredPoints ? (
          <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-4 text-xs text-(--lg-ink-secondary)">
            {t("comparisonEmpty")}
          </div>
        ) : (
          <LoamGridChart
            option={chartOption}
            height={230}
            ariaLabel={t("comparisonTitle")}
          />
        )}

        {deltasForProp.length > 0 ? (
          <div className="space-y-2">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-(--lg-ink-muted)">
              {t("deltaHeading")}
            </div>
            <div className="space-y-2">
              {deltasForProp.map((delta) => {
                const diff = delta.delta_measured_minus_estimated;
                const diffFormatted =
                  diff === null || diff === undefined
                    ? "—"
                    : `${diff >= 0 ? "+" : ""}${diff.toFixed(2)} ${delta.unit}`;
                return (
                  <div
                    key={`${delta.sample_id}:${delta.analyte_code}`}
                    className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                        {delta.sample_code} · {delta.sample_depth_label}
                      </span>
                      <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                        {delta.sampled_at}
                      </span>
                    </div>
                    <div className="mt-2 grid grid-cols-3 gap-2">
                      <div>
                        <div className="flex items-center gap-1 text-[10px] text-(--lg-ink-muted)">
                          <span>{t("deltaEstimatedLabel")}</span>
                          <EpistemicBadge badge="ESTIMATED" />
                        </div>
                        <div className="tabular-data mt-1 font-medium text-(--lg-ink-primary)">
                          {delta.soilgrids_mean_value !== null && delta.soilgrids_mean_value !== undefined
                            ? `${delta.soilgrids_mean_value} ${delta.unit}`
                            : "—"}
                        </div>
                      </div>
                      <div>
                        <div className="flex items-center gap-1 text-[10px] text-(--lg-ink-muted)">
                          <span>{t("deltaMeasuredLabel")}</span>
                          <EpistemicBadge badge="MEASURED" />
                        </div>
                        <div className="tabular-data mt-1 font-semibold text-(--lg-pine)">
                          {delta.lab_measured_value} {delta.unit}
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] text-(--lg-ink-muted)">{t("deltaDiffLabel")}</div>
                        <div className="tabular-data mt-1 font-semibold text-(--lg-ink-primary)">
                          {diffFormatted}
                        </div>
                      </div>
                    </div>
                    {delta.conversion_note ? (
                      <div className="mt-2 border-t border-(--lg-border) pt-1.5 text-[10px] leading-relaxed text-(--lg-ink-muted)">
                        {delta.conversion_note}
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          </div>
        ) : null}
      </div>
    </section>
  );
}
