// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { RefreshCw, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type BenchmarkCohortsListResponse,
  type BenchmarkCompareResponse,
  type BenchmarkOptInResponse,
  type FarmRole,
} from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import { BenchmarkConsentCard } from "@/components/research/BenchmarkConsentCard";
import { BenchmarkQuartileChart } from "@/components/research/BenchmarkQuartileChart";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";

export interface CooperativeBenchmarksPanelProps {
  farmId: string;
  canManageFarm: boolean;
  userRole: FarmRole;
}

interface BenchmarkBaseSnapshot {
  status: DataPanelStatus;
  error: string | null;
  optIn: BenchmarkOptInResponse | null;
  cohorts: BenchmarkCohortsListResponse | null;
}

async function fetchBenchmarkBaseSnapshot(
  farmId: string,
  fallbackError: string,
): Promise<BenchmarkBaseSnapshot> {
  try {
    const [optRes, cohortsRes] = await Promise.all([
      apiClient.GET("/api/v1/farms/{farm_id}/benchmark-opt-in", {
        params: { path: { farm_id: farmId } },
      }),
      apiClient.GET("/api/v1/farms/{farm_id}/benchmarks/cohorts", {
        params: { path: { farm_id: farmId } },
      }),
    ]);

    if (optRes.error || !optRes.data || cohortsRes.error || !cohortsRes.data) {
      return {
        status: "error",
        error: extractErrorMessage(optRes.error ?? cohortsRes.error, fallbackError),
        optIn: null,
        cohorts: null,
      };
    }

    return {
      status: "ready",
      error: null,
      optIn: optRes.data,
      cohorts: cohortsRes.data,
    };
  } catch (err) {
    return {
      status: "provider_unavailable",
      error: extractErrorMessage(err, fallbackError),
      optIn: null,
      cohorts: null,
    };
  }
}

async function fetchBenchmarkCompareSnapshot(
  farmId: string,
  cropSlug: string,
  seasonYear: number,
  scope: "regional" | "national",
  selectedCurrency: string,
  fallbackError: string,
): Promise<{ data: BenchmarkCompareResponse | null; error: string | null }> {
  try {
    const res = await apiClient.GET("/api/v1/farms/{farm_id}/benchmarks/compare", {
      params: {
        path: { farm_id: farmId },
        query: {
          crop_slug: cropSlug,
          season_year: seasonYear,
          scope,
          ...(selectedCurrency ? { currency_code: selectedCurrency } : {}),
        },
      },
    });
    if (res.error || !res.data) {
      return {
        data: null,
        error: extractErrorMessage(res.error, fallbackError),
      };
    }
    return { data: res.data, error: null };
  } catch (err) {
    return {
      data: null,
      error: extractErrorMessage(err, fallbackError),
    };
  }
}

