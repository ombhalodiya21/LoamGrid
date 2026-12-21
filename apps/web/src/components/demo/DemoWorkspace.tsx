// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  Compass,
  Droplets,
  FlaskConical,
  Lock,
  Satellite,
  Sprout,
} from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  withColdWakeIndicator,
  type DemoParcel,
  type DemoWorkspaceResponse,
  type ErrorEnvelope,
} from "@/lib/api/client";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import {
  LOAMGRID_AXIS_THEME,
  type LoamGridChartOption,
  measuredLineSeries,
  modeledLineSeries,
} from "@/lib/charts/loamgrid-echarts-theme";
import { formatUtcTimestamp } from "@/lib/utils";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { LoamGridChart } from "@/components/charts/LoamGridChart";
import { ColdWakeBanner } from "@/components/epistemic/ColdWakeBanner";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { useMethodology } from "@/components/methodology/MethodologyDrawer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ParcelListRowPreview } from "@/components/workspace/ParcelListRowPreview";

interface DemoFetchState {
  status: DataPanelStatus;
  isWaking: boolean;
  workspace: DemoWorkspaceResponse | null;
  error: string | null;
  requestId: string | null;
}

function ParcelBoundaryPreview({ parcel }: { parcel: DemoParcel }) {
  const t = useTranslations("demo");
  const polygonPoints = parcel.geometry.svg_preview_points
    .map((pt) => `${pt.x},${pt.y}`)
    .join(" ");

  return (
    <Card>
      <CardHeader>
        <div className="flex min-w-0 items-center gap-2">
          <Compass
            className="h-4 w-4 shrink-0 text-[var(--lg-pine)]"
            strokeWidth={1.75}
            aria-hidden="true"
          />
          <CardTitle>{t("boundaryCardTitle")}</CardTitle>
        </div>
        <span className="tabular-data text-xs text-[var(--lg-ink-muted)]">{parcel.code}</span>
      </CardHeader>
      <CardContent className="grid grid-cols-1 gap-4 sm:grid-cols-12 sm:items-center">
        <div className="flex items-center justify-center rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-3 sm:col-span-5">
          <svg
            viewBox="0 0 212 160"
            className="h-36 w-full max-w-[220px]"
            role="img"
            aria-label={t("boundarySchematicAria", { name: parcel.name })}
          >
            <rect
              x="1"
              y="1"
              width="210"
              height="158"
              rx="8"
              fill="#F7F8F5"
              stroke="#E2E5DD"
              strokeWidth="1"
            />
            <line x1="0" y1="53" x2="212" y2="53" stroke="#E2E5DD" strokeWidth="1" />
            <line x1="0" y1="106" x2="212" y2="106" stroke="#E2E5DD" strokeWidth="1" />
            <line x1="70" y1="0" x2="70" y2="160" stroke="#E2E5DD" strokeWidth="1" />
            <line x1="142" y1="0" x2="142" y2="160" stroke="#E2E5DD" strokeWidth="1" />
            <polygon
              points={polygonPoints}
              fill={parcel.crop_color_hex}
              fillOpacity="0.22"
              stroke="#1DB954"
              strokeWidth="2.5"
              strokeLinejoin="round"
            />
            <polygon
              points={polygonPoints}
              fill="none"
              stroke="#FFFFFF"
              strokeWidth="1"
              strokeLinejoin="round"
            />
            <circle cx="106" cy="80" r="3" fill="#155734" />
          </svg>
        </div>

        <dl className="grid grid-cols-2 gap-3 text-xs sm:col-span-7">
          <div>
            <dt className="text-[var(--lg-ink-muted)]">{t("areaLabel")}</dt>
            <dd className="tabular-data mt-0.5 text-sm font-semibold text-[var(--lg-ink-primary)]">
              {parcel.area_ha.toFixed(2)} ha
            </dd>
          </div>
          <div>
            <dt className="text-[var(--lg-ink-muted)]">{t("perimeterLabel")}</dt>
            <dd className="tabular-data mt-0.5 text-sm font-semibold text-[var(--lg-ink-primary)]">
              {parcel.perimeter_m.toFixed(0)} m
            </dd>
          </div>
          <div>
            <dt className="text-[var(--lg-ink-muted)]">{t("cropLabel")}</dt>
            <dd className="mt-0.5 flex items-center gap-1.5 font-medium text-[var(--lg-ink-primary)]">
              <span
                aria-hidden="true"
                style={{ backgroundColor: parcel.crop_color_hex }}
                className="h-2.5 w-2.5 shrink-0 rounded-[3px] border border-[rgba(20,28,22,0.25)]"
              />
              <span>{parcel.crop_name}</span>
            </dd>
          </div>
          <div>
            <dt className="text-[var(--lg-ink-muted)]">{t("prevCropLabel")}</dt>
            <dd className="mt-0.5 font-medium text-[var(--lg-ink-secondary)]">
              {parcel.previous_crop}
            </dd>
          </div>
          <div className="col-span-2">
            <dt className="text-[var(--lg-ink-muted)]">{t("centroidLabel")}</dt>
            <dd className="tabular-data mt-0.5 text-xs text-[var(--lg-ink-primary)]">
              {parcel.centroid.lat.toFixed(4)}° N, {parcel.centroid.lon.toFixed(4)}° E
            </dd>
          </div>
        </dl>
      </CardContent>
    </Card>
  );
}

