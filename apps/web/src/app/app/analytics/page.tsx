// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { LineChart as LineChartIcon, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type CropRotationMatrixResponse,
  type ErrorEnvelope,
  type MultiSeasonAnalyticsResponse,
  type ParcelSummary,
} from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";
import { normalizeProvenance } from "@/lib/api/provenance";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { formatYield, parseDecimalNumber } from "@/lib/utils";
import { useFarms } from "@/lib/workspace/farm-context";
import { useFarmPermissions } from "@/lib/workspace/permissions";
import { CropRotationMatrix } from "@/components/analytics/CropRotationMatrix";
import { SeasonRollupTable } from "@/components/analytics/SeasonRollupTable";
import { YearOverYearTrendCharts } from "@/components/analytics/YearOverYearTrendCharts";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";

function AnalyticsWorkspaceInner() {
  const t = useTranslations("analytics");
  const tf = useTranslations("farms");
  const searchParams = useSearchParams();
  const initialParcelId = searchParams?.get("parcelId") ?? "";

  const { user } = useAuth();
  const {
    farms,
    activeFarm,
    activeFarmId,
    isLoading: farmsLoading,
    error: farmsError,
    refreshFarms,
  } = useFarms();
  const permissions = useFarmPermissions();

  const preferredUnits: PreferredUnitSystem =
    user?.preferred_units === "imperial" ? "imperial" : "metric";

  const [selectedParcelId, setSelectedParcelId] = React.useState<string>(initialParcelId);
  const [selectedCropSlug, setSelectedCropSlug] = React.useState<string>("");
  const [startYear, setStartYear] = React.useState<string>("");
  const [endYear, setEndYear] = React.useState<string>("");
  const [selectedCurrency, setSelectedCurrency] = React.useState<string>("");
  const [loadSeq, setLoadSeq] = React.useState<number>(0);

  const [isRefreshing, setIsRefreshing] = React.useState<boolean>(false);
  const [actionBanner, setActionBanner] = React.useState<{
    variant: "success" | "error";
    text: string;
  } | null>(null);

  const [snapshot, setSnapshot] = React.useState<{
    farmId: string;
    status: DataPanelStatus;
    errorMsg: string | null;
    requestId: string | null;
    parcels: ParcelSummary[];
    analytics: MultiSeasonAnalyticsResponse | null;
    rotation: CropRotationMatrixResponse | null;
  } | null>(null);

  React.useEffect(() => {
    if (!activeFarmId) return;
    let cancelled = false;

    const parsedStart = startYear ? Number.parseInt(startYear, 10) : undefined;
    const parsedEnd = endYear ? Number.parseInt(endYear, 10) : undefined;

    void (async () => {
      try {
        const [parcelsRes, analyticsRes, rotationRes] = await Promise.all([
          apiClient.GET("/api/v1/farms/{farm_id}/parcels", {
            params: { path: { farm_id: activeFarmId }, query: { limit: 100, offset: 0 } },
          }),
          apiClient.GET("/api/v1/farms/{farm_id}/analytics/multi-season", {
            params: {
              path: { farm_id: activeFarmId },
              query: {
                parcel_id: selectedParcelId || undefined,
                crop_slug: selectedCropSlug || undefined,
                start_year: parsedStart,
                end_year: parsedEnd,
                currency_code: selectedCurrency || undefined,
              },
            },
          }),
          apiClient.GET("/api/v1/farms/{farm_id}/analytics/rotation", {
            params: { path: { farm_id: activeFarmId } },
          }),
        ]);

        if (cancelled) return;
        if (analyticsRes.data && rotationRes.data) {
          setSnapshot({
            farmId: activeFarmId,
            status: "ready",
            errorMsg: null,
            requestId: null,
            parcels: parcelsRes.data?.items ?? [],
            analytics: analyticsRes.data,
            rotation: rotationRes.data,
          });
          return;
        }

        const errPayload = analyticsRes.error ?? rotationRes.error;
        const errEnv = errPayload as Partial<ErrorEnvelope> | undefined;
        setSnapshot({
          farmId: activeFarmId,
          status: "error",
          errorMsg: extractErrorMessage(errPayload, t("loadErrorFallback")),
          requestId: errEnv?.error?.request_id ?? null,
          parcels: parcelsRes.data?.items ?? [],
          analytics: null,
          rotation: null,
        });
      } catch (err) {
        if (cancelled) return;
        setSnapshot({
          farmId: activeFarmId,
          status: "error",
          errorMsg: extractErrorMessage(err, t("loadErrorFallback")),
          requestId: null,
          parcels: [],
          analytics: null,
          rotation: null,
        });
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [
    activeFarmId,
    selectedParcelId,
    selectedCropSlug,
    startYear,
    endYear,
    selectedCurrency,
    loadSeq,
    t,
  ]);

  async function handleRefreshRollups() {
    if (!activeFarmId) return;
    setIsRefreshing(true);
    setActionBanner(null);
    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/analytics/refresh", {
        params: { path: { farm_id: activeFarmId } },
        body: {
          parcel_id: selectedParcelId || null,
          stale_only: false,
          async_mode: false,
        },
      });
      if (res.data) {
        setActionBanner({
          variant: "success",
          text: t("refreshSuccessNotice", { count: res.data.seasons_computed }),
        });
        setLoadSeq((n) => n + 1);
      } else {
        setActionBanner({
          variant: "error",
          text: extractErrorMessage(res.error, t("refreshErrorFallback")),
        });
      }
    } catch (err) {
      setActionBanner({
        variant: "error",
        text: extractErrorMessage(err, t("refreshErrorFallback")),
      });
    } finally {
      setIsRefreshing(false);
    }
  }

  const activeSnap = activeFarmId && snapshot?.farmId === activeFarmId ? snapshot : null;
  const dataStatus: DataPanelStatus = activeSnap ? activeSnap.status : "loading";
  const parcels = activeSnap?.parcels ?? [];
  const analyticsData = activeSnap?.analytics?.data ?? null;
  const analyticsProv = activeSnap?.analytics?.provenance ?? null;
  const rotationData = activeSnap?.rotation?.data ?? null;

  const availableYears = analyticsData?.available_years ?? [];
  const availableCrops = analyticsData?.available_crops ?? [];
  const availableCurrencies = analyticsData?.available_currencies ?? [];
  const rollups = analyticsData?.parcel_rollups ?? [];
  const yearlySeries = analyticsData?.yearly_farm_series ?? [];
  const effectiveCurrency =
    selectedCurrency || analyticsData?.selected_currency_code || availableCurrencies[0] || "";

  const latestActiveYear = [...yearlySeries].reverse().find((pt) => pt.has_seasons) ?? null;
  const calibratedCount = rollups.filter(
    (r) => r.calibration_status === "calibrated",
  ).length;

  return (
    <div className="min-w-0 max-w-full space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-display flex items-center gap-2 text-2xl font-semibold tracking-[-0.02em] text-(--lg-ink-primary)">
              <LineChartIcon
                className="h-5 w-5 text-(--lg-pine)"
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <span>{t("pageTitle")}</span>
            </h1>
            {activeFarm ? (
              <Badge variant="pine">{tf(`roles.${activeFarm.my_role}`)}</Badge>
            ) : null}
          </div>
          <p className="text-sm text-(--lg-ink-secondary)">{t("pageSubtitle")}</p>
        </div>

        {activeFarm && permissions.canWriteOperations ? (
          <Button
            variant="secondary"
            size="md"
            onClick={() => void handleRefreshRollups()}
            disabled={isRefreshing}
          >
            <RefreshCw
              className={`h-4 w-4 ${isRefreshing ? "animate-spin" : ""}`}
              strokeWidth={1.75}
              aria-hidden="true"
            />
            <span>{isRefreshing ? t("refreshingButton") : t("refreshButton")}</span>
          </Button>
        ) : null}
      </div>

      {actionBanner ? (
        <InlineAlert variant={actionBanner.variant}>{actionBanner.text}</InlineAlert>
      ) : null}

      <DataPanel
        status={farmsLoading ? "loading" : farmsError ? "error" : "ready"}
        errorMessage={farmsError}
        onRetry={() => void refreshFarms()}
      >
        {farms.length === 0 || !activeFarm ? (
          <Card className="max-w-xl">
            <CardHeader>
              <CardTitle>{t("noFarmTitle")}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm text-(--lg-ink-secondary)">{t("noFarmBody")}</p>
              <Link
                href="/app"
                className="inline-flex h-9 items-center rounded-[8px] bg-(--lg-pine) px-4 text-sm font-medium text-(--lg-ink-inverse) transition-colors duration-150 hover:bg-(--lg-pine-hover)"
              >
                {t("goToFarmsButton")}
              </Link>
            </CardContent>
          </Card>
        ) : (
          <div className="space-y-6">
            {/* Filter Bar */}
            <div className="grid grid-cols-1 gap-2.5 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3.5 sm:grid-cols-2 lg:grid-cols-5">
              <label className="space-y-1 text-xs">
                <span className="font-semibold text-(--lg-ink-secondary)">
                  {t("filterParcelLabel")}
                </span>
                <select
                  aria-label={t("filterParcelLabel")}
                  value={selectedParcelId}
                  onChange={(e) => setSelectedParcelId(e.target.value)}
                  className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-canvas) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  <option value="">{t("allParcelsOption")}</option>
                  {parcels.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="space-y-1 text-xs">
                <span className="font-semibold text-(--lg-ink-secondary)">
                  {t("filterCropLabel")}
                </span>
                <select
                  aria-label={t("filterCropLabel")}
                  value={selectedCropSlug}
                  onChange={(e) => setSelectedCropSlug(e.target.value)}
                  className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-canvas) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  <option value="">{t("allCropsOption")}</option>
                  {availableCrops.map((c) => (
                    <option key={c.crop_slug} value={c.crop_slug}>
                      {c.crop_name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="space-y-1 text-xs">
                <span className="font-semibold text-(--lg-ink-secondary)">
                  {t("filterStartYearLabel")}
                </span>
                <select
                  aria-label={t("filterStartYearLabel")}
                  value={startYear}
                  onChange={(e) => setStartYear(e.target.value)}
                  className="tabular-data h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-canvas) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  <option value="">{t("allYearsOption")}</option>
                  {availableYears.map((yr) => (
                    <option key={yr} value={String(yr)}>
                      {yr}
                    </option>
                  ))}
                </select>
              </label>

              <label className="space-y-1 text-xs">
                <span className="font-semibold text-(--lg-ink-secondary)">
                  {t("filterEndYearLabel")}
                </span>
                <select
                  aria-label={t("filterEndYearLabel")}
                  value={endYear}
                  onChange={(e) => setEndYear(e.target.value)}
                  className="tabular-data h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-canvas) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  <option value="">{t("allYearsOption")}</option>
                  {availableYears.map((yr) => (
                    <option key={yr} value={String(yr)}>
                      {yr}
                    </option>
                  ))}
                </select>
              </label>

              <label className="space-y-1 text-xs">
                <span className="font-semibold text-(--lg-ink-secondary)">
                  {t("filterCurrencyLabel")}
                </span>
                <select
                  aria-label={t("filterCurrencyLabel")}
                  value={effectiveCurrency}
                  onChange={(e) => setSelectedCurrency(e.target.value)}
                  className="tabular-data h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-canvas) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  {availableCurrencies.length === 0 ? (
                    <option value="">{t("noCurrenciesOption")}</option>
                  ) : (
                    availableCurrencies.map((code) => (
                      <option key={code} value={code}>
                        {code}
                      </option>
                    ))
                  )}
                </select>
              </label>
            </div>

            <DataPanel
              status={dataStatus}
              errorMessage={activeSnap?.errorMsg ?? null}
              requestId={activeSnap?.requestId ?? null}
              onRetry={() => setLoadSeq((n) => n + 1)}
            >
              {rollups.length === 0 ? (
                <Card>
                  <CardHeader>
                    <CardTitle>{t("emptyTitle")}</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <p className="text-sm text-(--lg-ink-secondary)">{t("emptyBody")}</p>
                  </CardContent>
                </Card>
              ) : (
                <div className="space-y-6">
                  {/* KPI Summary Strip */}
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) px-4 py-3">
                      <div className="text-[11px] font-medium text-(--lg-ink-secondary)">
                        {t("summarySeasonsLabel")}
                      </div>
                      <div className="tabular-data mt-1 font-display text-xl font-semibold text-(--lg-ink-primary)">
                        {rollups.length}
                      </div>
                    </div>

                    <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) px-4 py-3">
                      <div className="text-[11px] font-medium text-(--lg-ink-secondary)">
                        {t("summaryYieldLabel")}
                      </div>
                      <div className="tabular-data mt-1 font-display text-xl font-semibold text-(--lg-ink-primary)">
                        {formatYield(latestActiveYear?.weighted_yield_t_ha, preferredUnits)}
                      </div>
                    </div>

                    <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) px-4 py-3">
                      <div className="text-[11px] font-medium text-(--lg-ink-secondary)">
                        {t("summaryWueLabel")}
                      </div>
                      <div className="tabular-data mt-1 font-display text-xl font-semibold text-(--lg-ink-primary)">
                        {(() => {
                          const w = parseDecimalNumber(latestActiveYear?.weighted_wue_kg_m3);
                          return w !== null ? `${w.toFixed(3)} kg/m3` : "—";
                        })()}
                      </div>
                    </div>

                    <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) px-4 py-3">
                      <div className="text-[11px] font-medium text-(--lg-ink-secondary)">
                        {t("summaryCalibrationLabel")}
                      </div>
                      <div className="tabular-data mt-1 font-display text-xl font-semibold text-(--lg-ink-primary)">
                        {t("summaryRatioValue", {
                          calibrated: calibratedCount,
                          total: rollups.length,
                        })}
                      </div>
                    </div>
                  </div>

                  {/* Year-over-Year Daylight Charts */}
                  <YearOverYearTrendCharts
                    yearlySeries={yearlySeries}
                    availableCurrencies={availableCurrencies}
                    selectedCurrency={effectiveCurrency}
                    onSelectCurrency={setSelectedCurrency}
                    preferredUnits={preferredUnits}
                  />

                  {/* Crop-Rotation Matrix */}
                  {rotationData ? (
                    <CropRotationMatrix
                      matrix={rotationData}
                      preferredUnits={preferredUnits}
                    />
                  ) : null}

                  {/* Multi-Year Season Rollup Table */}
                  <SeasonRollupTable
                    rollups={rollups}
                    provenance={analyticsProv ? normalizeProvenance(analyticsProv) : null}
                    status={dataStatus}
                    errorMessage={activeSnap?.errorMsg ?? null}
                    requestId={activeSnap?.requestId ?? null}
                    selectedCurrency={effectiveCurrency}
                    preferredUnits={preferredUnits}
                    onRetry={() => setLoadSeq((n) => n + 1)}
                  />
                </div>
              )}
            </DataPanel>
          </div>
        )}
      </DataPanel>
    </div>
  );
}

export default function AnalyticsWorkspacePage() {
  return (
    <React.Suspense fallback={<div className="min-h-[240px]" />}>
      <AnalyticsWorkspaceInner />
    </React.Suspense>
  );
}
