// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { Calendar, FileWarning } from "lucide-react";
import { useTranslations } from "next-intl";
import type { WaterBalanceResponse } from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import {
  LOAMGRID_AXIS_THEME,
  modeledLineSeries,
  type LoamGridChartOption,
} from "@/lib/charts/loamgrid-echarts-theme";
import { convertDepthMm, formatDepthMm, type UnitPreference } from "@/lib/utils";
import { LoamGridChart } from "@/components/charts/LoamGridChart";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Button } from "@/components/ui/button";

export interface WaterBalancePanelProps {
  response: WaterBalanceResponse | null;
  isLoading: boolean;
  error: string | null;
  requestId?: string | null;
  preferredUnits: UnitPreference;
  onJumpToSeasons?: () => void;
  onRetry?: () => void;
}

export function WaterBalancePanel({
  response,
  isLoading,
  error,
  requestId,
  preferredUnits,
  onJumpToSeasons,
  onRetry,
}: WaterBalancePanelProps) {
  const t = useTranslations("waterBalance");

  const data = response?.data ?? null;
  const days = React.useMemo(() => data?.days ?? [], [data]);
  const unitLabel = preferredUnits === "imperial" ? "in" : "mm";

  let panelStatus: DataPanelStatus = "ready";
  if (isLoading && !response) {
    panelStatus = "loading";
  } else if (error && !response) {
    panelStatus = "error";
  } else if (data?.status === "unavailable") {
    panelStatus = "empty";
  } else if (data?.is_stale_cache) {
    panelStatus = "stale";
  }

  const chartOption = React.useMemo<LoamGridChartOption>(() => {
    const labels = days.map((d) => d.balance_date.slice(5));
    const rainData = days.map((d) =>
      d.effective_precip_mm !== null && d.effective_precip_mm !== undefined
        ? Number(convertDepthMm(d.effective_precip_mm, preferredUnits).toFixed(2))
        : null,
    );
    const etcData = days.map((d) =>
      d.etc_mm !== null && d.etc_mm !== undefined
        ? Number(convertDepthMm(d.etc_mm, preferredUnits).toFixed(2))
        : null,
    );
    const deficitData = days.map((d) =>
      d.cumulative_deficit_mm !== null && d.cumulative_deficit_mm !== undefined
        ? Number(convertDepthMm(d.cumulative_deficit_mm, preferredUnits).toFixed(2))
        : null,
    );

    return {
      xAxis: {
        type: "category",
        data: labels,
        ...LOAMGRID_AXIS_THEME,
      },
      yAxis: {
        type: "value",
        name: unitLabel,
        nameTextStyle: { color: "#4A554E", fontSize: 11 },
        ...LOAMGRID_AXIS_THEME,
      },
      series: [
        {
          name: t("seriesRain"),
          type: "bar",
          data: rainData,
          itemStyle: { color: "#2563EB", borderRadius: [3, 3, 0, 0] },
          barMaxWidth: 16,
        },
        modeledLineSeries({
          name: t("seriesEtc"),
          data: etcData,
        }),
        {
          name: t("seriesDeficit"),
          type: "line",
          data: deficitData,
          connectNulls: false,
          symbol: "circle",
          symbolSize: 5,
          lineStyle: {
            color: "#9F2B1C",
            width: 2,
            type: "solid",
          },
          itemStyle: {
            color: "#FFFFFF",
            borderColor: "#9F2B1C",
            borderWidth: 1.75,
          },
        },
      ],
    };
  }, [days, preferredUnits, t, unitLabel]);

  return (
    <section
      aria-label={t("title")}
      className="min-w-0 max-w-full overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)"
    >
      <div className="flex items-start justify-between gap-2 border-b border-(--lg-border) px-3.5 py-3">
        <div className="min-w-0">
          <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
            {t("title")}
          </h3>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("subtitle")}</p>
        </div>
        {data?.status === "insufficient_inputs" ? (
          <EpistemicBadge badge="INSUFFICIENT_INPUTS" />
        ) : data?.status === "computed" ? (
          <EpistemicBadge badge="ESTIMATED" />
        ) : null}
      </div>

      <div className="min-w-0 max-w-full p-3.5">
        <DataPanel
          status={panelStatus}
          staleUpdatedAt={response?.provenance.retrieved_at}
          emptyTitle={t("emptyTitle")}
          emptyDescription={t("emptyBody")}
          errorMessage={error}
          requestId={requestId}
          onRetry={onRetry}
          onRefresh={onRetry}
          minHeightClassName="min-h-[140px]"
        >
          {data?.status === "pre_sowing" ? (
            <div className="space-y-2 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3.5 text-xs text-(--lg-ink-secondary)">
              <div className="flex items-center gap-2 font-semibold text-(--lg-ink-primary)">
                <Calendar className="h-4 w-4 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <span>{t("preSowingTitle")}</span>
              </div>
              <p className="leading-relaxed">
                {t("preSowingBody", {
                  date: data.sowing_date ?? "—",
                })}
              </p>
            </div>
          ) : data?.status === "insufficient_inputs" ? (
            <div className="space-y-3 rounded-[10px] border border-(--lg-badge-insufficient-border) bg-(--lg-badge-insufficient-bg) p-3.5 text-xs text-(--lg-badge-insufficient-text)">
              <div className="flex items-start gap-2 font-semibold">
                <FileWarning className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                <span>{t("insufficientTitle")}</span>
              </div>
              <p className="leading-relaxed">{t("insufficientBody")}</p>
              {data.total_et0_mm !== null && data.total_et0_mm !== undefined ? (
                <div className="tabular-data font-medium">
                  {t("insufficientEt0Note", {
                    et0: formatDepthMm(data.total_et0_mm, preferredUnits),
                  })}
                </div>
              ) : null}
              {(data.missing_inputs ?? []).length > 0 ? (
                <ul className="tabular-data list-disc space-y-0.5 pl-4">
                  {(data.missing_inputs ?? []).map((field) => (
                    <li key={field}>{field}</li>
                  ))}
                </ul>
              ) : null}
              {onJumpToSeasons ? (
                <Button variant="secondary" size="sm" onClick={onJumpToSeasons}>
                  {t("jumpToSeasons")}
                </Button>
              ) : null}
            </div>
          ) : data ? (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-2">
                <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5 text-xs">
                  <div className="text-[11px] text-(--lg-ink-muted)">{t("et0Label")}</div>
                  <div className="tabular-data mt-0.5 text-sm font-semibold text-(--lg-ink-primary)">
                    {formatDepthMm(data.total_et0_mm, preferredUnits)}
                  </div>
                </div>
                <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5 text-xs">
                  <div className="text-[11px] text-(--lg-ink-muted)">{t("etcLabel")}</div>
                  <div className="tabular-data mt-0.5 text-sm font-semibold text-(--lg-ink-primary)">
                    {formatDepthMm(data.total_etc_mm, preferredUnits)}
                  </div>
                </div>
                <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5 text-xs">
                  <div className="text-[11px] text-(--lg-ink-muted)">{t("effRainLabel")}</div>
                  <div className="tabular-data mt-0.5 text-sm font-semibold text-(--lg-ink-primary)">
                    {formatDepthMm(data.total_effective_precip_mm, preferredUnits)}
                  </div>
                </div>
                <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5 text-xs">
                  <div className="text-[11px] text-(--lg-ink-muted)">{t("deficitLabel")}</div>
                  <div className="tabular-data mt-0.5 text-sm font-semibold text-(--lg-ink-primary)">
                    {formatDepthMm(data.latest_cumulative_deficit_mm, preferredUnits)}
                  </div>
                </div>
              </div>

              {days.length > 0 ? (
                <LoamGridChart
                  option={chartOption}
                  height={230}
                  ariaLabel={t("chartAriaLabel")}
                />
              ) : null}
            </div>
          ) : null}
        </DataPanel>
      </div>

      {response ? <ProvenanceStrip provenance={normalizeProvenance(response.provenance)} /> : null}
    </section>
  );
}
