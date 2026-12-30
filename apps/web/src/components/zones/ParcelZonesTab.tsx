// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { Eye, EyeOff, Grid2X2, Plus, Satellite, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ErrorEnvelope,
  type ParcelSummary,
  type VraRateGeoJsonFeatureCollection,
  type ZoneMapDetailResponse,
  type ZoneMapListResponse,
  type ZoneMapSummaryItem,
} from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { AsyncJobPill } from "@/components/epistemic/AsyncJobPill";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { InlineAlert } from "@/components/ui/inline-alert";
import { GenerateZoneMapDialog } from "./GenerateZoneMapDialog";
import { VraPrescriptionsPanel } from "./VraPrescriptionsPanel";
import { ZoneListEditor } from "./ZoneListEditor";

export interface ParcelZonesTabProps {
  parcel: ParcelSummary;
  preferredUnits: PreferredUnitSystem;
  canWriteOperations: boolean;
  selectedZoneMapId?: string | null;
  onSelectZoneMap?: (zoneMapId: string | null) => void;
  zoneOverlayVisible?: boolean;
  onToggleZoneOverlayVisible?: (visible: boolean) => void;
  highlightedZoneId?: string | null;
  onHoverZone?: (zoneId: string | null) => void;
  onSelectZone?: (zoneId: string) => void;
  onActiveZoneDetailLoaded?: (detail: ZoneMapDetailResponse | null) => void;
  vraPreviewFeatureCollection?: VraRateGeoJsonFeatureCollection | null;
  onPreviewVraRatesOnMap?: (fc: VraRateGeoJsonFeatureCollection | null) => void;
  onJumpToSatellite?: () => void;
}

interface ZoneMapsOutcome {
  parcelId: string;
  list: ZoneMapListResponse | null;
  detail: ZoneMapDetailResponse | null;
  selectedId: string | null;
  errorMsg: string | null;
  requestId: string | null;
}

async function fetchZoneMapsOutcome(
  parcelId: string,
  preferredId: string | null,
  currentSelectedId: string | null,
  loadErrorFallback: string,
  signal?: AbortSignal,
): Promise<ZoneMapsOutcome | null> {
  try {
    const res = await apiClient.GET("/api/v1/parcels/{parcel_id}/zone-maps", {
      params: { path: { parcel_id: parcelId }, query: { limit: 20, offset: 0 } },
      signal,
    });
    if (signal?.aborted) return null;

    if (!res.data) {
      const errEnv = res.error as Partial<ErrorEnvelope> | undefined;
      return {
        parcelId,
        list: null,
        detail: null,
        selectedId: null,
        errorMsg: extractErrorMessage(res.error, loadErrorFallback),
        requestId: errEnv?.error?.request_id ?? null,
      };
    }

    const items = res.data.data.items;
    const candidateId =
      preferredId && items.some((i) => i.id === preferredId)
        ? preferredId
        : currentSelectedId && items.some((i) => i.id === currentSelectedId)
          ? currentSelectedId
          : (items.find((i) => i.status === "ready")?.id ?? items[0]?.id ?? null);

    let detail: ZoneMapDetailResponse | null = null;
    if (candidateId) {
      const dRes = await apiClient.GET("/api/v1/zone-maps/{zone_map_id}", {
        params: { path: { zone_map_id: candidateId } },
        signal,
      });
      if (signal?.aborted) return null;
      detail = dRes.data ?? null;
    }

    return {
      parcelId,
      list: res.data,
      detail,
      selectedId: candidateId,
      errorMsg: null,
      requestId: null,
    };
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") return null;
    if (signal?.aborted) return null;
    return {
      parcelId,
      list: null,
      detail: null,
      selectedId: null,
      errorMsg: extractErrorMessage(err, loadErrorFallback),
      requestId: null,
    };
  }
}

