// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { BookmarkPlus, GitCompare, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ComparisonIndexCode,
  type ExperimentMetricCode,
  type MultiParcelComparisonResponse,
  type ParcelSummary,
  type ResearchExperimentItem,
} from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import {
  LOAMGRID_AXIS_THEME,
  type LoamGridChartOption,
} from "@/lib/charts/loamgrid-echarts-theme";
import { CROP_AND_FEATURE_PALETTE } from "@/lib/map/cartography";
import { convertAreaHa, formatArea } from "@/lib/map/units";
import { formatCurrency, formatDepthMm, formatGdd, formatYield, type UnitPreference } from "@/lib/utils";
import { LoamGridChart } from "@/components/charts/LoamGridChart";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export interface LoadedExperimentSelection {
  experiment: ResearchExperimentItem;
  nonce: number;
}

export interface MultiParcelComparisonPanelProps {
  farmId: string;
  parcels: ParcelSummary[];
  canExport: boolean;
  preferredUnits: UnitPreference;
  loadedExperiment?: LoadedExperimentSelection | null;
  onExperimentSaved?: () => void;
}

const INDEX_OPTIONS: readonly ComparisonIndexCode[] = ["ndvi", "ndmi", "evi", "ndre"];
const COMPARE_PALETTE_HEX = [
  CROP_AND_FEATURE_PALETTE[0].hex, // #D9A441 Wheat Ochre
  CROP_AND_FEATURE_PALETTE[1].hex, // #4F9D54 Corn Leaf
  CROP_AND_FEATURE_PALETTE[8].hex, // #2563EB Water Cobalt
  CROP_AND_FEATURE_PALETTE[6].hex, // #C96D4B Pulse Terracotta
  CROP_AND_FEATURE_PALETTE[5].hex, // #8C5D8A Orchard Plum
  CROP_AND_FEATURE_PALETTE[3].hex, // #2A8C82 Rice Teal
] as const;

function indexMetricCode(indexCode: ComparisonIndexCode): ExperimentMetricCode {
  if (indexCode === "ndmi") return "satellite_ndmi";
  if (indexCode === "evi") return "satellite_evi";
  if (indexCode === "ndre") return "satellite_ndre";
  return "satellite_ndvi";
}

function resolveIndexFromMetrics(metrics: readonly string[]): ComparisonIndexCode {
  if (metrics.includes("satellite_ndmi")) return "ndmi";
  if (metrics.includes("satellite_evi")) return "evi";
  if (metrics.includes("satellite_ndre")) return "ndre";
  return "ndvi";
}

