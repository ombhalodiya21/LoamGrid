// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { AlertCircle, Calendar } from "lucide-react";
import { useTranslations } from "next-intl";
import type { GddResponse } from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import {
  LOAMGRID_AXIS_THEME,
  modeledLineSeries,
  type LoamGridChartOption,
} from "@/lib/charts/loamgrid-echarts-theme";
import { convertGddC, formatGdd, formatTemp, type UnitPreference } from "@/lib/utils";
import { LoamGridChart } from "@/components/charts/LoamGridChart";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export interface GddPhenologyCardProps {
  response: GddResponse | null;
  isLoading: boolean;
  error: string | null;
  requestId?: string | null;
  preferredUnits: UnitPreference;
  onJumpToSeasons?: () => void;
  onRetry?: () => void;
}

export function GddPhenologyCard({
  response,
  isLoading,
  error,
  requestId,
  preferredUnits,
  onJumpToSeasons,
  onRetry,
}: GddPhenologyCardProps) {
  const t = useTranslations("gdd");

  const data = response?.data ?? null;
  const days = React.useMemo(() => data?.days ?? [], [data]);
  const unitLabel = preferredUnits === "imperial" ? "°F-d" : "°C-d";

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
    const labels = days.map((d) => d.local_date.slice(5));
    const seriesData = days.map((d) =>
      d.gdd_cumulative !== null && d.gdd_cumulative !== undefined
        ? Number(convertGddC(d.gdd_cumulative, preferredUnits).toFixed(1))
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
        modeledLineSeries({
          name: t("seriesCumulative"),
          data: seriesData,
        }),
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
          emptyTitle={t("insufficientTitle")}
          emptyDescription={t("insufficientBody")}
          errorMessage={error}
          requestId={requestId}
          onRetry={onRetry}
          onRefresh={onRetry}
          minHeightClassName="min-h-[120px]"
        >
          {data?.status === "pre_sowing" ? (
            <div className="space-y-2 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3 text-xs text-(--lg-ink-secondary)">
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
            <div className="space-y-2.5 rounded-[10px] border border-(--lg-badge-insufficient-border) bg-(--lg-badge-insufficient-bg) p-3 text-xs text-(--lg-badge-insufficient-text)">
              <div className="font-semibold">{t("insufficientTitle")}</div>
              <p>{t("insufficientBody")}</p>
              {(data.missing_inputs ?? []).length > 0 ? (
                <ul className="tabular-data list-disc pl-4">
                  {(data.missing_inputs ?? []).map((m) => (
                    <li key={m}>{m}</li>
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
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <div>
                  <div className="text-[11px] text-(--lg-ink-muted)">{t("totalGddLabel")}</div>
                  <div className="tabular-data text-lg font-semibold text-(--lg-ink-primary)">
                    {formatGdd(data.total_gdd, preferredUnits)}
                  </div>
                </div>
                {data.current_crop_stage ? (
                  <Badge variant="pine" className="capitalize">
                    {data.current_crop_stage.replace("_", " ")}
                  </Badge>
                ) : null}
              </div>

              <div className="tabular-data flex flex-wrap items-center gap-1.5 text-[11px]">
                <span className="rounded-full border border-(--lg-border) bg-(--lg-canvas) px-2 py-0.5 text-(--lg-ink-secondary)">
                  {t("tBaseLabel")}: {formatTemp(data.base_temp_c, preferredUnits, 0)}
                </span>
                <span className="rounded-full border border-(--lg-border) bg-(--lg-canvas) px-2 py-0.5 text-(--lg-ink-secondary)">
                  {t("tUpperLabel")}: {formatTemp(data.upper_temp_c, preferredUnits, 0)}
                </span>
                <span className="rounded-full border border-(--lg-border) bg-(--lg-canvas) px-2 py-0.5 text-(--lg-ink-secondary)">
                  {t("observedDaysLabel")}: {data.observed_days}
                </span>
                <span
                  className={
                    data.missing_days > 0
                      ? "rounded-full border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-2 py-0.5 font-semibold text-(--lg-badge-provisional-text)"
                      : "rounded-full border border-(--lg-border) bg-(--lg-canvas) px-2 py-0.5 text-(--lg-ink-secondary)"
                  }
                >
                  {t("missingDaysLabel", { count: data.missing_days })}
                </span>
              </div>

              {data.missing_days > 0 ? (
                <div className="flex items-start gap-2 rounded-[8px] border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-2.5 py-2 text-[11px] text-(--lg-badge-provisional-text)">
                  <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                  <span>{t("missingDaysAlert", { count: data.missing_days })}</span>
                </div>
              ) : null}

              {days.length > 0 ? (
                <LoamGridChart
                  option={chartOption}
                  height={190}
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