export function DemoWorkspace() {
  const t = useTranslations("demo");
  const tc = useTranslations("common");
  const { openMethodology } = useMethodology();

  const [fetchState, setFetchState] = React.useState<DemoFetchState>({
    status: "loading",
    isWaking: false,
    workspace: null,
    error: null,
    requestId: null,
  });
  const [selectedParcelId, setSelectedParcelId] = React.useState<string>("demo-north-block");
  const abortRef = React.useRef<AbortController | null>(null);
  const fallbackError = t("demoLoadErrorFallback");

  const startFetch = React.useCallback(
    (controller: AbortController) => {
      void withColdWakeIndicator(
        () => apiClient.GET("/api/v1/demo/workspace", { signal: controller.signal }),
        {
          coldWakeDelayMs: 3000,
          onColdWake: (waking) => {
            if (!controller.signal.aborted) {
              setFetchState((prev) => ({ ...prev, isWaking: waking }));
            }
          },
          signal: controller.signal,
        },
      )
        .then((res) => {
          if (controller.signal.aborted) return;
          if (res.data) {
            setFetchState({
              status: "ready",
              isWaking: false,
              workspace: res.data,
              error: null,
              requestId: res.data.request_id,
            });
            return;
          }
          const errObj = res.error as Partial<ErrorEnvelope> | undefined;
          setFetchState({
            status: res.response.status === 503 ? "provider_unavailable" : "error",
            isWaking: false,
            workspace: null,
            error: extractErrorMessage(res.error, fallbackError),
            requestId: errObj?.error?.request_id ?? null,
          });
        })
        .catch((err) => {
          if (controller.signal.aborted) return;
          setFetchState({
            status: "provider_unavailable",
            isWaking: false,
            workspace: null,
            error: extractErrorMessage(err, fallbackError),
            requestId: null,
          });
        });
    },
    [fallbackError],
  );

  const loadDemo = React.useCallback(() => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setFetchState((prev) => ({ ...prev, status: "loading", isWaking: false, error: null }));
    startFetch(controller);
  }, [startFetch]);

  React.useEffect(() => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    startFetch(controller);
    return () => {
      controller.abort();
    };
  }, [startFetch]);

  const parcels = fetchState.workspace?.parcels ?? [];
  const activeParcel =
    parcels.find((p) => p.parcel_id === selectedParcelId) ?? parcels[0] ?? null;

  const chartOption = React.useMemo<LoamGridChartOption>(() => {
    if (!activeParcel) return {};
    return {
      xAxis: {
        type: "category",
        data: activeParcel.soil_moisture_comparison.dates,
        ...LOAMGRID_AXIS_THEME,
      },
      yAxis: {
        type: "value",
        name: t("chartYAxisLabel"),
        min: 18,
        max: 32,
        nameTextStyle: {
          color: "#4A554E",
          fontFamily: '"JetBrains Mono", ui-monospace, monospace',
          fontSize: 11,
        },
        ...LOAMGRID_AXIS_THEME,
      },
      series: [
        modeledLineSeries({
          name: t("chartSeriesModeled"),
          data: activeParcel.soil_moisture_comparison.modeled_vwc_pct,
        }),
        measuredLineSeries({
          name: t("chartSeriesMeasured"),
          data: activeParcel.soil_moisture_comparison.measured_vwc_pct,
        }),
      ],
    };
  }, [activeParcel, t]);

  return (
    <div className="min-h-screen bg-[var(--lg-canvas)] text-[var(--lg-ink-primary)]">
      {/* Calm Sage Read-Only Banner */}
      <div className="border-b border-[var(--lg-border)] bg-[var(--lg-pine-soft)] px-4 py-2.5 text-xs text-[var(--lg-pine)] sm:px-6">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 space-y-0.5">
            <div className="font-semibold">{t("bannerTitle")}</div>
            <p className="text-[var(--lg-ink-secondary)]">{t("bannerBody")}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/"
              className="inline-flex h-8 items-center gap-1.5 rounded-[8px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-3 text-xs font-medium text-[var(--lg-ink-primary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)]"
            >
              <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              {t("bannerBackCta")}
            </Link>
            <Link
              href="/signup"
              className="inline-flex h-8 items-center rounded-[8px] bg-[var(--lg-pine)] px-3.5 text-xs font-medium text-[var(--lg-ink-inverse)] transition-colors duration-150 hover:bg-[var(--lg-pine-hover)]"
            >
              {t("bannerCreateCta")}
            </Link>
          </div>
        </div>
      </div>

      {/* Header */}
      <header className="border-b border-[var(--lg-border)] bg-[var(--lg-surface)] px-4 py-3 sm:px-6">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3">
          <LoamGridWordmark
            markSize={28}
            subtitle={fetchState.workspace?.farm_name ?? t("defaultFarmName")}
          />
          <div className="flex flex-wrap items-center gap-2">
            {fetchState.workspace ? (
              <span className="tabular-data text-xs text-[var(--lg-ink-muted)]">
                {fetchState.workspace.region_label}
              </span>
            ) : null}
            <Button variant="secondary" size="sm" onClick={() => openMethodology()}>
              <BookOpen className="h-3.5 w-3.5 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
              {tc("methodology")}
              <kbd className="tabular-data rounded border border-[var(--lg-border)] bg-[var(--lg-surface-muted)] px-1 py-0.5 text-[10px] text-[var(--lg-ink-muted)]">
                {tc("shortcutM")}
              </kbd>
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-5 px-4 py-6 sm:px-6">
        <ColdWakeBanner visible={fetchState.isWaking} />

        <DataPanel
          status={fetchState.status}
          errorMessage={fetchState.error}
          requestId={fetchState.requestId}
          onRetry={loadDemo}
          loadingSkeletonCount={4}
        >
          {fetchState.workspace && activeParcel ? (
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
              {/* Left Parcel Switcher */}
              <aside className="min-w-0 space-y-4 lg:col-span-4">
                <Card>
                  <CardHeader>
                    <CardTitle>{t("parcelListHeading")}</CardTitle>
                    <Badge variant="neutral">
                      <span className="tabular-data">
                        {t("parcelCountLabel", { count: parcels.length })}
                      </span>
                    </Badge>
                  </CardHeader>
                  <CardContent className="p-0">
                    <div className="overflow-hidden rounded-b-[12px]">
                      {parcels.map((parcel) => (
                        <ParcelListRowPreview
                          key={parcel.parcel_id}
                          name={parcel.name}
                          areaHa={parcel.area_ha}
                          cropName={parcel.crop_name}
                          growthStage={parcel.growth_stage}
                          previousCrop={parcel.previous_crop}
                          cropColorHex={parcel.crop_color_hex}
                          statusTone={parcel.status_tone}
                          selected={parcel.parcel_id === activeParcel.parcel_id}
                          onClick={() => setSelectedParcelId(parcel.parcel_id)}
                        />
                      ))}
                    </div>
                  </CardContent>
                </Card>

                <InlineAlert variant="info" title={t("bannerTitle")}>
                  {t("readOnlyNote")}
                </InlineAlert>
              </aside>

              {/* Main Analytical Inspector */}
              <section className="min-w-0 space-y-5 lg:col-span-8">
                <ParcelBoundaryPreview parcel={activeParcel} />

                <Tabs defaultValue="overview" className="min-w-0">
                  <TabsList className="flex w-full flex-wrap justify-start">
                    <TabsTrigger value="overview">{t("tabOverview")}</TabsTrigger>
                    <TabsTrigger value="satellite">{t("tabSatellite")}</TabsTrigger>
                    <TabsTrigger value="weather">{t("tabWeather")}</TabsTrigger>
                    <TabsTrigger value="soil">{t("tabSoil")}</TabsTrigger>
                    <TabsTrigger value="scouting">{t("tabScouting")}</TabsTrigger>
                  </TabsList>

                  {/* Tab 1: Overview & Advisories */}
                  <TabsContent value="overview" className="space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2 className="font-[family-name:var(--font-display)] text-base font-semibold text-[var(--lg-ink-primary)]">
                        {t("advisoriesHeading")}
                      </h2>
                      <EpistemicBadge badge="PROVISIONAL" />
                    </div>

                    <div className="space-y-3">
                      {activeParcel.advisories.map((entry) => (
                        <Card key={entry.data.advisory_id} className="overflow-hidden">
                          <CardHeader>
                            <div className="flex min-w-0 items-center gap-2">
                              <AlertTriangle
                                className="h-4 w-4 shrink-0 text-[var(--lg-badge-provisional-text)]"
                                strokeWidth={1.75}
                                aria-hidden="true"
                              />
                              <CardTitle>{entry.data.title}</CardTitle>
                            </div>
                            {entry.data.linked_metric_delta ? (
                              <Badge variant="neutral">
                                <span className="tabular-data">{entry.data.linked_metric_delta}</span>
                              </Badge>
                            ) : null}
                          </CardHeader>
                          <CardContent className="space-y-3 text-sm">
                            <p className="leading-relaxed text-[var(--lg-ink-secondary)]">
                              {entry.data.summary}
                            </p>
                            <div className="rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-3 text-xs">
                              <div className="font-semibold text-[var(--lg-ink-primary)]">
                                {t("thresholdsHeading")}
                              </div>
                              <ul className="tabular-data mt-1 list-disc space-y-0.5 pl-4 text-[var(--lg-ink-secondary)]">
                                {entry.data.thresholds.map((th) => (
                                  <li key={th}>{th}</li>
                                ))}
                              </ul>
                              {entry.data.linked_scene_id ? (
                                <div className="tabular-data mt-2 break-all text-[11px] text-[var(--lg-ink-muted)]">
                                  {t("linkedSceneLabel")}: {entry.data.linked_scene_id}
                                </div>
                              ) : null}
                            </div>
                          </CardContent>
                          <ProvenanceStrip
                            provenance={entry.provenance as unknown as ProvenanceEnvelope}
                          />
                        </Card>
                      ))}
                    </div>

                    <Card>
                      <CardContent className="flex flex-wrap items-center justify-between gap-3 py-4">
                        <div className="flex min-w-0 items-center gap-2 text-xs text-[var(--lg-ink-secondary)]">
                          <Lock className="h-4 w-4 shrink-0 text-[var(--lg-ink-muted)]" strokeWidth={1.75} aria-hidden="true" />
                          <span>{t("readOnlyActionHint")}</span>
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                          <Button variant="secondary" size="sm" disabled>
                            {t("readOnlyLogVisit")}
                          </Button>
                          <Button variant="secondary" size="sm" disabled>
                            {t("readOnlyExportGeoJson")}
                          </Button>
                        </div>
                      </CardContent>
                    </Card>
                  </TabsContent>

                  {/* Tab 2: Satellite & Cloud */}
                  <TabsContent value="satellite" className="space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2 className="font-[family-name:var(--font-display)] text-base font-semibold text-[var(--lg-ink-primary)]">
                        {t("satelliteHeading")}
                      </h2>
                    </div>

                    <div className="space-y-3">
                      {activeParcel.satellite_passes.map((satPass) => (
                        <Card
                          key={`${satPass.data.scene_id}-${satPass.data.index_code}`}
                          className="overflow-hidden"
                        >
                          <CardHeader>
                            <div className="flex min-w-0 items-center gap-2">
                              <Satellite
                                className="h-4 w-4 shrink-0 text-[var(--lg-pine)]"
                                strokeWidth={1.75}
                                aria-hidden="true"
                              />
                              <CardTitle>{satPass.data.index_code}</CardTitle>
                            </div>
                            <span className="tabular-data text-xs text-[var(--lg-ink-muted)]">
                              {satPass.data.formula}
                            </span>
                          </CardHeader>
                          <CardContent className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                            <div>
                              <div className="text-[var(--lg-ink-muted)]">{t("meanLabel")}</div>
                              <div
                                className={
                                  satPass.data.status === "unavailable"
                                    ? "tabular-data mt-0.5 text-base font-semibold text-[var(--lg-badge-insufficient-text)]"
                                    : "tabular-data mt-0.5 text-base font-semibold text-[var(--lg-ink-primary)]"
                                }
                              >
                                {satPass.data.mean != null
                                  ? satPass.data.mean.toFixed(3)
                                  : t("unavailableValue")}
                              </div>
                            </div>
                            <div>
                              <div className="text-[var(--lg-ink-muted)]">{t("rangeP10P90")}</div>
                              <div className="tabular-data mt-0.5 text-sm font-medium text-[var(--lg-ink-primary)]">
                                {satPass.data.p10 != null && satPass.data.p90 != null
                                  ? `${satPass.data.p10.toFixed(3)} – ${satPass.data.p90.toFixed(3)}`
                                  : "—"}
                              </div>
                            </div>
                            <div>
                              <div className="text-[var(--lg-ink-muted)]">{t("cloudCoverLabel")}</div>
                              <div className="tabular-data mt-0.5 text-sm font-medium text-[var(--lg-ink-primary)]">
                                {satPass.data.cloud_cover_pct.toFixed(1)}%
                              </div>
                            </div>
                            <div>
                              <div className="text-[var(--lg-ink-muted)]">{t("validPixelsLabel")}</div>
                              <div className="tabular-data mt-0.5 text-sm font-medium text-[var(--lg-ink-primary)]">
                                {(satPass.data.valid_pixel_fraction * 100).toFixed(1)}%
                              </div>
                            </div>
                          </CardContent>
                          <ProvenanceStrip
                            provenance={satPass.provenance as unknown as ProvenanceEnvelope}
                          />
                        </Card>
                      ))}
                    </div>
                  </TabsContent>

                  {/* Tab 3: Weather & FAO-56 Water Balance */}
                  <TabsContent value="weather" className="space-y-4">
                    <Card className="overflow-hidden">
                      <CardHeader>
                        <div className="flex min-w-0 items-center gap-2">
                          <Droplets
                            className="h-4 w-4 shrink-0 text-[var(--lg-pine)]"
                            strokeWidth={1.75}
                            aria-hidden="true"
                          />
                          <CardTitle>{t("waterBalanceHeading")}</CardTitle>
                        </div>
                        <EpistemicBadge
                          badge={activeParcel.water_balance.provenance.epistemic_badge}
                        />
                      </CardHeader>
                      <CardContent className="space-y-3">
                        {activeParcel.water_balance.data.status === "insufficient_inputs" ? (
                          <InlineAlert variant="warning" title={t("insufficientTitle")}>
                            <p>{t("insufficientHint")}</p>
                            <p className="tabular-data mt-1 font-medium">
                              {t("insufficientReferenceLabel")}:{" "}
                              {activeParcel.water_balance.data.latest_et0_mm.toFixed(1)} mm/day ·{" "}
                              {t("insufficientMissingLabel")}:{" "}
                              {(activeParcel.water_balance.provenance.missing_inputs ?? []).join(", ")}
                            </p>
                          </InlineAlert>
                        ) : (
                          <div className="space-y-3">
                            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                              <div className="rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-3">
                                <div className="text-[11px] text-[var(--lg-ink-muted)]">
                                  {t("waterEt0Label")}
                                </div>
                                <div className="tabular-data mt-0.5 text-sm font-semibold">
                                  {activeParcel.water_balance.data.latest_et0_mm.toFixed(2)} mm
                                </div>
                              </div>
                              <div className="rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-3">
                                <div className="text-[11px] text-[var(--lg-ink-muted)]">
                                  {t("waterEtcLabel")}
                                </div>
                                <div className="tabular-data mt-0.5 text-sm font-semibold">
                                  {activeParcel.water_balance.data.latest_etc_mm?.toFixed(2) ?? "—"} mm
                                </div>
                              </div>
                              <div className="rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-3">
                                <div className="text-[11px] text-[var(--lg-ink-muted)]">
                                  {t("waterDepletionLabel")}
                                </div>
                                <div className="tabular-data mt-0.5 text-sm font-semibold">
                                  {activeParcel.water_balance.data.latest_depletion_mm?.toFixed(1) ?? "—"} mm
                                </div>
                              </div>
                              <div className="rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-3">
                                <div className="text-[11px] text-[var(--lg-ink-muted)]">
                                  {t("waterGddLabel")}
                                </div>
                                <div className="tabular-data mt-0.5 text-sm font-semibold">
                                  {activeParcel.water_balance.data.latest_gdd_cumulative?.toFixed(1) ?? "—"} °C·d
                                </div>
                              </div>
                            </div>

                            <div className="overflow-x-auto rounded-[8px] border border-[var(--lg-border)]">
                              <table className="w-full min-w-[460px] text-left text-xs">
                                <thead className="border-b border-[var(--lg-border)] bg-[var(--lg-canvas)] text-[var(--lg-ink-muted)]">
                                  <tr>
                                    <th className="px-3 py-2 font-medium">{t("waterColDate")}</th>
                                    <th className="px-3 py-2 font-medium">{t("waterColEt0")}</th>
                                    <th className="px-3 py-2 font-medium">{t("waterColEtc")}</th>
                                    <th className="px-3 py-2 font-medium">{t("waterColDepletion")}</th>
                                    <th className="px-3 py-2 font-medium">{t("waterColGdd")}</th>
                                  </tr>
                                </thead>
                                <tbody className="tabular-data divide-y divide-[var(--lg-border)]">
                                  {(activeParcel.water_balance.data.daily_series ?? []).map((row) => (
                                    <tr key={row.date}>
                                      <td className="px-3 py-2">{row.date}</td>
                                      <td className="px-3 py-2">{row.et0_mm.toFixed(1)}</td>
                                      <td className="px-3 py-2">{row.etc_mm?.toFixed(2) ?? "—"}</td>
                                      <td className="px-3 py-2">{row.root_zone_depletion_mm?.toFixed(1) ?? "—"}</td>
                                      <td className="px-3 py-2">{row.gdd_cumulative?.toFixed(1) ?? "—"}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </div>
                        )}
                      </CardContent>
                      <ProvenanceStrip
                        provenance={activeParcel.water_balance.provenance as unknown as ProvenanceEnvelope}
                      />
                    </Card>

                    <Card className="overflow-hidden">
                      <CardHeader>
                        <CardTitle>{t("weatherHeading")}</CardTitle>
                        <span className="tabular-data text-xs text-[var(--lg-ink-muted)]">
                          {t("totalPrecipLabel")}: {activeParcel.weather_summary.data.total_precip_mm.toFixed(1)} mm ·{" "}
                          {t("meanEt0Label")}: {activeParcel.weather_summary.data.mean_et0_mm_day.toFixed(2)} mm/d
                        </span>
                      </CardHeader>
                      <CardContent className="space-y-3">
                        <p className="text-xs text-[var(--lg-ink-secondary)]">
                          {activeParcel.weather_summary.data.spray_window_note}
                        </p>
                        <div className="overflow-x-auto rounded-[8px] border border-[var(--lg-border)]">
                          <table className="w-full min-w-[520px] text-left text-xs">
                            <thead className="border-b border-[var(--lg-border)] bg-[var(--lg-canvas)] text-[var(--lg-ink-muted)]">
                              <tr>
                                <th className="px-3 py-2 font-medium">{t("sprayColDate")}</th>
                                <th className="px-3 py-2 font-medium">{t("sprayColTemp")}</th>
                                <th className="px-3 py-2 font-medium">{t("sprayColRain")}</th>
                                <th className="px-3 py-2 font-medium">{t("sprayColWind")}</th>
                                <th className="px-3 py-2 font-medium">{t("sprayColEt0")}</th>
                                <th className="px-3 py-2 font-medium">{t("sprayColWindow")}</th>
                              </tr>
                            </thead>
                            <tbody className="tabular-data divide-y divide-[var(--lg-border)]">
                              {activeParcel.weather_summary.data.days.map((d) => (
                                <tr key={d.date}>
                                  <td className="px-3 py-2">{d.date}</td>
                                  <td className="px-3 py-2">
                                    {d.temp_min_c.toFixed(1)} / {d.temp_max_c.toFixed(1)} °C
                                  </td>
                                  <td className="px-3 py-2">{d.precip_mm.toFixed(1)} mm</td>
                                  <td className="px-3 py-2">{d.wind_max_ms.toFixed(1)} m/s</td>
                                  <td className="px-3 py-2">{d.et0_mm.toFixed(1)} mm</td>
                                  <td className="px-3 py-2 font-medium capitalize">{d.spray_window}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </CardContent>
                      <ProvenanceStrip
                        provenance={activeParcel.weather_summary.provenance as unknown as ProvenanceEnvelope}
                      />
                    </Card>
                  </TabsContent>

                  {/* Tab 4: Soil (Estimated vs Measured Strictly Separated) */}
                  <TabsContent value="soil" className="space-y-4">
                    <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                      <Card className="overflow-hidden">
                        <CardHeader>
                          <div className="min-w-0">
                            <CardTitle>{t("soilBaselineTitle")}</CardTitle>
                            <p className="mt-0.5 text-xs text-[var(--lg-ink-muted)]">
                              {t("soilBaselineSubtitle")}
                            </p>
                          </div>
                          <EpistemicBadge badge="ESTIMATED" />
                        </CardHeader>
                        <CardContent>
                          <div className="overflow-x-auto rounded-[8px] border border-[var(--lg-border)]">
                            <table className="w-full min-w-[360px] text-left text-xs">
                              <thead className="border-b border-[var(--lg-border)] bg-[var(--lg-canvas)] text-[var(--lg-ink-muted)]">
                                <tr>
                                  <th className="px-2.5 py-2 font-medium">{t("soilColDepth")}</th>
                                  <th className="px-2.5 py-2 font-medium">{t("soilColSocQ50")}</th>
                                  <th className="px-2.5 py-2 font-medium">{t("soilColSocInterval")}</th>
                                  <th className="px-2.5 py-2 font-medium">{t("soilColPh")}</th>
                                  <th className="px-2.5 py-2 font-medium">{t("soilColClay")}</th>
                                </tr>
                              </thead>
                              <tbody className="tabular-data divide-y divide-[var(--lg-border)]">
                                {activeParcel.soil_baseline.data.horizons.map((h) => (
                                  <tr key={h.depth_interval_cm}>
                                    <td className="px-2.5 py-1.5">{h.depth_interval_cm}</td>
                                    <td className="px-2.5 py-1.5 font-semibold">{h.soc_q50_g_kg.toFixed(1)}</td>
                                    <td className="px-2.5 py-1.5">
                                      {h.soc_q05_g_kg.toFixed(1)}–{h.soc_q95_g_kg.toFixed(1)}
                                    </td>
                                    <td className="px-2.5 py-1.5">{h.ph_q50.toFixed(1)}</td>
                                    <td className="px-2.5 py-1.5">{h.clay_pct_q50.toFixed(1)}%</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </CardContent>
                        <ProvenanceStrip
                          provenance={activeParcel.soil_baseline.provenance as unknown as ProvenanceEnvelope}
                        />
                      </Card>

                      <Card className="overflow-hidden">
                        <CardHeader>
                          <div className="flex min-w-0 items-center gap-2">
                            <FlaskConical
                              className="h-4 w-4 shrink-0 text-[var(--lg-pine)]"
                              strokeWidth={1.75}
                              aria-hidden="true"
                            />
                            <div className="min-w-0">
                              <CardTitle>{t("soilLabTitle")}</CardTitle>
                              <p className="mt-0.5 text-xs text-[var(--lg-ink-muted)]">
                                {t("soilLabSubtitle")}
                              </p>
                            </div>
                          </div>
                          <EpistemicBadge badge="MEASURED" />
                        </CardHeader>
                        <CardContent>
                          <dl className="space-y-2.5 text-xs">
                            <div className="flex items-center justify-between gap-3">
                              <dt className="text-[var(--lg-ink-muted)]">{t("labSampleCodeLabel")}</dt>
                              <dd className="tabular-data font-semibold text-[var(--lg-ink-primary)]">
                                {activeParcel.soil_lab_assay.data.sample_code}
                              </dd>
                            </div>
                            <div className="flex items-center justify-between gap-3">
                              <dt className="text-[var(--lg-ink-muted)]">{t("labDateLabel")}</dt>
                              <dd className="tabular-data text-[var(--lg-ink-primary)]">
                                {activeParcel.soil_lab_assay.data.sampled_on}
                              </dd>
                            </div>
                            <div className="flex items-center justify-between gap-3">
                              <dt className="text-[var(--lg-ink-muted)]">{t("labDepthLabel")}</dt>
                              <dd className="tabular-data text-[var(--lg-ink-primary)]">
                                {activeParcel.soil_lab_assay.data.depth_interval_cm}
                              </dd>
                            </div>
                            <div className="flex items-start justify-between gap-3">
                              <dt className="shrink-0 text-[var(--lg-ink-muted)]">{t("labMethodLabel")}</dt>
                              <dd className="text-right text-[var(--lg-ink-secondary)]">
                                {activeParcel.soil_lab_assay.data.analytical_method}
                              </dd>
                            </div>
                            <div className="grid grid-cols-3 gap-2 border-t border-[var(--lg-border)] pt-3">
                              <div className="rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-2.5">
                                <div className="text-[11px] text-[var(--lg-ink-muted)]">{t("labSocLabel")}</div>
                                <div className="tabular-data mt-0.5 text-sm font-semibold text-[var(--lg-pine)]">
                                  {activeParcel.soil_lab_assay.data.soc_g_kg.toFixed(1)} g/kg
                                </div>
                              </div>
                              <div className="rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-2.5">
                                <div className="text-[11px] text-[var(--lg-ink-muted)]">{t("labPhLabel")}</div>
                                <div className="tabular-data mt-0.5 text-sm font-semibold text-[var(--lg-ink-primary)]">
                                  {activeParcel.soil_lab_assay.data.ph_h2o.toFixed(1)}
                                </div>
                              </div>
                              <div className="rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-2.5">
                                <div className="text-[11px] text-[var(--lg-ink-muted)]">{t("labPLabel")}</div>
                                <div className="tabular-data mt-0.5 text-sm font-semibold text-[var(--lg-ink-primary)]">
                                  {activeParcel.soil_lab_assay.data.available_p_mg_kg.toFixed(1)} mg/kg
                                </div>
                              </div>
                            </div>
                          </dl>
                        </CardContent>
                        <ProvenanceStrip
                          provenance={activeParcel.soil_lab_assay.provenance as unknown as ProvenanceEnvelope}
                        />
                      </Card>
                    </div>

                    <Card className="overflow-hidden">
                      <CardHeader>
                        <div className="min-w-0">
                          <CardTitle>{t("chartHeading")}</CardTitle>
                          <p className="mt-0.5 text-xs text-[var(--lg-ink-muted)]">
                            {t("chartSubheading")}
                          </p>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          <EpistemicBadge badge="ESTIMATED" />
                          <EpistemicBadge badge="MEASURED" />
                        </div>
                      </CardHeader>
                      <CardContent>
                        <LoamGridChart
                          option={chartOption}
                          height={260}
                          ariaLabel="Comparison chart showing modeled FAO-56 soil water balance vs measured field probe readings"
                        />
                      </CardContent>
                      <ProvenanceStrip
                        provenance={
                          activeParcel.soil_moisture_comparison.modeled_provenance
                            .provenance as unknown as ProvenanceEnvelope
                        }
                      />
                      <ProvenanceStrip
                        provenance={
                          activeParcel.soil_moisture_comparison.measured_provenance
                            .provenance as unknown as ProvenanceEnvelope
                        }
                      />
                    </Card>
                  </TabsContent>

                  {/* Tab 5: Scouting Preview */}
                  <TabsContent value="scouting" className="space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Sprout className="h-4 w-4 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
                        <h2 className="font-[family-name:var(--font-display)] text-base font-semibold text-[var(--lg-ink-primary)]">
                          {t("scoutingHeading")}
                        </h2>
                      </div>
                      <Badge variant="neutral">{activeParcel.scouting_logs.length}</Badge>
                    </div>

                    <div className="space-y-3">
                      {activeParcel.scouting_logs.map((log) => (
                        <Card key={log.log_id}>
                          <CardHeader>
                            <CardTitle>{log.title}</CardTitle>
                            <Badge variant="neutral">{log.event_type}</Badge>
                          </CardHeader>
                          <CardContent className="space-y-2 text-xs">
                            <p className="text-sm text-[var(--lg-ink-secondary)]">{log.notes}</p>
                            <div className="tabular-data flex flex-wrap items-center justify-between gap-2 border-t border-[var(--lg-border)] pt-2 text-[11px] text-[var(--lg-ink-muted)]">
                              <span>{log.observer_role}</span>
                              <span>{formatUtcTimestamp(log.occurred_at)}</span>
                            </div>
                          </CardContent>
                        </Card>
                      ))}
                    </div>
                  </TabsContent>
                </Tabs>
              </section>
            </div>
          ) : null}
        </DataPanel>
      </main>
    </div>
  );
}