export function MultiParcelComparisonPanel({
  farmId,
  parcels,
  canExport,
  preferredUnits,
  loadedExperiment,
  onExperimentSaved,
}: MultiParcelComparisonPanelProps) {
  const t = useTranslations("comparisons");
  const tc = useTranslations("common");

  const validParcelIdSet = React.useMemo(() => new Set(parcels.map((p) => p.id)), [parcels]);

  const loadedExpMeta = React.useMemo(() => {
    const exp = loadedExperiment?.experiment;
    if (!exp) return { activeIds: [] as string[], archivedCount: 0 };
    const candidateActive =
      exp.active_parcel_ids && exp.active_parcel_ids.length > 0
        ? exp.active_parcel_ids
        : exp.parcel_ids;
    const activeIds =
      parcels.length > 0
        ? candidateActive.filter((id) => validParcelIdSet.has(id))
        : candidateActive;
    const explicitArchived = exp.archived_parcel_ids?.length ?? 0;
    const inferredArchived =
      parcels.length > 0
        ? exp.parcel_ids.filter((id) => !validParcelIdSet.has(id)).length
        : 0;
    return {
      activeIds,
      archivedCount: Math.max(explicitArchived, inferredArchived),
    };
  }, [loadedExperiment, parcels.length, validParcelIdSet]);

  const [selectedParcelOverride, setSelectedParcelOverride] = React.useState<string[] | null>(() =>
    loadedExperiment ? loadedExpMeta.activeIds : null,
  );
  const [startDate, setStartDate] = React.useState<string>(
    () => loadedExperiment?.experiment.start_date ?? "",
  );
  const [endDate, setEndDate] = React.useState<string>(
    () => loadedExperiment?.experiment.end_date ?? "",
  );
  const [indexCode, setIndexCode] = React.useState<ComparisonIndexCode>(() =>
    loadedExperiment ? resolveIndexFromMetrics(loadedExperiment.experiment.metrics) : "ndvi",
  );
  const [includeSimulated, setIncludeSimulated] = React.useState<boolean>(() =>
    Boolean(loadedExperiment?.experiment.include_simulated_telemetry),
  );

  const [isComparing, setIsComparing] = React.useState<boolean>(() =>
    Boolean(loadedExperiment && loadedExpMeta.activeIds.length >= 2),
  );
  const [compareError, setCompareError] = React.useState<string | null>(null);
  const [comparison, setComparison] = React.useState<MultiParcelComparisonResponse | null>(null);

  const [saveDialogOpen, setSaveDialogOpen] = React.useState<boolean>(false);
  const [expTitle, setExpTitle] = React.useState<string>("");
  const [expNotes, setExpNotes] = React.useState<string>("");
  const [isSavingExp, setIsSavingExp] = React.useState<boolean>(false);
  const [saveExpError, setSaveExpError] = React.useState<string | null>(null);

  const selectedParcelIds = React.useMemo(() => {
    if (selectedParcelOverride !== null) {
      const kept = selectedParcelOverride.filter((id) => validParcelIdSet.has(id));
      if (kept.length > 0 || selectedParcelOverride.length === 0) {
        return kept;
      }
    }
    return parcels.slice(0, Math.min(2, parcels.length)).map((p) => p.id);
  }, [selectedParcelOverride, validParcelIdSet, parcels]);

  const runCompare = React.useCallback(
    async (params: {
      parcelIds: string[];
      start: string;
      end: string;
      idx: ComparisonIndexCode;
      sim: boolean;
    }) => {
      setCompareError(null);
      setIsComparing(true);
      try {
        const res = await apiClient.POST("/api/v1/farms/{farm_id}/research/compare", {
          params: { path: { farm_id: farmId } },
          body: {
            parcel_ids: params.parcelIds,
            start_date: params.start || null,
            end_date: params.end || null,
            index_code: params.idx,
            include_simulated_telemetry: params.sim,
          },
        });
        if (res.error) {
          setCompareError(extractErrorMessage(res.error, t("loadErrorFallback")));
        } else {
          setComparison(res.data ?? null);
        }
      } catch (err) {
        setCompareError(extractErrorMessage(err, t("loadErrorFallback")));
      } finally {
        setIsComparing(false);
      }
    },
    [farmId, t],
  );

  React.useEffect(() => {
    const exp = loadedExperiment?.experiment;
    if (!exp || loadedExpMeta.activeIds.length < 2) {
      return;
    }
    const controller = new AbortController();
    void (async () => {
      try {
        const res = await apiClient.POST("/api/v1/farms/{farm_id}/research/compare", {
          params: { path: { farm_id: farmId } },
          body: {
            parcel_ids: loadedExpMeta.activeIds,
            start_date: exp.start_date ?? null,
            end_date: exp.end_date ?? null,
            index_code: resolveIndexFromMetrics(exp.metrics),
            include_simulated_telemetry: Boolean(exp.include_simulated_telemetry),
          },
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (res.error) {
          setCompareError(extractErrorMessage(res.error, t("loadErrorFallback")));
        } else {
          setComparison(res.data ?? null);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setCompareError(extractErrorMessage(err, t("loadErrorFallback")));
      } finally {
        if (!controller.signal.aborted) {
          setIsComparing(false);
        }
      }
    })();
    return () => {
      controller.abort();
    };
  }, [farmId, loadedExperiment, loadedExpMeta.activeIds, t]);

  function toggleParcel(parcelId: string) {
    setCompareError(null);
    setSelectedParcelOverride((prev) => {
      const base =
        prev !== null
          ? prev.filter((id) => validParcelIdSet.has(id))
          : parcels.slice(0, Math.min(2, parcels.length)).map((p) => p.id);
      if (base.includes(parcelId)) {
        return base.filter((id) => id !== parcelId);
      }
      if (base.length >= 6) {
        return base;
      }
      return [...base, parcelId];
    });
  }

  const dateInvalid = Boolean(startDate && endDate && endDate < startDate);
  const countValid = selectedParcelIds.length >= 2 && selectedParcelIds.length <= 6;

  async function handleCompareSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!countValid) {
      setCompareError(t("parcelCountError"));
      return;
    }
    if (dateInvalid) {
      setCompareError(t("dateRangeError"));
      return;
    }
    await runCompare({
      parcelIds: selectedParcelIds,
      start: startDate,
      end: endDate,
      idx: indexCode,
      sim: includeSimulated,
    });
  }

  async function handleSaveExperiment(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaveExpError(null);
    const cleanTitle = expTitle.trim();
    if (cleanTitle.length < 2) {
      setSaveExpError(t("experimentSaveError"));
      return;
    }
    if (!countValid) {
      setSaveExpError(t("parcelCountError"));
      return;
    }
    if (dateInvalid) {
      setSaveExpError(t("dateRangeError"));
      return;
    }
    setIsSavingExp(true);
    try {
      const metrics: ExperimentMetricCode[] = [
        "water_balance",
        indexMetricCode(indexCode),
        "soil",
        "operations_economics",
      ];
      if (includeSimulated) {
        metrics.push("telemetry");
      }
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/research/experiments", {
        params: { path: { farm_id: farmId } },
        body: {
          title: cleanTitle,
          hypothesis_notes: expNotes.trim() || null,
          parcel_ids: selectedParcelIds,
          start_date: startDate || null,
          end_date: endDate || null,
          metrics,
          include_simulated_telemetry: includeSimulated,
        },
      });
      if (res.error) {
        setSaveExpError(extractErrorMessage(res.error, t("experimentSaveError")));
        return;
      }
      setSaveDialogOpen(false);
      setExpTitle("");
      setExpNotes("");
      onExperimentSaved?.();
    } catch (err) {
      setSaveExpError(extractErrorMessage(err, t("experimentSaveError")));
    } finally {
      setIsSavingExp(false);
    }
  }

  const comparedData = comparison?.data ?? null;
  const comparedParcels = React.useMemo(() => comparedData?.parcels ?? [], [comparedData]);

  const allCurrencyCodes = React.useMemo(() => {
    const codes = new Set<string>();
    for (const p of comparedParcels) {
      for (const ec of p.economics_by_currency ?? []) {
        codes.add(ec.currency_code);
      }
    }
    return Array.from(codes).sort();
  }, [comparedParcels]);

  const satelliteChartOption = React.useMemo<LoamGridChartOption>(() => {
    if (!comparedData) return {};
    const dates = comparedData.aligned_satellite_dates ?? [];
    return {
      xAxis: {
        type: "category",
        data: dates.map((d) => d.slice(5)),
        ...LOAMGRID_AXIS_THEME,
      },
      yAxis: {
        type: "value",
        name: comparedData.index_code.toUpperCase(),
        nameTextStyle: { color: "#4A554E", fontSize: 11 },
        ...LOAMGRID_AXIS_THEME,
      },
      series: comparedParcels.map((p, idx) => {
        const color = COMPARE_PALETTE_HEX[idx % COMPARE_PALETTE_HEX.length]!;
        const byDate = new Map(
          (p.satellite_series ?? []).map((pt) => [pt.acquired_date, pt.mean_value]),
        );
        return {
          name: `${p.parcel_code} · ${p.name}`,
          type: "line",
          data: dates.map((d) => byDate.get(d) ?? null),
          connectNulls: false,
          symbol: "circle",
          symbolSize: 6,
          lineStyle: { color, width: 2, type: "dashed" },
          itemStyle: { color: "#FFFFFF", borderColor: color, borderWidth: 1.75 },
        };
      }),
    };
  }, [comparedData, comparedParcels]);

  const deficitChartOption = React.useMemo<LoamGridChartOption>(() => {
    if (!comparedData) return {};
    const dates = comparedData.aligned_water_dates ?? [];
    const unitLabel = preferredUnits === "imperial" ? "in" : "mm";
    return {
      xAxis: {
        type: "category",
        data: dates.map((d) => d.slice(5)),
        ...LOAMGRID_AXIS_THEME,
      },
      yAxis: {
        type: "value",
        name: unitLabel,
        nameTextStyle: { color: "#4A554E", fontSize: 11 },
        ...LOAMGRID_AXIS_THEME,
      },
      series: comparedParcels.map((p, idx) => {
        const color = COMPARE_PALETTE_HEX[idx % COMPARE_PALETTE_HEX.length]!;
        const byDate = new Map(
          (p.deficit_series ?? []).map((pt) => [pt.balance_date, pt.cumulative_deficit_mm]),
        );
        return {
          name: `${p.parcel_code} · ${p.name}`,
          type: "line",
          data: dates.map((d) => {
            const val = byDate.get(d);
            if (val === null || val === undefined) return null;
            return preferredUnits === "imperial"
              ? Number((val / 25.4).toFixed(2))
              : Number(val.toFixed(2));
          }),
          connectNulls: false,
          symbol: "circle",
          symbolSize: 5,
          lineStyle: { color, width: 2, type: "dashed" },
          itemStyle: { color: "#FFFFFF", borderColor: color, borderWidth: 1.75 },
        };
      }),
    };
  }, [comparedData, comparedParcels, preferredUnits]);

  return (
    <div className="min-w-0 max-w-full space-y-6">
      <Card className="min-w-0 max-w-full overflow-hidden">
        <CardHeader>
          <div>
            <CardTitle>{t("builderTitle")}</CardTitle>
            <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("builderSubtitle")}</p>
          </div>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleCompareSubmit(e)} className="space-y-4">
            {loadedExpMeta.archivedCount > 0 ? (
              <InlineAlert variant="warning">
                {loadedExpMeta.activeIds.length >= 2
                  ? t("archivedParcelsWarning", { count: loadedExpMeta.archivedCount })
                  : t("archivedParcelsInsufficientWarning", {
                      count: loadedExpMeta.archivedCount,
                    })}
              </InlineAlert>
            ) : null}
            {compareError ? <InlineAlert variant="error">{compareError}</InlineAlert> : null}

            {/* Parcel selector (2..6) */}
            <fieldset className="space-y-2">
              <legend className="text-xs font-semibold text-(--lg-ink-primary)">
                {t("parcelPickerLabel", { count: selectedParcelIds.length })}
              </legend>
              {parcels.length < 2 ? (
                <InlineAlert variant="info">{t("needMoreParcelsHint")}</InlineAlert>
              ) : (
                <div className="grid max-h-44 grid-cols-1 gap-2 overflow-y-auto rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5 sm:grid-cols-2 lg:grid-cols-3">
                  {parcels.map((p) => {
                    const checked = selectedParcelIds.includes(p.id);
                    const disabledCheck = !checked && selectedParcelIds.length >= 6;
                    return (
                      <label
                        key={p.id}
                        className={cn(
                          "flex cursor-pointer items-center justify-between gap-2 rounded-[8px] border px-2.5 py-2 text-xs transition-colors duration-150",
                          checked
                            ? "border-(--lg-pine) bg-(--lg-pine-soft)"
                            : "border-(--lg-border) bg-(--lg-surface)",
                          disabledCheck ? "opacity-50" : "",
                        )}
                      >
                        <span className="flex min-w-0 items-center gap-2">
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={disabledCheck}
                            onChange={() => toggleParcel(p.id)}
                            className="h-3.5 w-3.5 shrink-0 accent-(--lg-pine)"
                          />
                          <span className="tabular-data shrink-0 font-semibold text-(--lg-ink-muted)">
                            {p.parcel_code}
                          </span>
                          <span className="truncate font-medium text-(--lg-ink-primary)">
                            {p.name}
                          </span>
                        </span>
                        <span className="tabular-data shrink-0 text-[11px] text-(--lg-ink-secondary)">
                          {convertAreaHa(p.area_ha, preferredUnits).toFixed(1)}{" "}
                          {preferredUnits === "imperial" ? "ac" : "ha"}
                        </span>
                      </label>
                    );
                  })}
                </div>
              )}
            </fieldset>

            {/* Date window & spectral index toggle */}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <label
                  htmlFor="compare-start-date"
                  className="block text-xs font-semibold text-(--lg-ink-primary)"
                >
                  {t("startDateLabel")}
                </label>
                <Input
                  id="compare-start-date"
                  type="date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="tabular-data"
                />
              </div>
              <div className="space-y-1">
                <label
                  htmlFor="compare-end-date"
                  className="block text-xs font-semibold text-(--lg-ink-primary)"
                >
                  {t("endDateLabel")}
                </label>
                <Input
                  id="compare-end-date"
                  type="date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="tabular-data"
                />
              </div>
              <div className="space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-(--lg-ink-primary)">
                    {t("indexLabel")}
                  </span>
                  {indexCode === "ndmi" || indexCode === "ndre" ? (
                    <Badge variant="neutral">
                      <span className="tabular-data">{t("native20mBadge")}</span>
                    </Badge>
                  ) : null}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {INDEX_OPTIONS.map((idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => setIndexCode(idx)}
                      className={cn(
                        "h-9 rounded-[8px] border px-2.5 text-xs font-semibold uppercase transition-colors duration-150",
                        indexCode === idx
                          ? "border-(--lg-pine) bg-(--lg-pine-soft) text-(--lg-pine)"
                          : "border-(--lg-border-strong) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)",
                      )}
                    >
                      {idx}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {dateInvalid ? (
              <p role="alert" className="text-xs font-medium text-(--lg-destructive)">
                {t("dateRangeError")}
              </p>
            ) : null}

            {/* Opt-in SYNTHETIC toggle */}
            <div
              style={{
                backgroundColor: "var(--lg-badge-synthetic-bg)",
                borderColor: "var(--lg-badge-synthetic-border)",
                color: "var(--lg-badge-synthetic-text)",
              }}
              className="space-y-1 rounded-[10px] border p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="flex cursor-pointer items-center gap-2 text-xs font-semibold">
                  <input
                    type="checkbox"
                    checked={includeSimulated}
                    onChange={(e) => setIncludeSimulated(e.target.checked)}
                    className="h-4 w-4 accent-(--lg-pine)"
                  />
                  <span>{t("syntheticOptInLabel")}</span>
                </label>
                <EpistemicBadge badge="SYNTHETIC" />
              </div>
              <p className="pl-6 text-[11px] leading-relaxed">{t("syntheticOptInNote")}</p>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2 border-t border-(--lg-border) pt-3">
              {canExport ? (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={!countValid || dateInvalid}
                  onClick={() => {
                    setSaveExpError(null);
                    setSaveDialogOpen(true);
                  }}
                >
                  <BookmarkPlus
                    className="h-3.5 w-3.5 text-(--lg-pine)"
                    strokeWidth={1.75}
                    aria-hidden="true"
                  />
                  {t("saveExperimentButton")}
                </Button>
              ) : null}
              <Button
                type="submit"
                variant="primary"
                size="sm"
                disabled={!canExport || !countValid || dateInvalid || isComparing}
              >
                <GitCompare className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                {isComparing ? t("comparingButton") : t("compareButton")}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {/* Comparison Matrix & Overlay Charts */}
      {comparison && comparedData ? (
        <div className="space-y-6">
          <Card className="min-w-0 max-w-full overflow-hidden">
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>{t("matrixTitle")}</CardTitle>
                  <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("matrixSubtitle")}</p>
                </div>
                {comparedData.native_resolution_m === 20 ? (
                  <Badge variant="neutral">
                    <span className="tabular-data">
                      {comparedData.index_code.toUpperCase()} · {t("native20mBadge")}
                    </span>
                  </Badge>
                ) : null}
              </div>
            </CardHeader>
            <CardContent className="min-w-0 max-w-full p-0">
              <div className="min-w-0 max-w-full overflow-x-auto">
                <table className="w-full min-w-[640px] border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-y border-(--lg-border) bg-(--lg-canvas)">
                      <th className="px-4 py-2.5 font-semibold text-(--lg-ink-primary)">
                        {t("colMetric")}
                      </th>
                      {comparedParcels.map((p, idx) => (
                        <th key={p.parcel_id} className="px-4 py-2.5">
                          <div className="flex items-center gap-2">
                            <span
                              aria-hidden="true"
                              style={{
                                backgroundColor:
                                  COMPARE_PALETTE_HEX[idx % COMPARE_PALETTE_HEX.length],
                              }}
                              className="h-2.5 w-2.5 shrink-0 rounded-full"
                            />
                            <span className="font-semibold text-(--lg-ink-primary)">
                              {p.name}
                            </span>
                          </div>
                          <div className="tabular-data pl-4.5 text-[11px] font-normal text-(--lg-ink-muted)">
                            {p.parcel_code}
                          </div>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-(--lg-border)">
                    <tr>
                      <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                        {t("rowAreaCrop")}
                      </td>
                      {comparedParcels.map((p) => (
                        <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                          <div className="font-semibold text-(--lg-ink-primary)">
                            {formatArea(p.area_ha, preferredUnits)}
                          </div>
                          <div className="text-[11px] text-(--lg-ink-muted)">
                            {p.active_crop_name ?? "—"}
                          </div>
                        </td>
                      ))}
                    </tr>

                    <tr>
                      <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                        {t("rowCalibration")}
                      </td>
                      {comparedParcels.map((p) => (
                        <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                          <div className="font-semibold text-(--lg-ink-primary)">
                            {formatDepthMm(p.taw_mm, preferredUnits)}
                          </div>
                          <div className="text-[11px] text-(--lg-ink-muted)">{p.taw_source}</div>
                        </td>
                      ))}
                    </tr>

                    <tr>
                      <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                        {t("rowPrecipIrrigation")}
                      </td>
                      {comparedParcels.map((p) => (
                        <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                          {formatDepthMm(p.total_precip_mm, preferredUnits)} /{" "}
                          {formatDepthMm(p.total_irrigation_mm, preferredUnits)}
                        </td>
                      ))}
                    </tr>

                    <tr>
                      <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                        <div className="flex items-center gap-2">
                          <span>{t("rowEtSummary")}</span>
                          <EpistemicBadge badge="ESTIMATED" />
                        </div>
                      </td>
                      {comparedParcels.map((p) => (
                        <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                          {p.water_balance_status === "insufficient_inputs" ? (
                            <EpistemicBadge badge="INSUFFICIENT_INPUTS" />
                          ) : (
                            <span>
                              {formatDepthMm(p.total_et0_mm, preferredUnits)} /{" "}
                              {formatDepthMm(p.total_etc_mm, preferredUnits)}
                            </span>
                          )}
                        </td>
                      ))}
                    </tr>

                    <tr>
                      <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                        {t("rowDeficitGdd")}
                      </td>
                      {comparedParcels.map((p) => (
                        <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                          {formatDepthMm(p.latest_deficit_mm, preferredUnits)} ·{" "}
                          {formatGdd(p.total_gdd, preferredUnits)}
                        </td>
                      ))}
                    </tr>

                    <tr>
                      <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span>
                            {t("rowSatelliteLatest", {
                              index: comparedData.index_code.toUpperCase(),
                            })}
                          </span>
                          <EpistemicBadge badge="ESTIMATED" />
                          {comparedData.native_resolution_m === 20 ? (
                            <Badge variant="neutral">
                              <span className="tabular-data">{t("native20mBadge")}</span>
                            </Badge>
                          ) : null}
                        </div>
                      </td>
                      {comparedParcels.map((p) => (
                        <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                          {p.latest_satellite_mean !== null &&
                          p.latest_satellite_mean !== undefined ? (
                            <span>
                              {p.latest_satellite_mean.toFixed(3)} (
                              {Math.round((p.latest_valid_pixel_fraction ?? 0) * 100)}% px)
                            </span>
                          ) : (
                            <EpistemicBadge badge="UNAVAILABLE" />
                          )}
                        </td>
                      ))}
                    </tr>

                    <tr>
                      <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                        {t("rowSatelliteScenes")}
                      </td>
                      {comparedParcels.map((p) => (
                        <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                          {p.ready_scene_count} ready / {p.cloudy_scene_count} cloudy
                        </td>
                      ))}
                    </tr>

                    {/* Strictly separated SoilGrids (ESTIMATED) vs Lab (MEASURED) rows */}
                    <tr className="bg-(--lg-canvas)">
                      <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                        <div className="flex flex-wrap items-center gap-2">
                          <span>{t("rowSoilEstimated")}</span>
                          <EpistemicBadge badge="ESTIMATED" />
                        </div>
                      </td>
                      {comparedParcels.map((p) => (
                        <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                          pH {p.soilgrids_topsoil_ph !== null && p.soilgrids_topsoil_ph !== undefined ? p.soilgrids_topsoil_ph.toFixed(2) : "—"} · SOC{" "}
                          {p.soilgrids_topsoil_soc_g_kg !== null && p.soilgrids_topsoil_soc_g_kg !== undefined
                            ? `${p.soilgrids_topsoil_soc_g_kg.toFixed(1)} g/kg`
                            : "—"}
                        </td>
                      ))}
                    </tr>

                    <tr>
                      <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                        <div className="flex flex-wrap items-center gap-2">
                          <span>{t("rowSoilMeasured")}</span>
                          <EpistemicBadge badge="MEASURED" />
                        </div>
                      </td>
                      {comparedParcels.map((p) => (
                        <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                          {p.lab_sample_count} sample(s) · pH{" "}
                          {p.lab_mean_ph !== null && p.lab_mean_ph !== undefined
                            ? p.lab_mean_ph.toFixed(2)
                            : "—"}{" "}
                          · OC{" "}
                          {p.lab_mean_oc_pct !== null && p.lab_mean_oc_pct !== undefined
                            ? `${p.lab_mean_oc_pct.toFixed(2)}%`
                            : "—"}
                        </td>
                      ))}
                    </tr>

                    <tr>
                      <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                        {t("rowAppliedNpk")}
                      </td>
                      {comparedParcels.map((p) => (
                        <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                          {p.applied_n_kg_ha.toFixed(1)} / {p.applied_p2o5_kg_ha.toFixed(1)} /{" "}
                          {p.applied_k2o_kg_ha.toFixed(1)} kg/ha
                        </td>
                      ))}
                    </tr>

                    <tr>
                      <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                        {t("rowScoutingHarvest")}
                      </td>
                      {comparedParcels.map((p) => (
                        <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                          {p.scouting_event_count} logs ·{" "}
                          {p.harvest_yield_t_ha !== null && p.harvest_yield_t_ha !== undefined
                            ? formatYield(p.harvest_yield_t_ha, preferredUnits)
                            : "—"}
                        </td>
                      ))}
                    </tr>

                    {/* Currency-isolated economics rows */}
                    {allCurrencyCodes.map((cur) => (
                      <tr key={cur}>
                        <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                          {t("rowEconomics", { currency: cur })}
                        </td>
                        {comparedParcels.map((p) => {
                          const match = (p.economics_by_currency ?? []).find(
                            (e) => e.currency_code === cur,
                          );
                          return (
                            <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                              {match ? (
                                <div>
                                  <div>
                                    Cost: {formatCurrency(match.total_cost, cur)} (
                                    {formatCurrency(match.cost_per_ha, cur)}/ha)
                                  </div>
                                  <div className="text-[11px] text-(--lg-ink-muted)">
                                    Margin/ha:{" "}
                                    {match.net_margin_per_ha !== null &&
                                    match.net_margin_per_ha !== undefined
                                      ? formatCurrency(match.net_margin_per_ha, cur)
                                      : "—"}
                                  </div>
                                </div>
                              ) : (
                                "—"
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    ))}

                    <tr>
                      <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                        <div className="flex flex-wrap items-center gap-2">
                          <span>{t("rowTelemetryObserved")}</span>
                          <EpistemicBadge badge="MEASURED" />
                        </div>
                      </td>
                      {comparedParcels.map((p) => (
                        <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                          {p.latest_observed_moisture_pct !== null &&
                          p.latest_observed_moisture_pct !== undefined
                            ? `${p.latest_observed_moisture_pct.toFixed(1)}%`
                            : "—"}
                        </td>
                      ))}
                    </tr>

                    {comparedData.include_simulated_telemetry ? (
                      <tr>
                        <td className="px-4 py-2.5 font-medium text-(--lg-ink-secondary)">
                          <div className="flex flex-wrap items-center gap-2">
                            <span>{t("rowTelemetrySimulated")}</span>
                            <EpistemicBadge badge="SYNTHETIC" />
                          </div>
                        </td>
                        {comparedParcels.map((p) => (
                          <td key={p.parcel_id} className="tabular-data px-4 py-2.5">
                            {p.latest_simulated_moisture_pct !== null &&
                            p.latest_simulated_moisture_pct !== undefined
                              ? `${p.latest_simulated_moisture_pct.toFixed(1)}%`
                              : "—"}
                          </td>
                        ))}
                      </tr>
                    ) : null}
                  </tbody>
                </table>
              </div>
              <ProvenanceStrip provenance={normalizeProvenance(comparison.provenance)} />
            </CardContent>
          </Card>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <div>
                  <CardTitle>
                    {t("satelliteChartTitle", {
                      index: comparedData.index_code.toUpperCase(),
                    })}
                  </CardTitle>
                  <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">
                    {t("satelliteChartSubtitle")}
                  </p>
                </div>
                {comparedData.native_resolution_m === 20 ? (
                  <Badge variant="neutral">
                    <span className="tabular-data">{t("native20mBadge")}</span>
                  </Badge>
                ) : null}
              </CardHeader>
              <CardContent>
                <LoamGridChart
                  option={satelliteChartOption}
                  height={270}
                  ariaLabel={t("satelliteChartAria")}
                />
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <div>
                  <CardTitle>{t("deficitChartTitle")}</CardTitle>
                  <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">
                    {t("deficitChartSubtitle")}
                  </p>
                </div>
                <EpistemicBadge badge="ESTIMATED" />
              </CardHeader>
              <CardContent>
                <LoamGridChart
                  option={deficitChartOption}
                  height={270}
                  ariaLabel={t("deficitChartAria")}
                />
              </CardContent>
            </Card>
          </div>
        </div>
      ) : null}

      {/* Save Experiment Dialog */}
      <DialogPrimitive.Root open={saveDialogOpen} onOpenChange={setSaveDialogOpen}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
          <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 font-sans text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none">
            <div className="flex items-start justify-between gap-3">
              <div>
                <DialogPrimitive.Title className="font-display text-base font-semibold text-(--lg-ink-primary)">
                  {t("saveDialogTitle")}
                </DialogPrimitive.Title>
                <DialogPrimitive.Description className="mt-1 text-xs text-(--lg-ink-secondary)">
                  {t("saveDialogSubtitle")}
                </DialogPrimitive.Description>
              </div>
              <DialogPrimitive.Close
                aria-label={tc("close")}
                className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.75} />
              </DialogPrimitive.Close>
            </div>

            <form onSubmit={(e) => void handleSaveExperiment(e)} className="mt-4 space-y-3.5 text-xs">
              {saveExpError ? <InlineAlert variant="error">{saveExpError}</InlineAlert> : null}

              <div className="space-y-1">
                <label
                  htmlFor="exp-title-input"
                  className="block font-semibold text-(--lg-ink-primary)"
                >
                  {t("experimentTitleLabel")}
                </label>
                <Input
                  id="exp-title-input"
                  value={expTitle}
                  onChange={(e) => setExpTitle(e.target.value)}
                  placeholder={t("experimentTitlePlaceholder")}
                  maxLength={140}
                />
              </div>

              <div className="space-y-1">
                <label
                  htmlFor="exp-notes-input"
                  className="block font-semibold text-(--lg-ink-primary)"
                >
                  {t("experimentNotesLabel")}
                </label>
                <textarea
                  id="exp-notes-input"
                  rows={3}
                  value={expNotes}
                  onChange={(e) => setExpNotes(e.target.value)}
                  className="w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) p-2.5 text-xs text-(--lg-ink-primary)"
                />
              </div>

              <div className="flex items-center justify-end gap-2 border-t border-(--lg-border) pt-3">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => setSaveDialogOpen(false)}
                  disabled={isSavingExp}
                >
                  {tc("cancel")}
                </Button>
                <Button type="submit" variant="primary" size="sm" disabled={isSavingExp}>
                  {isSavingExp ? t("experimentSavingSubmit") : t("experimentSaveSubmit")}
                </Button>
              </div>
            </form>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>
    </div>
  );
}
