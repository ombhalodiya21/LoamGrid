// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type DiseaseScreeningResponse,
  type ErrorEnvelope,
  type GddResponse,
  type ParcelSummary,
  type ParcelWeatherResponse,
  type SeasonSummary,
  type SprayWindowsResponse,
  type WaterBalanceResponse,
} from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import { useParcelJobs } from "@/lib/jobs/use-parcel-jobs";
import { useFarmPermissions } from "@/lib/workspace/permissions";
import { formatLength, type PreferredUnitSystem } from "@/lib/map/units";
import { AsyncJobPill } from "@/components/epistemic/AsyncJobPill";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Button } from "@/components/ui/button";
import { InlineAlert } from "@/components/ui/inline-alert";
import { DiseaseScreeningCard } from "./DiseaseScreeningCard";
import { GddPhenologyCard } from "./GddPhenologyCard";
import { ParcelCalibrationCard } from "./ParcelCalibrationCard";
import { SprayWindowTimeline } from "./SprayWindowTimeline";
import { WaterBalancePanel } from "./WaterBalancePanel";

export interface ParcelWeatherTabProps {
  parcel: ParcelSummary;
  activeYearSeason: SeasonSummary | null;
  preferredUnits: PreferredUnitSystem;
  canTriggerAnalysis: boolean;
  canWriteOperations?: boolean;
  onJumpToSeasons?: () => void;
}

interface WeatherBundleState {
  parcelId: string | null;
  weather: ParcelWeatherResponse | null;
  spray: SprayWindowsResponse | null;
  waterBalance: WaterBalanceResponse | null;
  gdd: GddResponse | null;
  disease: DiseaseScreeningResponse | null;
  error: string | null;
  requestId: string | null;
}

