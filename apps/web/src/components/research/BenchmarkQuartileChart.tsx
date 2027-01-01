// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import type { BenchmarkMetricComparisonItem } from "@/lib/api/client";
import {
  LOAMGRID_AXIS_THEME,
  type LoamGridChartOption,
} from "@/lib/charts/loamgrid-echarts-theme";
import { LoamGridChart } from "@/components/charts/LoamGridChart";
import { cn } from "@/lib/utils";

export interface BenchmarkQuartileChartProps {
  metrics: BenchmarkMetricComparisonItem[];
  className?: string;
}

function escapeHtml(raw: string): string {
  return raw
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function toNum(val: string | number | null | undefined): number | null {
  if (val === null || val === undefined) return null;
  const n = typeof val === "number" ? val : Number(val);
  return Number.isFinite(n) ? n : null;
}

export function BenchmarkQuartileChart({ metrics, className }: BenchmarkQuartileChartProps) {
  const t = useTranslations("benchmarkCompare");

  const readyMetrics = React.useMemo(
    () =>
      metrics.filter(
        (m) => m.status === "ready" && m.p25 !== null && m.p50 !== null && m.p75 !== null,
      ),
    [metrics],
  );

  const [selectedMetricCode, setSelectedMetricCode] = React.useState<string>("");

  const activeMetric = React.useMemo(() => {
    if (readyMetrics.length === 0) return null;
    const match = readyMetrics.find((m) => m.metric_code === selectedMetricCode);
    return match ?? readyMetrics[0]!;
  }, [readyMetrics, selectedMetricCode]);

  const chartOption = React.useMemo<LoamGridChartOption>(() => {
    if (!activeMetric) return {};
    const p25 = toNum(activeMetric.p25);
    const p50 = toNum(activeMetric.p50);
    const p75 = toNum(activeMetric.p75);
    const iqr = toNum(activeMetric.iqr);
    const farmVal = toNum(activeMetric.farm_value);
    if (p25 === null || p50 === null || p75 === null) return {};

    const anchorVals = [p25, p50, p75];
    if (farmVal !== null) anchorVals.push(farmVal);
    const loAnchor = Math.min(...anchorVals);
    const hiAnchor = Math.max(...anchorVals);
    const span = Math.max(hiAnchor - loAnchor, Math.abs(p50) * 0.15, 1);
    const pad = span * 0.2;
    const axisMin = Number((loAnchor - pad).toFixed(4));
    const axisMax = Number((hiAnchor + pad).toFixed(4));

    const bandText = activeMetric.farm_quartile_band
      ? t(`bands.${activeMetric.farm_quartile_band}`)
      : t("notRecordedValue");
    const cohortBandText = activeMetric.cohort_size_band ?? "5-9 farms";

    const tooltipHtml = () => {
      const unit = escapeHtml(activeMetric.unit);
      const rows: string[] = [
        `<div><span>${escapeHtml(t("colP25"))}:</span> <strong>${escapeHtml(String(activeMetric.p25))} ${unit}</strong></div>`,
        `<div><span>${escapeHtml(t("colP50"))}:</span> <strong>${escapeHtml(String(activeMetric.p50))} ${unit}</strong></div>`,
        `<div><span>${escapeHtml(t("colP75"))}:</span> <strong>${escapeHtml(String(activeMetric.p75))} ${unit}</strong></div>`,
        `<div><span>${escapeHtml(t("iqrLabel"))}:</span> <strong>${escapeHtml(String(iqr ?? p75 - p25))} ${unit}</strong></div>`,
        `<div><span>${escapeHtml(t("colYourFarm"))}:</span> <strong>${
          farmVal !== null ? `${escapeHtml(String(activeMetric.farm_value))} ${unit}` : escapeHtml(t("notRecordedValue"))
        }</strong></div>`,
        `<div><span>${escapeHtml(t("colCohortBand"))}:</span> <strong>${escapeHtml(cohortBandText)}</strong></div>`,
        `<div><span>${escapeHtml(t("colPosition"))}:</span> <strong>${escapeHtml(bandText)}</strong></div>`,
      ];
      return `<div style="font-size:12px;line-height:1.45;"><div style="font-weight:600;margin-bottom:4px;color:#141C16;">${escapeHtml(activeMetric.metric_label)}</div>${rows.join("")}</div>`;
    };

    return {
      tooltip: {
        trigger: "item",
        confine: true,
        backgroundColor: "#FFFFFF",
        borderColor: "#E2E5DD",
        borderWidth: 1,
        textStyle: {
          color: "#141C16",
          fontFamily: '"JetBrains Mono", ui-monospace, monospace',
          fontSize: 12,
        },
        formatter: tooltipHtml,
      },
      legend: {
        top: 0,
        left: 0,
        right: 0,
        itemGap: 10,
        data: [
          t("legendIqr"),
          t("legendMedian"),
          ...(farmVal !== null ? [t("legendFarm")] : []),
        ],
      },
      grid: {
        top: 56,
        left: 12,
        right: 16,
        bottom: 38,
        containLabel: true,
      },
      xAxis: {
        type: "value",
        name: activeMetric.unit,
        nameLocation: "middle",
        nameGap: 24,
        nameTextStyle: { color: "#4A554E", fontSize: 11 },
        min: axisMin,
        max: axisMax,
        ...LOAMGRID_AXIS_THEME,
      },
      yAxis: {
        type: "category",
        data: [activeMetric.metric_label],
        ...LOAMGRID_AXIS_THEME,
        axisLabel: {
          ...LOAMGRID_AXIS_THEME.axisLabel,
          width: 96,
          overflow: "truncate",
        },
      },
      series: [
        {
          name: t("legendIqr"),
          type: "custom",
          renderItem: (_params, api) => {
            const leftPt = api.coord([Number(api.value(0)), Number(api.value(2))]);
            const rightPt = api.coord([Number(api.value(1)), Number(api.value(2))]);
            const lx = leftPt[0] ?? 0;
            const ly = leftPt[1] ?? 0;
            const rx = rightPt[0] ?? lx;
            const boxHeight = 28;
            const width = Math.max(rx - lx, 4);
            return {
              type: "rect",
              shape: {
                x: lx,
                y: ly - boxHeight / 2,
                width,
                height: boxHeight,
                r: 4,
              },
              style: {
                fill: "#DCFCE7",
                stroke: "#94A3B8",
                lineWidth: 1.25,
              },
            };
          },
          data: [[p25, p75, 0]],
          itemStyle: {
            color: "#DCFCE7",
            borderColor: "#94A3B8",
          },
          z: 2,
        },
        {
          name: t("legendMedian"),
          type: "scatter",
          symbol: "rect",
          symbolSize: [3, 32],
          itemStyle: {
            color: "#0F172A",
          },
          data: [[p50, 0]],
          z: 3,
        },
        ...(farmVal !== null
          ? [
              {
                name: t("legendFarm"),
                type: "scatter" as const,
                symbol: "diamond",
                symbolSize: 14,
                itemStyle: {
                  color: "#155734",
                  borderColor: "#FFFFFF",
                  borderWidth: 1.5,
                },
                data: [[farmVal, 0]],
                z: 4,
              },
            ]
          : []),
      ],
    };
  }, [activeMetric, t]);

  if (!activeMetric) {
    return null;
  }

  return (
    <div className={cn("min-w-0 max-w-full space-y-3", className)}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
            {t("chartTitle")}
          </h3>
          <p className="text-xs text-(--lg-ink-secondary)">{t("chartSubtitle")}</p>
        </div>

        {readyMetrics.length > 1 ? (
          <div className="flex flex-wrap gap-1.5" role="group" aria-label={t("chartMetricLabel")}>
            {readyMetrics.map((m) => {
              const isSelected = m.metric_code === activeMetric.metric_code;
              return (
                <button
                  key={`${m.metric_code}:${m.currency_code}`}
                  type="button"
                  onClick={() => setSelectedMetricCode(m.metric_code)}
                  className={cn(
                    "min-h-11 rounded-[8px] border px-2.5 py-1.5 text-xs font-medium transition-colors duration-150 sm:min-h-9",
                    isSelected
                      ? "border-(--lg-pine) bg-(--lg-pine-soft) text-(--lg-pine)"
                      : "border-(--lg-border-strong) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)",
                  )}
                >
                  {m.metric_label}
                </button>
              );
            })}
          </div>
        ) : null}
      </div>

      <LoamGridChart option={chartOption} height={225} ariaLabel={t("chartAriaLabel")} />
    </div>
  );
}
