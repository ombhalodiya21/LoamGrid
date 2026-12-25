// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { CloudOff, Download, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ErrorEnvelope,
  type ParcelSummary,
  type RasterDeliveryDescriptor,
  type SatelliteSceneDetailResponse,
  type SatelliteSceneItem,
  type SatelliteSceneListResponse,
  type SpectralAnomaliesResponse,
  type SpectralIndexCode,
  type SpectralTimeseriesResponse,
} from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import { useParcelJobs } from "@/lib/jobs/use-parcel-jobs";
import { AsyncJobPill } from "@/components/epistemic/AsyncJobPill";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Button } from "@/components/ui/button";
import { InlineAlert } from "@/components/ui/inline-alert";
import { SatelliteAlertsCard } from "./SatelliteAlertsCard";
import { SceneTimelineStrip } from "./SceneTimelineStrip";
import { SpectralTrendChart } from "./SpectralTrendChart";

export interface ParcelSatelliteTabProps {
  parcel: ParcelSummary;
  canTriggerAnalysis: boolean;
  selectedSceneId: string | null;
  activeIndex: SpectralIndexCode;
  onSelectScene: (sceneId: string) => void;
  onChangeIndex: (indexCode: SpectralIndexCode) => void;
  selectedSceneDetail?: SatelliteSceneDetailResponse | null;
  scenesExternal?: SatelliteSceneListResponse | null;
  onScenesLoaded?: (items: SatelliteSceneItem[]) => void;
}

interface SatelliteTabBundle {
  parcelId: string | null;
  scenes: SatelliteSceneListResponse | null;
  timeseries: SpectralTimeseriesResponse | null;
  anomalies: SpectralAnomaliesResponse | null;
  detail: SatelliteSceneDetailResponse | null;
  error: string | null;
  requestId: string | null;
  providerUnavailable: boolean;
}