export function ParcelZonesTab({
  parcel,
  preferredUnits,
  canWriteOperations,
  selectedZoneMapId: controlledZoneMapId,
  onSelectZoneMap,
  zoneOverlayVisible = false,
  onToggleZoneOverlayVisible,
  highlightedZoneId = null,
  onHoverZone,
  onSelectZone,
  onActiveZoneDetailLoaded,
  vraPreviewFeatureCollection = null,
  onPreviewVraRatesOnMap,
  onJumpToSatellite,
}: ParcelZonesTabProps) {
  const tz = useTranslations("zones");
  const tv = useTranslations("vra");
  const [subTab, setSubTab] = React.useState<"zones" | "vra">("zones");

  const [listRes, setListRes] = React.useState<ZoneMapListResponse | null>(null);
  const [detailRes, setDetailRes] = React.useState<ZoneMapDetailResponse | null>(null);
  const [localSelectedId, setLocalSelectedId] = React.useState<string | null>(null);
  const [loadedParcelId, setLoadedParcelId] = React.useState<string | null>(null);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [requestId, setRequestId] = React.useState<string | null>(null);
  const [generateOpen, setGenerateOpen] = React.useState(false);
  const [archiveConfirmOpen, setArchiveConfirmOpen] = React.useState(false);
  const [archiving, setArchiving] = React.useState(false);

  const seqRef = React.useRef(0);
  const prevStatusRef = React.useRef<{ id: string; status: string } | null>(null);
  const effectiveSelectedId =
    controlledZoneMapId !== undefined ? controlledZoneMapId : localSelectedId;
  const setSelectedId = onSelectZoneMap ?? setLocalSelectedId;
  const loadFallback = tz("loadErrorFallback");

  const applyOutcome = React.useCallback(
    (outcome: ZoneMapsOutcome | null, seq: number) => {
      if (!outcome || seq !== seqRef.current) return;
      if (outcome.list) {
        setListRes(outcome.list);
        setErrorMsg(null);
        setRequestId(null);
        if (outcome.selectedId !== effectiveSelectedId) {
          setSelectedId(outcome.selectedId);
        }
        setDetailRes(outcome.detail);
        onActiveZoneDetailLoaded?.(outcome.detail);
        if (outcome.detail) {
          const zm = outcome.detail.data.zone_map;
          const prev = prevStatusRef.current;
          if (
            prev &&
            prev.id === zm.id &&
            (prev.status === "queued" || prev.status === "running") &&
            zm.status === "ready"
          ) {
            onToggleZoneOverlayVisible?.(true);
          }
          prevStatusRef.current = { id: zm.id, status: zm.status };
        } else {
          prevStatusRef.current = null;
        }
      } else {
        setErrorMsg(outcome.errorMsg);
        setRequestId(outcome.requestId);
      }
      setLoadedParcelId(outcome.parcelId);
    },
    [
      effectiveSelectedId,
      setSelectedId,
      onActiveZoneDetailLoaded,
      onToggleZoneOverlayVisible,
    ],
  );

  const reloadZoneMaps = React.useCallback(
    async (preferredId?: string | null) => {
      const seq = ++seqRef.current;
      const outcome = await fetchZoneMapsOutcome(
        parcel.id,
        preferredId ?? null,
        effectiveSelectedId,
        loadFallback,
      );
      applyOutcome(outcome, seq);
    },
    [parcel.id, effectiveSelectedId, loadFallback, applyOutcome],
  );

  React.useEffect(() => {
    const controller = new AbortController();
    const seq = ++seqRef.current;
    prevStatusRef.current = null;
    void fetchZoneMapsOutcome(
      parcel.id,
      null,
      null,
      loadFallback,
      controller.signal,
    ).then((outcome) => {
      if (!controller.signal.aborted) {
        applyOutcome(outcome, seq);
      }
    });
    return () => {
      controller.abort();
    };
    // Reset and load when parcel changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [parcel.id]);

  const scopedListRes = loadedParcelId === parcel.id ? listRes : null;
  const scopedDetailRes =
    loadedParcelId === parcel.id && detailRes?.data.zone_map.parcel_id === parcel.id
      ? detailRes
      : null;
  const scopedErrorMsg = loadedParcelId === parcel.id ? errorMsg : null;
  const scopedRequestId = loadedParcelId === parcel.id ? requestId : null;

  // Load detail when user switches selector
  React.useEffect(() => {
    if (!effectiveSelectedId) return;
    if (scopedDetailRes?.data.zone_map.id === effectiveSelectedId) return;
    let cancelled = false;
    void apiClient
      .GET("/api/v1/zone-maps/{zone_map_id}", {
        params: { path: { zone_map_id: effectiveSelectedId } },
      })
      .then((res) => {
        if (!cancelled && res.data) {
          setDetailRes(res.data);
          onActiveZoneDetailLoaded?.(res.data);
        }
      })
      .catch(() => null);
    return () => {
      cancelled = true;
    };
  }, [effectiveSelectedId, scopedDetailRes?.data.zone_map.id, onActiveZoneDetailLoaded]);

  const items = scopedListRes?.data.items ?? [];
  const activeSummary: ZoneMapSummaryItem | null =
    scopedDetailRes?.data.zone_map.id === effectiveSelectedId
      ? scopedDetailRes.data.zone_map
      : (items.find((i) => i.id === effectiveSelectedId) ?? items[0] ?? null);

  const isPending =
    activeSummary?.status === "queued" || activeSummary?.status === "running";

  // Visibility-aware polling while active zone map is queued or running
  React.useEffect(() => {
    if (!isPending || !activeSummary) return;
    let timerId: ReturnType<typeof setTimeout> | null = null;
    let cancelled = false;

    const schedule = () => {
      timerId = setTimeout(() => {
        if (cancelled) return;
        if (typeof document !== "undefined" && document.visibilityState !== "visible") {
          schedule();
          return;
        }
        void reloadZoneMaps(activeSummary.id).then(() => {
          if (!cancelled) schedule();
        });
      }, 3000);
    };

    const onVis = () => {
      if (document.visibilityState === "visible" && !cancelled) {
        void reloadZoneMaps(activeSummary.id);
      }
    };
    document.addEventListener("visibilitychange", onVis);
    schedule();
    return () => {
      cancelled = true;
      if (timerId !== null) clearTimeout(timerId);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [isPending, activeSummary, reloadZoneMaps]);

  async function handleArchiveZoneMap() {
    if (!activeSummary) return;
    setArchiving(true);
    try {
      const res = await apiClient.DELETE("/api/v1/zone-maps/{zone_map_id}", {
        params: { path: { zone_map_id: activeSummary.id } },
      });
      if (res.data?.archived) {
        setArchiveConfirmOpen(false);
        setDetailRes(null);
        prevStatusRef.current = null;
        onToggleZoneOverlayVisible?.(false);
        onHoverZone?.(null);
        onActiveZoneDetailLoaded?.(null);
        await reloadZoneMaps(null);
      } else {
        setErrorMsg(extractErrorMessage(res.error, tz("archiveErrorFallback")));
      }
    } finally {
      setArchiving(false);
    }
  }

  const isLoading = loadedParcelId !== parcel.id;
  const panelStatus: DataPanelStatus = isLoading
    ? "loading"
    : scopedErrorMsg && items.length === 0
      ? "error"
      : items.length === 0
        ? "empty"
        : "ready";

  const zones =
    scopedDetailRes && activeSummary && scopedDetailRes.data.zone_map.id === activeSummary.id
      ? scopedDetailRes.data.zones
      : [];
  const primaryIndex = activeSummary?.index_codes[0] ?? "ndvi";
  const readyZoneMaps = items.filter((zm) => zm.status === "ready");

  function handleSwitchSubTab(nextTab: "zones" | "vra") {
    setSubTab(nextTab);
    if (nextTab === "zones") {
      onPreviewVraRatesOnMap?.(null);
    }
  }

  return (
    <div className="space-y-3.5">
      {/* Sub-Tabs: Management Zones | VRA Prescriptions */}
      <div
        role="tablist"
        aria-label={tz("title")}
        className="grid grid-cols-2 gap-1 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-1 text-xs"
      >
        <button
          type="button"
          role="tab"
          aria-selected={subTab === "zones"}
          onClick={() => handleSwitchSubTab("zones")}
          className={`rounded-[8px] px-2.5 py-1.5 font-medium transition-colors duration-150 ${
            subTab === "zones"
              ? "bg-(--lg-surface) font-semibold text-(--lg-ink-primary) shadow-xs"
              : "text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)"
          }`}
        >
          {tv("subtabZones")}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={subTab === "vra"}
          onClick={() => handleSwitchSubTab("vra")}
          className={`rounded-[8px] px-2.5 py-1.5 font-medium transition-colors duration-150 ${
            subTab === "vra"
              ? "bg-(--lg-surface) font-semibold text-(--lg-ink-primary) shadow-xs"
              : "text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)"
          }`}
        >
          {tv("subtabPrescriptions")}
        </button>
      </div>

      {subTab === "vra" ? (
        <VraPrescriptionsPanel
          parcel={parcel}
          preferredUnits={preferredUnits}
          canWriteOperations={canWriteOperations}
          readyZoneMaps={readyZoneMaps}
          defaultZoneMapId={activeSummary?.status === "ready" ? activeSummary.id : null}
          vraPreviewFeatureCollection={vraPreviewFeatureCollection}
          onPreviewVraRatesOnMap={onPreviewVraRatesOnMap}
          highlightedZoneId={highlightedZoneId}
          onHoverZone={onHoverZone}
        />
      ) : (
        <div className="space-y-3.5">
      {/* Header */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
              {tz("title")}
            </h3>
            {isPending && activeSummary ? (
              <AsyncJobPill status={activeSummary.status === "running" ? "running" : "queued"} />
            ) : null}
          </div>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{tz("subtitle")}</p>
        </div>

        {canWriteOperations ? (
          <Button
            type="button"
            variant="primary"
            size="sm"
            onClick={() => setGenerateOpen(true)}
            className="shrink-0"
          >
            <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            <span>{tz("generateButton")}</span>
          </Button>
        ) : null}
      </div>

      {!canWriteOperations ? (
        <InlineAlert variant="info">{tz("readOnlyHint")}</InlineAlert>
      ) : null}

      {scopedErrorMsg && items.length > 0 ? (
        <InlineAlert variant="error">{scopedErrorMsg}</InlineAlert>
      ) : null}

      <DataPanel
        status={panelStatus}
        emptyTitle={tz("emptyTitle")}
        emptyDescription={tz("emptyBody")}
        errorMessage={scopedErrorMsg}
        requestId={scopedRequestId}
        onRetry={() => void reloadZoneMaps(effectiveSelectedId)}
      >
        <div className="space-y-3.5">
          {/* Selector & Map Toggle Bar */}
          {items.length > 0 && activeSummary ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-2.5 text-xs">
              {items.length > 1 ? (
                <select
                  aria-label={tz("selectorLabel")}
                  value={activeSummary.id}
                  onChange={(e) => setSelectedId(e.target.value)}
                  className="h-8 min-w-0 flex-1 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs font-medium text-(--lg-ink-primary)"
                >
                  {items.map((zm) => (
                    <option key={zm.id} value={zm.id}>
                      {zm.title} ({tz(`status.${zm.status}`)})
                    </option>
                  ))}
                </select>
              ) : (
                <div className="flex min-w-0 flex-1 items-center gap-1.5">
                  <Grid2X2 className="h-3.5 w-3.5 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                  <span className="truncate font-semibold text-(--lg-ink-primary)">
                    {activeSummary.title}
                  </span>
                </div>
              )}

              <div className="flex items-center gap-1.5">
                {activeSummary.status === "ready" && onToggleZoneOverlayVisible ? (
                  <button
                    type="button"
                    onClick={() => onToggleZoneOverlayVisible(!zoneOverlayVisible)}
                    aria-pressed={zoneOverlayVisible}
                    className={`inline-flex h-8 items-center gap-1 rounded-[8px] border px-2.5 text-[11px] font-medium transition-colors duration-150 ${
                      zoneOverlayVisible
                        ? "border-(--lg-pine) bg-(--lg-pine-soft) text-(--lg-pine)"
                        : "border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)"
                    }`}
                  >
                    {zoneOverlayVisible ? (
                      <Eye className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                    ) : (
                      <EyeOff className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                    )}
                    <span>
                      {zoneOverlayVisible ? tz("showOnMapOn") : tz("showOnMapOff")}
                    </span>
                  </button>
                ) : null}

                {canWriteOperations ? (
                  <button
                    type="button"
                    onClick={() => setArchiveConfirmOpen(true)}
                    aria-label={tz("archiveButton")}
                    className="inline-flex h-8 items-center gap-1 rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-2 text-[11px] font-medium text-(--lg-destructive) hover:bg-(--lg-surface-muted)"
                  >
                    <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                  </button>
                ) : null}
              </div>
            </div>
          ) : null}

          {/* Active ZoneMap State Card */}
          {activeSummary ? (
            activeSummary.status === "queued" || activeSummary.status === "running" ? (
              <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-(--lg-ink-primary)">
                    {tz("queuedBannerTitle")}
                  </span>
                  <AsyncJobPill
                    status={activeSummary.status === "running" ? "running" : "queued"}
                  />
                </div>
                <p className="mt-1.5 leading-relaxed text-(--lg-ink-secondary)">
                  {tz("queuedBannerBody")}
                </p>
              </div>
            ) : activeSummary.status === "insufficient_inputs" ? (
              <section
                data-testid="zones-insufficient-card"
                className="overflow-hidden rounded-[12px] border border-(--lg-badge-insufficient-border) bg-(--lg-badge-insufficient-bg) text-xs text-(--lg-badge-insufficient-text)"
              >
                <div className="space-y-2.5 p-3.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold">{tz("insufficientTitle")}</span>
                    <EpistemicBadge badge="INSUFFICIENT_INPUTS" />
                  </div>
                  <p className="leading-relaxed">
                    {activeSummary.status_reason ?? tz("insufficientFallback")}
                  </p>
                  <div className="tabular-data text-[11px]">
                    {tz("scenesCountLabel", { count: activeSummary.source_scene_count })} ·{" "}
                    {activeSummary.start_date} .. {activeSummary.end_date}
                  </div>
                  {onJumpToSatellite ? (
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={onJumpToSatellite}
                      className="mt-1"
                    >
                      <Satellite className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                      <span>{tz("goToSatelliteButton")}</span>
                    </Button>
                  ) : null}
                </div>
                {scopedDetailRes ? (
                  <ProvenanceStrip
                    provenance={normalizeProvenance(scopedDetailRes.provenance)}
                  />
                ) : null}
              </section>
            ) : activeSummary.status === "failed" ? (
              <InlineAlert variant="error" title={tz("failedTitle")}>
                {activeSummary.status_reason ?? tz("loadErrorFallback")}
              </InlineAlert>
            ) : (
              <section className="space-y-3">
                {/* Metadata & Resolution Disclosure Strip */}
                <div className="overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface) text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <EpistemicBadge badge="ESTIMATED" />
                      <span
                        data-testid="zone-tab-resolution-pill"
                        className={`tabular-data rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                          activeSummary.effective_native_resolution_m === 20
                            ? "border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) text-(--lg-badge-estimated-text)"
                            : "border-(--lg-border) bg-(--lg-canvas) text-(--lg-ink-secondary)"
                        }`}
                      >
                        {activeSummary.effective_native_resolution_m === 20
                          ? tz("native20mBadge")
                          : tz("native10mBadge")}
                      </span>
                      {activeSummary.is_user_edited ? (
                        <Badge variant="neutral">{tz("editedBadge")}</Badge>
                      ) : null}
                    </div>
                    <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                      {activeSummary.index_codes.map((c) => c.toUpperCase()).join(" + ")}
                    </span>
                  </div>

                  <div className="grid grid-cols-2 gap-2 border-t border-(--lg-border) px-3.5 py-2">
                    <div>
                      <div className="text-[11px] text-(--lg-ink-muted)">
                        {tz("scenesCountLabel", { count: activeSummary.source_scene_count })}
                      </div>
                      <div className="tabular-data font-semibold text-(--lg-ink-primary)">
                        {activeSummary.start_date} .. {activeSummary.end_date}
                      </div>
                    </div>
                    <div>
                      <div className="text-[11px] text-(--lg-ink-muted)">
                        {tz("validCompositeLabel")}
                      </div>
                      <div className="tabular-data font-semibold text-(--lg-ink-primary)">
                        {activeSummary.valid_composite_pixel_fraction !== null &&
                        activeSummary.valid_composite_pixel_fraction !== undefined
                          ? `${(activeSummary.valid_composite_pixel_fraction * 100).toFixed(1)}%`
                          : "—"}
                        {" · "}
                        {activeSummary.resampling_method}
                      </div>
                    </div>
                  </div>

                  {scopedDetailRes ? (
                    <ProvenanceStrip
                      provenance={normalizeProvenance(scopedDetailRes.provenance)}
                    />
                  ) : null}
                </div>

                {/* Zone List & Inline Editor / Merge */}
                {zones.length > 0 ? (
                  <ZoneListEditor
                    zoneMapId={activeSummary.id}
                    zones={zones}
                    primaryIndex={primaryIndex}
                    preferredUnits={preferredUnits}
                    canWriteOperations={canWriteOperations}
                    highlightedZoneId={highlightedZoneId}
                    onHoverZone={(zid) => onHoverZone?.(zid)}
                    onSelectZone={(zid) => onSelectZone?.(zid)}
                    onZoneMapUpdated={(updated) => {
                      setDetailRes(updated);
                      onActiveZoneDetailLoaded?.(updated);
                      void reloadZoneMaps(updated.data.zone_map.id);
                    }}
                  />
                ) : null}
              </section>
            )
          ) : null}
        </div>
      </DataPanel>

      <GenerateZoneMapDialog
        open={generateOpen}
        onOpenChange={setGenerateOpen}
        parcelId={parcel.id}
        onCreated={(created) => {
          setSelectedId(created.id);
          void reloadZoneMaps(created.id);
        }}
      />

      <ConfirmDialog
        open={archiveConfirmOpen}
        onOpenChange={setArchiveConfirmOpen}
        title={tz("archiveConfirmTitle", { title: activeSummary?.title ?? "" })}
        description={tz("archiveConfirmBody")}
        confirmLabel={tz("archiveConfirmAction")}
        variant="destructive"
        loading={archiving}
        onConfirm={handleArchiveZoneMap}
      />
        </div>
      )}
    </div>
  );
}
