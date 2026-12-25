// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import {
  CheckCircle2,
  CloudRain,
  Layers,
  RefreshCw,
  RotateCcw,
  Satellite,
  Sprout,
} from "lucide-react";
import { useTranslations } from "next-intl";
import type { JobResponse, ParcelSummary, SeasonSummary } from "@/lib/api/client";
import { useParcelJobs } from "@/lib/jobs/use-parcel-jobs";
import { formatUtcTimestamp } from "@/lib/utils";
import { AsyncJobPill } from "@/components/epistemic/AsyncJobPill";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { Button } from "@/components/ui/button";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Skeleton } from "@/components/ui/skeleton";

export interface ParcelEnrichmentPanelProps {
  parcel: ParcelSummary;
  activeYearSeason: SeasonSummary | null;
  canTriggerAnalysis: boolean;
}

interface PipelineDefinition {
  jobType: "enrichment.weather_sync" | "enrichment.soil_baseline" | "enrichment.satellite_discovery";
  titleKey: "pipelineWeather" | "pipelineSoil" | "pipelineSatellite";
  providerKey: "providerOpenMeteo" | "providerSoilgrids" | "providerPlanetaryComputer";
  readyKey: "statusWeatherReady" | "statusSoilReady" | "statusSatelliteReady";
  icon: "weather" | "soil" | "satellite";
}

const PIPELINES: readonly PipelineDefinition[] = [
  {
    jobType: "enrichment.weather_sync",
    titleKey: "pipelineWeather",
    providerKey: "providerOpenMeteo",
    readyKey: "statusWeatherReady",
    icon: "weather",
  },
  {
    jobType: "enrichment.soil_baseline",
    titleKey: "pipelineSoil",
    providerKey: "providerSoilgrids",
    readyKey: "statusSoilReady",
    icon: "soil",
  },
  {
    jobType: "enrichment.satellite_discovery",
    titleKey: "pipelineSatellite",
    providerKey: "providerPlanetaryComputer",
    readyKey: "statusSatelliteReady",
    icon: "satellite",
  },
];

function PipelineIcon({ kind }: { kind: PipelineDefinition["icon"] }) {
  if (kind === "weather") {
    return <CloudRain className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />;
  }
  if (kind === "soil") {
    return <Layers className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />;
  }
  return <Satellite className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />;
}