export function CooperativeBenchmarksPanel({
  farmId,
  canManageFarm,
  userRole,
}: CooperativeBenchmarksPanelProps) {
  const t = useTranslations("benchmarks");
  const tc = useTranslations("benchmarkCompare");

  const [loadStatus, setLoadStatus] = React.useState<DataPanelStatus>("loading");
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [optIn, setOptIn] = React.useState<BenchmarkOptInResponse | null>(null);
  const [cohorts, setCohorts] = React.useState<BenchmarkCohortsListResponse | null>(null);

  const [selectedCropSlug, setSelectedCropSlug] = React.useState<string>("");
  const [selectedYear, setSelectedYear] = React.useState<number | null>(null);
  const [scope, setScope] = React.useState<"regional" | "national">("regional");
  const [selectedCurrency, setSelectedCurrency] = React.useState<string>("");

  const [compareData, setCompareData] = React.useState<BenchmarkCompareResponse | null>(null);
  const [compareError, setCompareError] = React.useState<string | null>(null);
  const [isRefreshingJob, setIsRefreshingJob] = React.useState<boolean>(false);
  const [refreshNotice, setRefreshNotice] = React.useState<string | null>(null);

  const fallbackError = t("loadErrorFallback");

  const applyBaseSnapshot = React.useCallback(
    (snapshot: BenchmarkBaseSnapshot) => {
      setLoadStatus(snapshot.status);
      setLoadError(snapshot.error);
      setOptIn(snapshot.optIn);
      setCohorts(snapshot.cohorts);

      const items = snapshot.cohorts?.items ?? [];
      if (items.length > 0) {
        const currentValid = items.some(
          (it) => it.crop_slug === selectedCropSlug && it.season_year === selectedYear,
        );
        if (!currentValid) {
          const firstItem = items[0]!;
          setSelectedCropSlug(firstItem.crop_slug);
          setSelectedYear(firstItem.season_year);
          setSelectedCurrency(firstItem.currency_codes?.[0] ?? "");
        }
      }
    },
    [selectedCropSlug, selectedYear],
  );

  const loadBase = React.useCallback(async () => {
    setLoadStatus("loading");
    setLoadError(null);
    const snapshot = await fetchBenchmarkBaseSnapshot(farmId, fallbackError);
    applyBaseSnapshot(snapshot);
  }, [applyBaseSnapshot, fallbackError, farmId]);

  const refreshBase = React.useCallback(async () => {
    const snapshot = await fetchBenchmarkBaseSnapshot(farmId, fallbackError);
    applyBaseSnapshot(snapshot);
  }, [applyBaseSnapshot, fallbackError, farmId]);

  React.useEffect(() => {
    let cancelled = false;
    void fetchBenchmarkBaseSnapshot(farmId, fallbackError).then((snapshot) => {
      if (!cancelled) {
        applyBaseSnapshot(snapshot);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [applyBaseSnapshot, fallbackError, farmId]);

  const activeCohortOption = React.useMemo(() => {
    if (!cohorts || !selectedCropSlug || selectedYear === null) return null;
    return (
      (cohorts.items ?? []).find(
        (it) => it.crop_slug === selectedCropSlug && it.season_year === selectedYear,
      ) ?? null
    );
  }, [cohorts, selectedCropSlug, selectedYear]);

  const availableCurrencies = React.useMemo(() => {
    const fromOpt = activeCohortOption?.currency_codes ?? [];
    const fromCompare = compareData?.data.available_currency_codes ?? [];
    return Array.from(new Set([...fromOpt, ...fromCompare])).sort();
  }, [activeCohortOption, compareData]);

  const loadComparison = React.useCallback(async () => {
    if (!optIn?.is_opted_in || !selectedCropSlug || selectedYear === null) {
      setCompareData(null);
      return;
    }
    setCompareError(null);
    const result = await fetchBenchmarkCompareSnapshot(
      farmId,
      selectedCropSlug,
      selectedYear,
      scope,
      selectedCurrency,
      fallbackError,
    );
    setCompareError(result.error);
    if (result.data) {
      setCompareData(result.data);
    }
  }, [fallbackError, farmId, optIn?.is_opted_in, scope, selectedCropSlug, selectedCurrency, selectedYear]);

  React.useEffect(() => {
    if (!optIn?.is_opted_in || !selectedCropSlug || selectedYear === null) {
      return;
    }
    let cancelled = false;
    void fetchBenchmarkCompareSnapshot(
      farmId,
      selectedCropSlug,
      selectedYear,
      scope,
      selectedCurrency,
      fallbackError,
    ).then((result) => {
      if (!cancelled) {
        setCompareError(result.error);
        if (result.data) {
          setCompareData(result.data);
        }
      }
    });
    return () => {
      cancelled = true;
    };
  }, [fallbackError, farmId, optIn?.is_opted_in, scope, selectedCropSlug, selectedCurrency, selectedYear]);

  async function handleRefreshCohorts() {
    setRefreshNotice(null);
    setCompareError(null);
    setIsRefreshingJob(true);
    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/benchmarks/refresh", {
        params: { path: { farm_id: farmId } },
      });
      if (res.error || !res.data) {
        setCompareError(extractErrorMessage(res.error, t("loadErrorFallback")));
        return;
      }
      setRefreshNotice(t("refreshQueuedNotice"));
      await loadComparison();
    } catch (err) {
      setCompareError(extractErrorMessage(err, t("loadErrorFallback")));
    } finally {
      setIsRefreshingJob(false);
    }
  }

  const cropChoices = React.useMemo(() => {
    if (!cohorts) return [];
    const seen = new Map<string, string>();
    for (const item of cohorts.items ?? []) {
      if (!seen.has(item.crop_slug)) {
        seen.set(item.crop_slug, item.crop_label);
      }
    }
    return Array.from(seen.entries()).map(([slug, label]) => ({ slug, label }));
  }, [cohorts]);

  const yearChoices = React.useMemo(() => {
    if (!cohorts) return [];
    const years = (cohorts.items ?? [])
      .filter((it) => !selectedCropSlug || it.crop_slug === selectedCropSlug)
      .map((it) => it.season_year);
    return Array.from(new Set(years)).sort((a, b) => b - a);
  }, [cohorts, selectedCropSlug]);

  const compareMetrics = React.useMemo(
    () => compareData?.data.metrics ?? [],
    [compareData],
  );

  const readyMetricCards = React.useMemo(
    () => compareMetrics.filter((m) => m.status === "ready"),
    [compareMetrics],
  );

  return (
    <div className="min-w-0 max-w-full space-y-6">
      <DataPanel
        status={loadStatus}
        errorMessage={loadError}
        onRetry={() => void loadBase()}
      >
        {optIn ? (
          <div className="min-w-0 max-w-full space-y-6">
            <BenchmarkConsentCard
              farmId={farmId}
              optIn={optIn}
              canManageFarm={canManageFarm}
              userRole={userRole}
              onConsentUpdated={refreshBase}
            />

            {!optIn.is_opted_in ? (
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Users
                        className="h-4 w-4 text-(--lg-ink-muted)"
                        strokeWidth={1.75}
                        aria-hidden="true"
                      />
                      <CardTitle>{tc("optInRequiredTitle")}</CardTitle>
                    </div>
                    <EpistemicBadge badge="INSUFFICIENT_INPUTS" />
                  </div>
                </CardHeader>
                <CardContent>
                  <p className="text-xs leading-relaxed text-(--lg-ink-secondary)">
                    {tc("optInRequiredBody")}
                  </p>
                </CardContent>
              </Card>
            ) : cohorts && (cohorts.items ?? []).length === 0 ? (
              <Card>
                <CardHeader>
                  <CardTitle>{t("emptySeasonsTitle")}</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-xs text-(--lg-ink-secondary)">{t("emptySeasonsBody")}</p>
                </CardContent>
              </Card>
            ) : (
              <Card className="min-w-0 max-w-full overflow-hidden">
                <CardHeader>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <CardTitle>{t("title")}</CardTitle>
                      <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("subtitle")}</p>
                    </div>

                    {canManageFarm ? (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={isRefreshingJob}
                        onClick={() => void handleRefreshCohorts()}
                      >
                        <RefreshCw
                          className={`h-3.5 w-3.5 ${isRefreshingJob ? "animate-spin" : ""}`}
                          strokeWidth={1.75}
                          aria-hidden="true"
                        />
                        <span>{isRefreshingJob ? t("refreshingButton") : t("refreshButton")}</span>
                      </Button>
                    ) : null}
                  </div>
                </CardHeader>

                <CardContent className="min-w-0 max-w-full space-y-5">
                  {refreshNotice ? <InlineAlert variant="info">{refreshNotice}</InlineAlert> : null}
                  {compareError ? <InlineAlert variant="error">{compareError}</InlineAlert> : null}

                  {/* Cohort Filters */}
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="space-y-1">
                      <label
                        htmlFor="benchmark-crop-select"
                        className="block text-xs font-semibold text-(--lg-ink-primary)"
                      >
                        {tc("cropLabel")}
                      </label>
                      <select
                        id="benchmark-crop-select"
                        value={selectedCropSlug}
                        onChange={(e) => {
                          const nextSlug = e.target.value;
                          setSelectedCropSlug(nextSlug);
                          const matching = (cohorts?.items ?? []).find(
                            (it) => it.crop_slug === nextSlug,
                          );
                          if (matching) {
                            setSelectedYear(matching.season_year);
                          }
                        }}
                        className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine)"
                      >
                        {cropChoices.map((c) => (
                          <option key={c.slug} value={c.slug}>
                            {c.label}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="space-y-1">
                      <label
                        htmlFor="benchmark-year-select"
                        className="block text-xs font-semibold text-(--lg-ink-primary)"
                      >
                        {tc("seasonYearLabel")}
                      </label>
                      <select
                        id="benchmark-year-select"
                        value={selectedYear ?? ""}
                        onChange={(e) => setSelectedYear(Number(e.target.value))}
                        className="tabular-data h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine)"
                      >
                        {yearChoices.map((yr) => (
                          <option key={yr} value={yr}>
                            {yr}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="space-y-1">
                      <span className="block text-xs font-semibold text-(--lg-ink-primary)">
                        {tc("scopeLabel")}
                      </span>
                      <div className="flex min-w-0 gap-1.5">
                        <button
                          type="button"
                          onClick={() => setScope("regional")}
                          className={`min-h-11 min-w-0 flex-1 rounded-[8px] border px-2.5 text-xs font-medium transition-colors duration-150 sm:min-h-9 ${
                            scope === "regional"
                              ? "border-(--lg-pine) bg-(--lg-pine-soft) text-(--lg-pine)"
                              : "border-(--lg-border-strong) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
                          }`}
                        >
                          <span className="block truncate">
                            {tc("scopeRegional", { region: optIn.region_code })}
                          </span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setScope("national")}
                          className={`min-h-11 min-w-0 flex-1 rounded-[8px] border px-2.5 text-xs font-medium transition-colors duration-150 sm:min-h-9 ${
                            scope === "national"
                              ? "border-(--lg-pine) bg-(--lg-pine-soft) text-(--lg-pine)"
                              : "border-(--lg-border-strong) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
                          }`}
                        >
                          <span className="block truncate">
                            {tc("scopeNational", { country: optIn.country_code })}
                          </span>
                        </button>
                      </div>
                    </div>

                    <div className="space-y-1">
                      <label
                        htmlFor="benchmark-currency-select"
                        className="block text-xs font-semibold text-(--lg-ink-primary)"
                      >
                        {tc("currencyLabel")}
                      </label>
                      <select
                        id="benchmark-currency-select"
                        value={selectedCurrency}
                        onChange={(e) => setSelectedCurrency(e.target.value)}
                        disabled={availableCurrencies.length === 0}
                        className="tabular-data h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine) disabled:opacity-60"
                      >
                        {availableCurrencies.length === 0 ? (
                          <option value="">{tc("noCurrencyOption")}</option>
                        ) : (
                          availableCurrencies.map((ccy) => (
                            <option key={ccy} value={ccy}>
                              {ccy}
                            </option>
                          ))
                        )}
                      </select>
                    </div>
                  </div>

                  {compareData ? (
                    <div className="min-w-0 max-w-full space-y-5">
                      {/* Ready summary metric cards */}
                      {readyMetricCards.length > 0 ? (
                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                          {readyMetricCards.slice(0, 6).map((m) => (
                            <div
                              key={`${m.metric_code}:${m.currency_code}`}
                              className="min-w-0 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3.5"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-1.5">
                                <span className="text-xs font-semibold text-(--lg-ink-primary)">
                                  {m.metric_label}
                                </span>
                                <EpistemicBadge badge={m.epistemic_badge} />
                              </div>
                              <div className="tabular-data mt-2 flex items-baseline justify-between gap-2">
                                <span className="text-lg font-semibold text-(--lg-pine)">
                                  {m.farm_value ?? tc("notRecordedValue")}
                                  {m.farm_value !== null ? ` ${m.unit}` : ""}
                                </span>
                                <span className="text-[11px] text-(--lg-ink-secondary)">
                                  {tc("colP50")}: {m.p50} {m.unit}
                                </span>
                              </div>
                              <div className="tabular-data mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-(--lg-ink-muted)">
                                <span>{m.cohort_size_band}</span>
                                {m.farm_quartile_band ? (
                                  <Badge variant="neutral">
                                    {tc(`bands.${m.farm_quartile_band}`)}
                                  </Badge>
                                ) : null}
                              </div>
                            </div>
                          ))}
                        </div>
                      ) : null}

                      {/* Quartile IQR Chart (zero min/max whiskers) */}
                      <BenchmarkQuartileChart metrics={compareMetrics} />

                      {/* Tabular Quartile Breakdown */}
                      <div className="space-y-2">
                        <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
                          {tc("tableTitle")}
                        </h3>
                        <div className="min-w-0 max-w-full overflow-x-auto rounded-[10px] border border-(--lg-border)">
                          <table className="w-full min-w-[760px] border-collapse text-left text-xs">
                            <thead>
                              <tr className="border-b border-(--lg-border) bg-(--lg-canvas) text-(--lg-ink-muted)">
                                <th className="px-4 py-2.5 font-semibold">{tc("colMetric")}</th>
                                <th className="px-3 py-2.5 font-semibold">{tc("colYourFarm")}</th>
                                <th className="px-3 py-2.5 font-semibold">{tc("colP25")}</th>
                                <th className="px-3 py-2.5 font-semibold">{tc("colP50")}</th>
                                <th className="px-3 py-2.5 font-semibold">{tc("colP75")}</th>
                                <th className="px-3 py-2.5 font-semibold">{tc("colCohortBand")}</th>
                                <th className="px-3 py-2.5 font-semibold">{tc("colPosition")}</th>
                                <th className="px-4 py-2.5 font-semibold">
                                  {tc("colCalibratedShare")}
                                </th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-(--lg-border) bg-(--lg-surface)">
                              {compareMetrics.map((m) => (
                                <tr key={`${m.metric_code}:${m.currency_code}`}>
                                  <td className="px-4 py-3">
                                    <div className="flex flex-wrap items-center gap-1.5">
                                      <span className="font-semibold text-(--lg-ink-primary)">
                                        {m.metric_label}
                                      </span>
                                      <EpistemicBadge badge={m.epistemic_badge} />
                                    </div>
                                    <div className="tabular-data text-[11px] text-(--lg-ink-muted)">
                                      {m.unit}
                                    </div>
                                  </td>

                                  <td className="tabular-data px-3 py-3 font-semibold text-(--lg-ink-primary)">
                                    {m.farm_value ?? "—"}
                                  </td>

                                  {m.status === "ready" ? (
                                    <>
                                      <td className="tabular-data px-3 py-3 text-(--lg-ink-secondary)">
                                        {m.p25}
                                      </td>
                                      <td className="tabular-data px-3 py-3 font-semibold text-(--lg-ink-primary)">
                                        {m.p50}
                                      </td>
                                      <td className="tabular-data px-3 py-3 text-(--lg-ink-secondary)">
                                        {m.p75}
                                      </td>
                                      <td className="tabular-data px-3 py-3">
                                        <Badge variant="neutral">{m.cohort_size_band}</Badge>
                                      </td>
                                      <td className="px-3 py-3">
                                        {m.farm_quartile_band ? (
                                          <Badge variant="pine">
                                            {tc(`bands.${m.farm_quartile_band}`)}
                                          </Badge>
                                        ) : (
                                          <span className="text-(--lg-ink-muted)">—</span>
                                        )}
                                      </td>
                                      <td className="tabular-data px-4 py-3 text-(--lg-ink-secondary)">
                                        {m.calibrated_farm_fraction !== null &&
                                        m.calibrated_farm_fraction !== undefined
                                          ? tc("calibratedFractionValue", {
                                              pct: Math.round(m.calibrated_farm_fraction * 100),
                                            })
                                          : "—"}
                                      </td>
                                    </>
                                  ) : m.status === "economics_opt_in_required" ? (
                                    <td colSpan={6} className="px-3 py-3">
                                      <div className="flex flex-wrap items-center gap-2">
                                        <Badge variant="neutral">
                                          {tc("economicsOptInRequiredBadge")}
                                        </Badge>
                                        <span className="text-[11px] text-(--lg-ink-secondary)">
                                          {tc("economicsOptInRequiredHint")}
                                        </span>
                                      </div>
                                    </td>
                                  ) : (
                                    <td colSpan={6} className="px-3 py-3">
                                      <div className="flex flex-wrap items-center gap-2">
                                        <Badge variant="neutral">{tc("cohortTooSmallBadge")}</Badge>
                                        <span className="text-[11px] text-(--lg-ink-secondary)">
                                          {tc("cohortTooSmallHint")}
                                        </span>
                                        {m.national_fallback_available && scope === "regional" ? (
                                          <Button
                                            type="button"
                                            variant="secondary"
                                            size="sm"
                                            onClick={() => setScope("national")}
                                          >
                                            {tc("switchToNationalButton")}
                                          </Button>
                                        ) : null}
                                      </div>
                                    </td>
                                  )}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>

                      <ProvenanceStrip provenance={normalizeProvenance(compareData.provenance)} />
                    </div>
                  ) : null}
                </CardContent>
              </Card>
            )}
          </div>
        ) : null}
      </DataPanel>
    </div>
  );
}