export function ParcelWeatherTab({
  parcel,
  activeYearSeason,
  preferredUnits,
  canTriggerAnalysis,
  canWriteOperations,
  onJumpToSeasons,
}: ParcelWeatherTabProps) {
  const tw = useTranslations("weather");
  const te = useTranslations("enrichment");
  const permissions = useFarmPermissions();
  const effectiveCanWriteOperations = canWriteOperations ?? permissions.canWriteOperations;

  const {
    latestByType,
    isRefreshing,
    refreshError,
    triggerRefresh,
  } = useParcelJobs(parcel.id, {
    loadErrorFallback: te("loadErrorFallback"),
    refreshErrorFallback: te("refreshErrorFallback"),
    retryErrorFallback: te("retryErrorFallback"),
  });

  const weatherJob = latestByType["enrichment.weather_sync"];
  const prevJobMarkerRef = React.useRef<string | null>(null);

  const [bundle, setBundle] = React.useState<WeatherBundleState>({
    parcelId: null,
    weather: null,
    spray: null,
    waterBalance: null,
    gdd: null,
    disease: null,
    error: null,
    requestId: null,
  });
  const [isLoading, setIsLoading] = React.useState<boolean>(true);
  const seqRef = React.useRef<number>(0);

  const fetchAll = React.useCallback(
    async (signal?: AbortSignal) => {
      const seq = ++seqRef.current;
      setIsLoading(true);
      try {
        const seasonQuery = activeYearSeason ? { season_id: activeYearSeason.id } : {};
        const [wRes, sRes, wbRes, gRes, dRes] = await Promise.all([
          apiClient.GET("/api/v1/parcels/{parcel_id}/weather", {
            params: { path: { parcel_id: parcel.id }, query: { days: 30 } },
            signal,
          }),
          apiClient.GET("/api/v1/parcels/{parcel_id}/spray-windows", {
            params: { path: { parcel_id: parcel.id }, query: { hours: 48 } },
            signal,
          }),
          apiClient.GET("/api/v1/parcels/{parcel_id}/water-balance", {
            params: { path: { parcel_id: parcel.id }, query: seasonQuery },
            signal,
          }),
          apiClient.GET("/api/v1/parcels/{parcel_id}/gdd", {
            params: { path: { parcel_id: parcel.id }, query: seasonQuery },
            signal,
          }),
          apiClient.GET("/api/v1/parcels/{parcel_id}/disease-screening", {
            params: { path: { parcel_id: parcel.id } },
            signal,
          }),
        ]);

        if (signal?.aborted || seq !== seqRef.current) return;

        const firstErr =
          wRes.error ?? sRes.error ?? wbRes.error ?? gRes.error ?? dRes.error ?? null;
        const errEnvelope = firstErr as Partial<ErrorEnvelope> | null;

        setBundle({
          parcelId: parcel.id,
          weather: wRes.data ?? null,
          spray: sRes.data ?? null,
          waterBalance: wbRes.data ?? null,
          gdd: gRes.data ?? null,
          disease: dRes.data ?? null,
          error: firstErr ? extractErrorMessage(firstErr, tw("loadErrorFallback")) : null,
          requestId: errEnvelope?.error?.request_id ?? null,
        });
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (signal?.aborted || seq !== seqRef.current) return;
        setBundle((prev) => ({
          ...prev,
          parcelId: parcel.id,
          error: extractErrorMessage(err, tw("loadErrorFallback")),
        }));
      } finally {
        if (!signal?.aborted && seq === seqRef.current) {
          setIsLoading(false);
        }
      }
    },
    [parcel.id, activeYearSeason, tw],
  );

  React.useEffect(() => {
    const controller = new AbortController();
    void fetchAll(controller.signal);
    return () => {
      controller.abort();
    };
  }, [fetchAll]);

  // Auto-refresh weather panels when enrichment.weather_sync completes
  React.useEffect(() => {
    if (!weatherJob) return;
    const marker = `${weatherJob.id}:${weatherJob.status}:${weatherJob.finished_at ?? ""}`;
    if (
      prevJobMarkerRef.current !== null &&
      prevJobMarkerRef.current !== marker &&
      weatherJob.status === "succeeded"
    ) {
      void fetchAll();
    }
    prevJobMarkerRef.current = marker;
  }, [weatherJob, fetchAll]);

  const currentBundle = bundle.parcelId === parcel.id ? bundle : null;
  const activeLoading = isLoading || currentBundle === null;
  const errorMsg = currentBundle?.error ?? null;
  const requestId = currentBundle?.requestId ?? null;

  const weatherData = currentBundle?.weather?.data ?? null;

  return (
    <div className="space-y-3.5">
      {/* Header + Refresh weather action */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
            {tw("title")}
          </h3>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{tw("subtitle")}</p>
        </div>

        <Button
          variant="secondary"
          size="sm"
          disabled={!canTriggerAnalysis || isRefreshing}
          title={!canTriggerAnalysis ? tw("refreshTooltipDisabled") : undefined}
          onClick={() => void triggerRefresh(["open_meteo"], true)}
          className="shrink-0"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 text-(--lg-pine) ${isRefreshing ? "animate-spin" : ""}`}
            strokeWidth={1.75}
            aria-hidden="true"
          />
          {isRefreshing ? tw("refreshingButton") : tw("refreshButton")}
        </Button>
      </div>

      {refreshError ? <InlineAlert variant="error">{refreshError}</InlineAlert> : null}

      {/* Weather Origin & DEM Elevation Summary */}
      {currentBundle?.weather ? (
        <section className="overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)">
          <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              {weatherJob ? <AsyncJobPill status={weatherJob.status} /> : null}
              <EpistemicBadge badge={currentBundle.weather.provenance.epistemic_badge} />
            </div>
            {weatherData?.elevation_m !== null && weatherData?.elevation_m !== undefined ? (
              <span className="tabular-data text-[11px] text-(--lg-ink-secondary)">
                {tw("elevationLabel")}: {formatLength(weatherData.elevation_m, preferredUnits)}
              </span>
            ) : null}
          </div>

          {weatherData ? (
            <div className="grid grid-cols-3 gap-2 border-t border-(--lg-border) px-3.5 py-2.5 text-xs">
              <div>
                <div className="text-[11px] text-(--lg-ink-muted)">{tw("forecastDaysLabel")}</div>
                <div className="tabular-data font-semibold text-(--lg-ink-primary)">
                  {(weatherData.forecast_days ?? []).length}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-(--lg-ink-muted)">{tw("reanalysisDaysLabel")}</div>
                <div className="tabular-data font-semibold text-(--lg-ink-primary)">
                  {(weatherData.reanalysis_days ?? []).length}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-(--lg-ink-muted)">{tw("observedDaysLabel")}</div>
                <div className="tabular-data font-semibold text-(--lg-ink-primary)">
                  {(weatherData.observed_days ?? []).length}
                </div>
              </div>
            </div>
          ) : null}

          <ProvenanceStrip provenance={normalizeProvenance(currentBundle.weather.provenance)} />
        </section>
      ) : null}

      <SprayWindowTimeline
        response={currentBundle?.spray ?? null}
        isLoading={activeLoading}
        error={errorMsg}
        requestId={requestId}
        preferredUnits={preferredUnits}
        onRetry={() => void fetchAll()}
      />

      <WaterBalancePanel
        response={currentBundle?.waterBalance ?? null}
        isLoading={activeLoading}
        error={errorMsg}
        requestId={requestId}
        preferredUnits={preferredUnits}
        onJumpToSeasons={onJumpToSeasons}
        onRetry={() => void fetchAll()}
      />

      <ParcelCalibrationCard
        parcelId={parcel.id}
        activeYearSeason={activeYearSeason}
        preferredUnits={preferredUnits}
        canWriteOperations={effectiveCanWriteOperations}
        onCalibrationChanged={() => void fetchAll()}
      />

      <GddPhenologyCard
        response={currentBundle?.gdd ?? null}
        isLoading={activeLoading}
        error={errorMsg}
        requestId={requestId}
        preferredUnits={preferredUnits}
        onJumpToSeasons={onJumpToSeasons}
        onRetry={() => void fetchAll()}
      />

      <DiseaseScreeningCard
        response={currentBundle?.disease ?? null}
        isLoading={activeLoading}
        error={errorMsg}
        requestId={requestId}
        preferredUnits={preferredUnits}
        onRetry={() => void fetchAll()}
      />
    </div>
  );
}