export function ParcelEnrichmentPanel({
  parcel,
  activeYearSeason,
  canTriggerAnalysis,
}: ParcelEnrichmentPanelProps) {
  const te = useTranslations("enrichment");
  const tp = useTranslations("parcels");
  const tj = useTranslations("jobs");

  const {
    latestByType,
    isLoading,
    error,
    refreshError,
    quotaWarning,
    isRefreshing,
    retryingJobId,
    triggerRefresh,
    retryJob,
  } = useParcelJobs(parcel.id, {
    loadErrorFallback: te("loadErrorFallback"),
    refreshErrorFallback: te("refreshErrorFallback"),
    retryErrorFallback: te("retryErrorFallback"),
  });

  const hasCropAndSowing = Boolean(
    activeYearSeason && activeYearSeason.crop_preset_id && activeYearSeason.sowing_date,
  );

  function describeJob(def: PipelineDefinition, job: JobResponse | undefined): string {
    if (!job) return te("statusNotQueued");
    if (job.status === "queued") return te("statusQueued");
    if (job.status === "running") return te("statusRunning");
    if (job.status === "succeeded") {
      if (
        def.jobType === "enrichment.weather_sync" &&
        job.result &&
        typeof job.result === "object"
      ) {
        const res = job.result as Record<string, unknown>;
        const dailyCount =
          typeof res.daily_records_upserted === "number" ? res.daily_records_upserted : null;
        const hourlyCount =
          typeof res.hourly_records_upserted === "number" ? res.hourly_records_upserted : 0;
        const wbDays =
          typeof res.water_balance_days === "number" ? res.water_balance_days : 0;
        if (res.is_stale_cache === true && dailyCount !== null) {
          return te("statusWeatherSyncedStale", { daily: dailyCount });
        }
        if (dailyCount !== null) {
          return te("statusWeatherSynced", {
            daily: dailyCount,
            hourly: hourlyCount,
            wbDays,
          });
        }
      }
      if (
        def.jobType === "enrichment.soil_baseline" &&
        job.result &&
        typeof job.result === "object"
      ) {
        const res = job.result as Record<string, unknown>;
        const availCount =
          typeof res.available_rows === "number" ? res.available_rows : null;
        const maskedCount =
          typeof res.unavailable_masked_rows === "number" ? res.unavailable_masked_rows : 0;
        if (res.is_stale_cache === true && availCount !== null) {
          return te("statusSoilSyncedStale", { available: availCount });
        }
        if (availCount !== null) {
          return te("statusSoilSynced", {
            available: availCount,
            masked: maskedCount,
          });
        }
      }
      if (
        def.jobType === "enrichment.satellite_discovery" &&
        job.result &&
        typeof job.result === "object"
      ) {
        const res = job.result as Record<string, unknown>;
        const discovered =
          typeof res.scenes_discovered === "number" ? res.scenes_discovered : null;
        const ready = typeof res.scenes_ready === "number" ? res.scenes_ready : 0;
        const cloudy =
          typeof res.scenes_unavailable_cloudy === "number"
            ? res.scenes_unavailable_cloudy
            : 0;
        if (res.storage_quota_reached === true && discovered !== null) {
          return te("statusSatelliteSyncedQuota", { discovered, ready });
        }
        if (discovered !== null) {
          return te("statusSatelliteSynced", { discovered, ready, cloudy });
        }
      }
      return te(def.readyKey);
    }
    const code = job.error_code ?? "unknown";
    if (code === "provider_unavailable" || code === "provider_rate_limited") {
      return te("statusProviderUnavailable", { code });
    }
    if (code === "resource_archived") {
      return te("statusResourceArchived");
    }
    return te("statusGenericError", { code });
  }

  return (
    <div className="space-y-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
            {te("title")}
          </h3>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{te("subtitle")}</p>
        </div>

        <Button
          variant="secondary"
          size="sm"
          disabled={!canTriggerAnalysis || isRefreshing}
          title={!canTriggerAnalysis ? te("refreshTooltipDisabled") : undefined}
          onClick={() => void triggerRefresh(undefined, true)}
          className="shrink-0"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 text-(--lg-pine) ${isRefreshing ? "animate-spin" : ""}`}
            strokeWidth={1.75}
            aria-hidden="true"
          />
          {isRefreshing ? te("refreshingButton") : te("refreshButton")}
        </Button>
      </div>

      {quotaWarning ? (
        <InlineAlert variant="warning" title={te("quotaWarningTitle")}>
          {te("quotaWarningBody")}
        </InlineAlert>
      ) : null}

      {refreshError ? <InlineAlert variant="error">{refreshError}</InlineAlert> : null}
      {error ? <InlineAlert variant="error">{error}</InlineAlert> : null}

      {isLoading ? (
        <div className="space-y-2.5" aria-busy="true">
          <Skeleton className="h-20 w-full rounded-[12px]" />
          <Skeleton className="h-20 w-full rounded-[12px]" />
          <Skeleton className="h-20 w-full rounded-[12px]" />
        </div>
      ) : (
        <div className="space-y-2.5">
          {PIPELINES.map((def) => {
            const job = latestByType[def.jobType];
            const canRetry =
              canTriggerAnalysis &&
              job !== undefined &&
              (job.status === "failed" || job.status === "dead_letter");
            const isRetryingThis = job !== undefined && retryingJobId === job.id;
            const timestamp = job?.finished_at ?? job?.started_at ?? job?.created_at ?? null;

            return (
              <div
                key={def.jobType}
                data-testid={`enrichment-row-${def.jobType}`}
                className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3.5 text-xs"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 font-semibold text-(--lg-ink-primary)">
                      <PipelineIcon kind={def.icon} />
                      <span>{te(def.titleKey)}</span>
                    </div>
                    <div className="mt-0.5 text-[11px] text-(--lg-ink-muted)">
                      {te(def.providerKey)}
                    </div>
                  </div>

                  {job ? (
                    <AsyncJobPill status={job.status} />
                  ) : (
                    <span className="inline-flex items-center rounded-full border border-(--lg-border) bg-(--lg-surface-muted) px-2.5 py-0.5 text-[11px] font-medium text-(--lg-ink-secondary)">
                      {tj("neverRun")}
                    </span>
                  )}
                </div>

                <p className="mt-2 leading-relaxed text-(--lg-ink-secondary)">
                  {describeJob(def, job)}
                </p>

                <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-(--lg-border) pt-2">
                  <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                    {timestamp
                      ? `${te("lastUpdatedLabel")}: ${formatUtcTimestamp(timestamp)}`
                      : "—"}
                  </span>

                  {canRetry && job ? (
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={isRetryingThis}
                      onClick={() => void retryJob(job.id)}
                      className="h-7 px-2.5 text-[11px]"
                    >
                      <RotateCcw className="h-3 w-3 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                      {isRetryingThis ? te("retryingButton") : te("retryButton")}
                    </Button>
                  ) : null}
                </div>
              </div>
            );
          })}
        </div>
      )}

      <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3.5 text-xs">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 font-semibold text-(--lg-ink-primary)">
            <CheckCircle2 className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            PostGIS Geometry
          </span>
          <EpistemicBadge badge="ESTIMATED" />
        </div>
        <p className="mt-1.5 leading-relaxed text-(--lg-ink-secondary)">
          {tp("readinessGeometryReady")}
        </p>
      </div>

      <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3.5 text-xs">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 font-semibold text-(--lg-ink-primary)">
            <Sprout className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            FAO-56 Water Balance & GDD
          </span>
          <EpistemicBadge
            badge={hasCropAndSowing ? "ESTIMATED" : "INSUFFICIENT_INPUTS"}
          />
        </div>
        <p className="mt-1.5 leading-relaxed text-(--lg-ink-secondary)">
          {hasCropAndSowing && activeYearSeason
            ? tp("readinessSeasonReady", { crop: activeYearSeason.crop_name })
            : activeYearSeason
              ? tp("readinessSeasonNeedDate", { crop: activeYearSeason.crop_name })
              : tp("readinessSeasonMissing")}
        </p>
      </div>
    </div>
  );
}