export function ParcelSatelliteTab({
  parcel,
  canTriggerAnalysis,
  selectedSceneId,
  activeIndex,
  onSelectScene,
  onChangeIndex,
  selectedSceneDetail,
  onScenesLoaded,
}: ParcelSatelliteTabProps) {
  const ts = useTranslations("satellite");
  const te = useTranslations("enrichment");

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

  const satJob = latestByType["enrichment.satellite_discovery"];
  const prevJobMarkerRef = React.useRef<string | null>(null);

  const [bundle, setBundle] = React.useState<SatelliteTabBundle>({
    parcelId: null,
    scenes: null,
    timeseries: null,
    anomalies: null,
    detail: null,
    error: null,
    requestId: null,
    providerUnavailable: false,
  });
  const [isLoading, setIsLoading] = React.useState(true);
  const seqRef = React.useRef(0);

  const fetchAll = React.useCallback(
    async (signal?: AbortSignal) => {
      const seq = ++seqRef.current;
      setIsLoading(true);
      try {
        const [scenesRes, tsRes, anomRes] = await Promise.all([
          apiClient.GET("/api/v1/parcels/{parcel_id}/satellite/scenes", {
            params: { path: { parcel_id: parcel.id }, query: { limit: 30, offset: 0 } },
            signal,
          }),
          apiClient.GET("/api/v1/parcels/{parcel_id}/satellite/timeseries", {
            params: {
              path: { parcel_id: parcel.id },
              query: { index_code: activeIndex, days: 120 },
            },
            signal,
          }),
          apiClient.GET("/api/v1/parcels/{parcel_id}/satellite/anomalies", {
            params: { path: { parcel_id: parcel.id } },
            signal,
          }),
        ]);

        if (signal?.aborted || seq !== seqRef.current) return;

        const firstErr = scenesRes.error ?? tsRes.error ?? anomRes.error ?? null;
        const errEnvelope = firstErr as Partial<ErrorEnvelope> | null;
        const httpStatus =
          scenesRes.response.status || tsRes.response.status || anomRes.response.status;

        const items = scenesRes.data?.data.items ?? [];
        if (scenesRes.data) {
          onScenesLoaded?.(items);
        }
        const resolvedSceneId =
          selectedSceneId && items.some((s) => s.id === selectedSceneId)
            ? selectedSceneId
            : (items.find((s) => s.status === "ready")?.id ?? items[0]?.id ?? null);

        if (resolvedSceneId && resolvedSceneId !== selectedSceneId) {
          onSelectScene(resolvedSceneId);
        }

        let detailData: SatelliteSceneDetailResponse | null = null;
        if (resolvedSceneId && !selectedSceneDetail) {
          const detailRes = await apiClient.GET(
            "/api/v1/parcels/{parcel_id}/satellite/scenes/{scene_id}",
            {
              params: {
                path: { parcel_id: parcel.id, scene_id: resolvedSceneId },
              },
              signal,
            },
          );
          if (!signal?.aborted && detailRes.data) {
            detailData = detailRes.data;
          }
        }

        setBundle({
          parcelId: parcel.id,
          scenes: scenesRes.data ?? null,
          timeseries: tsRes.data ?? null,
          anomalies: anomRes.data ?? null,
          detail: selectedSceneDetail ?? detailData,
          error: firstErr ? extractErrorMessage(firstErr, ts("loadErrorFallback")) : null,
          requestId: errEnvelope?.error?.request_id ?? null,
          providerUnavailable: httpStatus === 503,
        });
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (signal?.aborted || seq !== seqRef.current) return;
        setBundle((prev) => ({
          ...prev,
          parcelId: parcel.id,
          error: extractErrorMessage(err, ts("loadErrorFallback")),
          providerUnavailable: false,
        }));
      } finally {
        if (!signal?.aborted && seq === seqRef.current) {
          setIsLoading(false);
        }
      }
    },
    [parcel.id, activeIndex, selectedSceneId, selectedSceneDetail, onSelectScene, onScenesLoaded, ts],
  );

  React.useEffect(() => {
    const controller = new AbortController();
    void fetchAll(controller.signal);
    return () => {
      controller.abort();
    };
  }, [fetchAll]);

  // Auto-refresh satellite panels when enrichment.satellite_discovery completes
  React.useEffect(() => {
    if (!satJob) return;
    const marker = `${satJob.id}:${satJob.status}:${satJob.finished_at ?? ""}`;
    if (
      prevJobMarkerRef.current !== null &&
      prevJobMarkerRef.current !== marker &&
      satJob.status === "succeeded"
    ) {
      void fetchAll();
    }
    prevJobMarkerRef.current = marker;
  }, [satJob, fetchAll]);

  const currentBundle = bundle.parcelId === parcel.id ? bundle : null;
  const scenes = currentBundle?.scenes?.data.items ?? [];
  const selectedScene =
    scenes.find((s) => s.id === selectedSceneId) ?? scenes[0] ?? null;
  const effectiveDetail = selectedSceneDetail ?? currentBundle?.detail ?? null;
  const activeDelivery: RasterDeliveryDescriptor | null =
    effectiveDetail?.data.scene.id === selectedScene?.id
      ? (effectiveDetail?.data.delivery?.[activeIndex] ?? null)
      : null;

  const panelStatus: DataPanelStatus = isLoading || currentBundle === null
    ? "loading"
    : currentBundle.providerUnavailable
      ? "provider_unavailable"
      : currentBundle.error && scenes.length === 0
        ? "error"
        : scenes.length === 0
          ? "empty"
          : (currentBundle.scenes?.data.items ?? []).some((s) => s.is_stale_cache)
            ? "stale"
            : "ready";

  return (
    <div className="space-y-3.5">
      {/* Header + Refresh satellite */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
              {ts("title")}
            </h3>
            {satJob ? <AsyncJobPill status={satJob.status} /> : null}
          </div>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{ts("subtitle")}</p>
        </div>

        <Button
          variant="secondary"
          size="sm"
          disabled={!canTriggerAnalysis || isRefreshing}
          title={!canTriggerAnalysis ? ts("refreshTooltipDisabled") : undefined}
          onClick={() => void triggerRefresh(["planetary_computer"], true)}
          className="shrink-0"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 text-(--lg-pine) ${isRefreshing ? "animate-spin" : ""}`}
            strokeWidth={1.75}
            aria-hidden="true"
          />
          {isRefreshing ? ts("refreshingButton") : ts("refreshButton")}
        </Button>
      </div>

      {refreshError ? <InlineAlert variant="error">{refreshError}</InlineAlert> : null}

      <DataPanel
        status={panelStatus}
        emptyTitle={ts("emptyTitle")}
        emptyDescription={ts("emptyBody")}
        errorMessage={currentBundle?.error}
        requestId={currentBundle?.requestId}
        staleUpdatedAt={selectedScene?.retrieved_at ?? null}
        onRetry={() => void fetchAll()}
        onRefresh={canTriggerAnalysis ? () => void triggerRefresh(["planetary_computer"], true) : undefined}
      >
        <div className="space-y-3.5">
          {/* Timeline scrubber */}
          <SceneTimelineStrip
            scenes={scenes}
            selectedSceneId={selectedScene?.id ?? null}
            onSelectScene={onSelectScene}
            enableKeyboardShortcuts={false}
          />

          {/* Selected scene detail or UNAVAILABLE card */}
          {selectedScene ? (
            selectedScene.status === "ready" ? (
              <section className="overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)">
                <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <EpistemicBadge badge={selectedScene.epistemic_badge} />
                    <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                      {selectedScene.acquired_at.slice(0, 10)}
                    </span>
                    {selectedScene.processing_baseline ? (
                      <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                        PB {selectedScene.processing_baseline}
                      </span>
                    ) : null}
                  </div>

                  {activeDelivery?.cog_download_url ? (
                    <a
                      href={activeDelivery.cog_download_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 rounded-[6px] border border-(--lg-border) bg-(--lg-canvas) px-2 py-1 text-[11px] font-medium text-(--lg-ink-primary) hover:bg-(--lg-surface-muted)"
                    >
                      <Download className="h-3 w-3 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                      <span>{ts("downloadCogButton")}</span>
                    </a>
                  ) : null}
                </div>

                {/* Quality metrics bar */}
                <div className="grid grid-cols-2 gap-2 border-t border-(--lg-border) px-3.5 py-2 text-xs">
                  <div>
                    <div className="text-[11px] text-(--lg-ink-muted)">{ts("validPixelsLabel")}</div>
                    <div className="tabular-data font-semibold text-(--lg-ink-primary)">
                      {(selectedScene.valid_pixel_fraction * 100).toFixed(1)}% (
                      {selectedScene.valid_parcel_pixels}/{selectedScene.total_parcel_pixels})
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-(--lg-ink-muted)">{ts("cloudShadowLabel")}</div>
                    <div className="tabular-data font-semibold text-(--lg-ink-primary)">
                      {(selectedScene.cloud_shadow_fraction * 100).toFixed(1)}%
                    </div>
                  </div>
                </div>

                {/* 4 Spectral Index Stat Cards */}
                <div className="grid grid-cols-2 gap-2 border-t border-(--lg-border) p-3 text-xs">
                  {(["ndvi", "ndmi", "evi", "ndre"] as const).map((code) => {
                    const summary = (selectedScene.summaries ?? []).find((s) => s.index_code === code);
                    const isSelectedIdx = activeIndex === code;
                    const is20m = code === "ndmi" || code === "ndre";

                    return (
                      <button
                        key={code}
                        type="button"
                        onClick={() => onChangeIndex(code)}
                        data-testid={`index-card-${code}`}
                        className={`rounded-[8px] border p-2.5 text-left transition-colors duration-150 ${
                          isSelectedIdx
                            ? "border-(--lg-pine) bg-(--lg-pine-soft)"
                            : "border-(--lg-border) bg-(--lg-canvas) hover:border-(--lg-border-strong)"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-display font-semibold text-(--lg-ink-primary)">
                            {code.toUpperCase()}
                          </span>
                          <span
                            className={`tabular-data rounded-full border px-1.5 py-0.5 text-[10px] font-semibold ${
                              is20m
                                ? "border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) text-(--lg-badge-estimated-text)"
                                : "border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-muted)"
                            }`}
                          >
                            {is20m ? ts("native20mBadge") : ts("native10mBadge")}
                          </span>
                        </div>

                        <div className="tabular-data mt-1.5 text-base font-semibold text-(--lg-ink-primary)">
                          {summary?.mean_value !== null && summary?.mean_value !== undefined
                            ? summary.mean_value.toFixed(3)
                            : "—"}
                        </div>

                        <div className="tabular-data mt-1 text-[10px] text-(--lg-ink-secondary)">
                          {summary?.p10_value !== null &&
                          summary?.p10_value !== undefined &&
                          summary?.p90_value !== null &&
                          summary?.p90_value !== undefined
                            ? `${ts("spreadLabel")}: ${summary.p10_value.toFixed(2)}..${summary.p90_value.toFixed(2)}`
                            : "—"}
                        </div>

                        {summary ? (
                          <div className="tabular-data mt-0.5 text-[10px] text-(--lg-ink-muted)">
                            {summary.resampling_method}
                          </div>
                        ) : null}
                      </button>
                    );
                  })}
                </div>

                {currentBundle?.scenes ? (
                  <ProvenanceStrip
                    provenance={normalizeProvenance(currentBundle.scenes.provenance)}
                  />
                ) : null}
              </section>
            ) : (
              <section
                data-testid="scene-unavailable-card"
                className="overflow-hidden rounded-[12px] border border-(--lg-badge-insufficient-border) bg-(--lg-badge-insufficient-bg) text-xs text-(--lg-badge-insufficient-text)"
              >
                <div className="p-3.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 font-semibold">
                      <CloudOff className="h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                      <span>
                        {selectedScene.status === "unavailable_cloudy"
                          ? ts("unavailableBannerTitle")
                          : ts("failedBannerTitle")}
                      </span>
                    </div>
                    <EpistemicBadge badge="UNAVAILABLE" />
                  </div>

                  <p className="mt-2 leading-relaxed">
                    {ts("unavailableBannerBody", {
                      cloudPct: Math.round(selectedScene.cloud_shadow_fraction * 100),
                      validPct: Math.round(selectedScene.valid_pixel_fraction * 100),
                      minPct: Math.round(selectedScene.min_valid_fraction_threshold * 100),
                    })}
                  </p>
                  <div className="tabular-data mt-2 text-[11px]">
                    {selectedScene.stac_item_id}
                  </div>
                </div>
                {currentBundle?.scenes ? (
                  <ProvenanceStrip
                    provenance={normalizeProvenance(currentBundle.scenes.provenance)}
                  />
                ) : null}
              </section>
            )
          ) : null}

          {/* Trend Chart (connectNulls: false) */}
          <SpectralTrendChart
            timeseries={currentBundle?.timeseries ?? null}
            indexCode={activeIndex}
          />

          {/* Evidence-Linked Anomaly Alerts */}
          <SatelliteAlertsCard
            anomalies={currentBundle?.anomalies ?? null}
            onInspectPass={(sid, idxCode) => {
              onChangeIndex(idxCode);
              onSelectScene(sid);
            }}
          />
        </div>
      </DataPanel>
    </div>
  );
}
