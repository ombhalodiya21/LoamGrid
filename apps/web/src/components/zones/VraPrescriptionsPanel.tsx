// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import {
  Check,
  Copy,
  Download,
  Eye,
  EyeOff,
  FileSpreadsheet,
  Lock,
  Plus,
  RotateCcw,
  Trash2,
  X,
} from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ErrorEnvelope,
  type ParcelSummary,
  type VraExportFormat,
  type VraPrescriptionDetailResponse,
  type VraPrescriptionListResponse,
  type VraPrescriptionSummaryItem,
  type VraRateGeoJsonFeatureCollection,
  type ZoneMapSummaryItem,
} from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import { formatArea, type PreferredUnitSystem } from "@/lib/map/units";
import { AsyncJobPill } from "@/components/epistemic/AsyncJobPill";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";
import { VraInventorySanityCard } from "./VraInventorySanityCard";
import { VraPrescriptionDialog } from "./VraPrescriptionDialog";

export interface VraPrescriptionsPanelProps {
  parcel: ParcelSummary;
  preferredUnits: PreferredUnitSystem;
  canWriteOperations: boolean;
  readyZoneMaps: ZoneMapSummaryItem[];
  defaultZoneMapId?: string | null;
  vraPreviewFeatureCollection?: VraRateGeoJsonFeatureCollection | null;
  onPreviewVraRatesOnMap?: (fc: VraRateGeoJsonFeatureCollection | null) => void;
  highlightedZoneId?: string | null;
  onHoverZone?: (zoneId: string | null) => void;
}

interface VraListOutcome {
  parcelId: string;
  list: VraPrescriptionListResponse | null;
  detail: VraPrescriptionDetailResponse | null;
  selectedId: string | null;
  errorMsg: string | null;
  requestId: string | null;
}

async function fetchVraOutcome(
  parcelId: string,
  preferredId: string | null,
  currentSelectedId: string | null,
  fallbackError: string,
  signal?: AbortSignal,
): Promise<VraListOutcome | null> {
  try {
    const res = await apiClient.GET("/api/v1/parcels/{parcel_id}/vra-prescriptions", {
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
        errorMsg: extractErrorMessage(res.error, fallbackError),
        requestId: errEnv?.error?.request_id ?? null,
      };
    }

    const items = res.data.data.items;
    const candidateId =
      preferredId && items.some((i) => i.id === preferredId)
        ? preferredId
        : currentSelectedId && items.some((i) => i.id === currentSelectedId)
          ? currentSelectedId
          : (items[0]?.id ?? null);

    let detail: VraPrescriptionDetailResponse | null = null;
    if (candidateId) {
      const dRes = await apiClient.GET("/api/v1/vra-prescriptions/{prescription_id}", {
        params: { path: { prescription_id: candidateId } },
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
      errorMsg: extractErrorMessage(err, fallbackError),
      requestId: null,
    };
  }
}

export function VraPrescriptionsPanel({
  parcel,
  preferredUnits,
  canWriteOperations,
  readyZoneMaps,
  defaultZoneMapId,
  vraPreviewFeatureCollection = null,
  onPreviewVraRatesOnMap,
  highlightedZoneId = null,
  onHoverZone,
}: VraPrescriptionsPanelProps) {
  const tv = useTranslations("vra");
  const te = useTranslations("vraExport");
  const tc = useTranslations("common");

  const [listRes, setListRes] = React.useState<VraPrescriptionListResponse | null>(null);
  const [detailRes, setDetailRes] = React.useState<VraPrescriptionDetailResponse | null>(null);
  const [selectedId, setSelectedId] = React.useState<string | null>(null);
  const [loadedParcelId, setLoadedParcelId] = React.useState<string | null>(null);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [requestId, setRequestId] = React.useState<string | null>(null);
  const [actionNotice, setActionNotice] = React.useState<string | null>(null);

  const [createOpen, setCreateOpen] = React.useState(false);
  const [exportOpen, setExportOpen] = React.useState(false);
  const [exportFormat, setExportFormat] = React.useState<VraExportFormat>("both");
  const [labelSafetyChecked, setLabelSafetyChecked] = React.useState(false);
  const [exporting, setExporting] = React.useState(false);
  const [exportError, setExportError] = React.useState<string | null>(null);

  const [archiveConfirmOpen, setArchiveConfirmOpen] = React.useState(false);
  const [archiving, setArchiving] = React.useState(false);
  const [savingRates, setSavingRates] = React.useState(false);
  const [reopening, setReopening] = React.useState(false);
  const [cloning, setCloning] = React.useState(false);
  const [copiedSha, setCopiedSha] = React.useState<string | null>(null);

  // Local draft edits for zone rates & rationales
  const [draftRates, setDraftRates] = React.useState<Record<string, string>>({});
  const [draftRationales, setDraftRationales] = React.useState<Record<string, string>>({});

  const seqRef = React.useRef(0);
  const loadFallback = tv("loadErrorFallback");

  const syncDraftsFromDetail = React.useCallback((detail: VraPrescriptionDetailResponse | null) => {
    if (!detail) {
      setDraftRates({});
      setDraftRationales({});
      return;
    }
    const nextRates: Record<string, string> = {};
    const nextRat: Record<string, string> = {};
    for (const zr of detail.data.zone_rates) {
      nextRates[zr.id] =
        zr.target_rate_per_ha !== null && zr.target_rate_per_ha !== undefined
          ? String(zr.target_rate_per_ha)
          : "";
      nextRat[zr.id] = zr.rationale ?? "";
    }
    setDraftRates(nextRates);
    setDraftRationales(nextRat);
  }, []);

  const applyOutcome = React.useCallback(
    (outcome: VraListOutcome | null, seq: number, preserveNotice = false) => {
      if (!outcome || seq !== seqRef.current) return;
      if (!preserveNotice) {
        setActionNotice(null);
      }
      if (outcome.list) {
        setListRes(outcome.list);
        setErrorMsg(null);
        setRequestId(null);
        setSelectedId(outcome.selectedId);
        setDetailRes(outcome.detail);
        syncDraftsFromDetail(outcome.detail);
      } else {
        setErrorMsg(outcome.errorMsg);
        setRequestId(outcome.requestId);
      }
      setLoadedParcelId(outcome.parcelId);
    },
    [syncDraftsFromDetail],
  );

  const reloadPrescriptions = React.useCallback(
    async (preferredId?: string | null, preserveNotice = false) => {
      const seq = ++seqRef.current;
      const outcome = await fetchVraOutcome(
        parcel.id,
        preferredId ?? null,
        selectedId,
        loadFallback,
      );
      applyOutcome(outcome, seq, preserveNotice);
    },
    [parcel.id, selectedId, loadFallback, applyOutcome],
  );

  React.useEffect(() => {
    const controller = new AbortController();
    const seq = ++seqRef.current;
    void fetchVraOutcome(parcel.id, null, null, loadFallback, controller.signal).then((outcome) => {
      if (!controller.signal.aborted) {
        applyOutcome(outcome, seq);
      }
    });
    return () => {
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [parcel.id]);

  // Switch selected prescription
  React.useEffect(() => {
    if (!selectedId) return;
    if (detailRes?.data.prescription.id === selectedId) return;
    let cancelled = false;
    void apiClient
      .GET("/api/v1/vra-prescriptions/{prescription_id}", {
        params: { path: { prescription_id: selectedId } },
      })
      .then((res) => {
        if (!cancelled && res.data) {
          setDetailRes(res.data);
          syncDraftsFromDetail(res.data);
        }
      })
      .catch(() => null);
    return () => {
      cancelled = true;
    };
  }, [selectedId, detailRes?.data.prescription.id, syncDraftsFromDetail]);

  const scopedListRes = loadedParcelId === parcel.id ? listRes : null;
  const scopedDetailRes =
    loadedParcelId === parcel.id && detailRes?.data.prescription.parcel_id === parcel.id
      ? detailRes
      : null;

  const items = scopedListRes?.data.items ?? [];
  const activeSummary: VraPrescriptionSummaryItem | null =
    scopedDetailRes?.data.prescription.id === selectedId
      ? scopedDetailRes.data.prescription
      : (items.find((i) => i.id === selectedId) ?? items[0] ?? null);

  const isPendingExport =
    activeSummary?.status === "approved" || activeSummary?.status === "exporting";

  // Visibility-aware polling while exporting
  React.useEffect(() => {
    if (!isPendingExport || !activeSummary) return;
    let timerId: ReturnType<typeof setTimeout> | null = null;
    let cancelled = false;
    const schedule = () => {
      timerId = setTimeout(() => {
        if (cancelled) return;
        if (typeof document !== "undefined" && document.visibilityState !== "visible") {
          schedule();
          return;
        }
        void reloadPrescriptions(activeSummary.id).then(() => {
          if (!cancelled) schedule();
        });
      }, 3000);
    };
    schedule();
    return () => {
      cancelled = true;
      if (timerId !== null) clearTimeout(timerId);
    };
  }, [isPendingExport, activeSummary, reloadPrescriptions]);

  const isEditable =
    canWriteOperations &&
    activeSummary !== null &&
    (activeSummary.status === "draft" ||
      activeSummary.status === "failed" ||
      activeSummary.status === "expired");

  const isLocked =
    activeSummary !== null &&
    (activeSummary.status === "approved" ||
      activeSummary.status === "exporting" ||
      activeSummary.status === "ready");

  const zoneRates = scopedDetailRes?.data.zone_rates ?? [];
  const allRatesEntered =
    zoneRates.length > 0 &&
    zoneRates.every((zr) => (draftRates[zr.id] ?? "").trim() !== "");

  const isMapPreviewActive = Boolean(
    vraPreviewFeatureCollection &&
      scopedDetailRes &&
      vraPreviewFeatureCollection.features[0]?.properties.prescription_id ===
        scopedDetailRes.data.prescription.id,
  );

  async function handleSaveZoneRates() {
    if (!scopedDetailRes) return;
    setSavingRates(true);
    setErrorMsg(null);
    setActionNotice(null);
    try {
      const rx = scopedDetailRes.data.prescription;
      const updates = scopedDetailRes.data.zone_rates.map((zr) => {
        const rawRate = (draftRates[zr.id] ?? "").trim();
        const rawRat = (draftRationales[zr.id] ?? "").trim();
        return {
          zone_rate_id: zr.id,
          target_rate_per_ha: rawRate !== "" ? Number(rawRate) : null,
          rationale: rawRat !== "" ? rawRat : null,
        };
      });
      const res = await apiClient.PATCH("/api/v1/vra-prescriptions/{prescription_id}", {
        params: { path: { prescription_id: rx.id } },
        body: {
          clear_input_item: false,
          clear_max_allowed_rate: false,
          reopen_as_draft: false,
          zone_rates: updates,
        },
      });
      if (res.data) {
        setDetailRes(res.data);
        syncDraftsFromDetail(res.data);
        setActionNotice(tv("ratesSavedNotice"));
        if (isMapPreviewActive) {
          onPreviewVraRatesOnMap?.(res.data.data.feature_collection);
        }
        await reloadPrescriptions(rx.id, true);
      } else {
        setErrorMsg(extractErrorMessage(res.error, tv("saveErrorFallback")));
      }
    } finally {
      setSavingRates(false);
    }
  }

  async function handleReopenDraft() {
    if (!scopedDetailRes) return;
    setReopening(true);
    setErrorMsg(null);
    try {
      const rx = scopedDetailRes.data.prescription;
      const res = await apiClient.PATCH("/api/v1/vra-prescriptions/{prescription_id}", {
        params: { path: { prescription_id: rx.id } },
        body: {
          clear_input_item: false,
          clear_max_allowed_rate: false,
          reopen_as_draft: true,
        },
      });
      if (res.data) {
        setDetailRes(res.data);
        syncDraftsFromDetail(res.data);
        await reloadPrescriptions(rx.id);
      } else {
        setErrorMsg(extractErrorMessage(res.error, tv("saveErrorFallback")));
      }
    } finally {
      setReopening(false);
    }
  }

  async function handleCloneAsDraft() {
    if (!scopedDetailRes) return;
    setCloning(true);
    setErrorMsg(null);
    setActionNotice(null);
    try {
      const rx = scopedDetailRes.data.prescription;
      const res = await apiClient.POST("/api/v1/vra-prescriptions/{prescription_id}/clone", {
        params: { path: { prescription_id: rx.id } },
        body: {},
      });
      if (res.data) {
        const clonedId = res.data.data.prescription.id;
        setSelectedId(clonedId);
        setDetailRes(res.data);
        syncDraftsFromDetail(res.data);
        setActionNotice(tv("clonedNotice"));
        if (isMapPreviewActive) {
          onPreviewVraRatesOnMap?.(res.data.data.feature_collection);
        }
        await reloadPrescriptions(clonedId, true);
      } else {
        setErrorMsg(extractErrorMessage(res.error, tv("saveErrorFallback")));
      }
    } finally {
      setCloning(false);
    }
  }

  function openExportModal() {
    setExportError(null);
    setLabelSafetyChecked(false);
    setExportFormat(activeSummary?.export_format ?? "both");
    setExportOpen(true);
  }

  async function handleApproveAndExport(e: React.FormEvent) {
    e.preventDefault();
    if (!activeSummary || !labelSafetyChecked) return;
    setExporting(true);
    setExportError(null);
    try {
      const res = await apiClient.POST("/api/v1/vra-prescriptions/{prescription_id}/export", {
        params: { path: { prescription_id: activeSummary.id } },
        body: {
          export_format: exportFormat,
          label_safety_acknowledged: labelSafetyChecked,
        },
      });
      if (res.data) {
        setExportOpen(false);
        await reloadPrescriptions(activeSummary.id);
      } else {
        setExportError(extractErrorMessage(res.error, te("exportErrorFallback")));
      }
    } finally {
      setExporting(false);
    }
  }

  async function handleDownload(artifact: "shapefile" | "isoxml") {
    if (!activeSummary) return;
    setErrorMsg(null);
    const res = await apiClient.GET("/api/v1/vra-prescriptions/{prescription_id}/download", {
      params: {
        path: { prescription_id: activeSummary.id },
        query: { artifact },
      },
    });
    if (res.data) {
      window.open(res.data.download_url, "_blank", "noopener,noreferrer");
    } else {
      setErrorMsg(extractErrorMessage(res.error, te("downloadErrorFallback")));
    }
  }

  async function handleCopySha(sha: string) {
    try {
      await navigator.clipboard.writeText(sha);
      setCopiedSha(sha);
      window.setTimeout(() => setCopiedSha(null), 1500);
    } catch {
      // Clipboard API unavailable in non-HTTPS contexts
    }
  }

  async function handleArchive() {
    if (!activeSummary) return;
    setArchiving(true);
    try {
      const res = await apiClient.DELETE("/api/v1/vra-prescriptions/{prescription_id}", {
        params: { path: { prescription_id: activeSummary.id } },
      });
      if (res.data?.archived) {
        setArchiveConfirmOpen(false);
        onPreviewVraRatesOnMap?.(null);
        setDetailRes(null);
        await reloadPrescriptions(null);
      } else {
        setErrorMsg(extractErrorMessage(res.error, tv("archiveErrorFallback")));
      }
    } finally {
      setArchiving(false);
    }
  }

  const isLoading = loadedParcelId !== parcel.id;
  const panelStatus: DataPanelStatus = isLoading
    ? "loading"
    : errorMsg && items.length === 0
      ? "error"
      : items.length === 0
        ? "empty"
        : "ready";

  return (
    <div className="space-y-3.5" data-testid="vra-prescriptions-panel">
      {/* Header */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
              {tv("title")}
            </h3>
            {isPendingExport && activeSummary ? (
              <AsyncJobPill
                status={activeSummary.status === "exporting" ? "running" : "queued"}
              />
            ) : null}
          </div>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{tv("subtitle")}</p>
        </div>

        {canWriteOperations ? (
          <Button
            type="button"
            variant="primary"
            size="sm"
            disabled={readyZoneMaps.length === 0}
            onClick={() => setCreateOpen(true)}
            className="shrink-0"
          >
            <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            <span>{tv("createButton")}</span>
          </Button>
        ) : null}
      </div>

      {!canWriteOperations ? <InlineAlert variant="info">{tv("readOnlyHint")}</InlineAlert> : null}

      {canWriteOperations && readyZoneMaps.length === 0 ? (
        <InlineAlert variant="info">{tv("noReadyZoneMapHint")}</InlineAlert>
      ) : null}

      {errorMsg && items.length > 0 ? <InlineAlert variant="error">{errorMsg}</InlineAlert> : null}
      {actionNotice ? <InlineAlert variant="info">{actionNotice}</InlineAlert> : null}

      <DataPanel
        status={panelStatus}
        emptyTitle={tv("emptyTitle")}
        emptyDescription={tv("emptyBody")}
        errorMessage={errorMsg}
        requestId={requestId}
        onRetry={() => void reloadPrescriptions(selectedId)}
      >
        {activeSummary && scopedDetailRes ? (
          <div className="space-y-3.5">
            {/* Selector + Map Preview Toggle + Archive */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-2.5 text-xs">
              {items.length > 1 ? (
                <select
                  aria-label={tv("selectorLabel")}
                  value={activeSummary.id}
                  onChange={(e) => {
                    onPreviewVraRatesOnMap?.(null);
                    setSelectedId(e.target.value);
                  }}
                  className="h-8 min-w-0 flex-1 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs font-medium text-(--lg-ink-primary)"
                >
                  {items.map((rx) => (
                    <option key={rx.id} value={rx.id}>
                      {rx.title} ({tv(`statuses.${rx.status}`)})
                    </option>
                  ))}
                </select>
              ) : (
                <div className="flex min-w-0 flex-1 items-center gap-1.5">
                  <FileSpreadsheet
                    className="h-3.5 w-3.5 shrink-0 text-(--lg-pine)"
                    strokeWidth={1.75}
                    aria-hidden="true"
                  />
                  <span className="truncate font-semibold text-(--lg-ink-primary)">
                    {activeSummary.title}
                  </span>
                </div>
              )}

              <div className="flex items-center gap-1.5">
                {onPreviewVraRatesOnMap ? (
                  <button
                    type="button"
                    onClick={() =>
                      onPreviewVraRatesOnMap(
                        isMapPreviewActive ? null : scopedDetailRes.data.feature_collection,
                      )
                    }
                    aria-pressed={isMapPreviewActive}
                    className={`inline-flex h-8 items-center gap-1 rounded-[8px] border px-2.5 text-[11px] font-medium transition-colors duration-150 ${
                      isMapPreviewActive
                        ? "border-(--lg-pine) bg-(--lg-pine-soft) text-(--lg-pine)"
                        : "border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)"
                    }`}
                  >
                    {isMapPreviewActive ? (
                      <Eye className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                    ) : (
                      <EyeOff className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                    )}
                    <span>
                      {isMapPreviewActive ? tv("previewRatesActive") : tv("previewRatesOnMap")}
                    </span>
                  </button>
                ) : null}

                {canWriteOperations ? (
                  <button
                    type="button"
                    onClick={() => setArchiveConfirmOpen(true)}
                    aria-label={tv("archiveButton")}
                    className="inline-flex h-8 items-center gap-1 rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-2 text-[11px] font-medium text-(--lg-destructive) hover:bg-(--lg-surface-muted)"
                  >
                    <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                  </button>
                ) : null}
              </div>
            </div>

            {/* Metadata + Provenance Card */}
            <div className="overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface) text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <EpistemicBadge
                    badge={
                      scopedDetailRes.provenance.epistemic_badge === "INSUFFICIENT_INPUTS"
                        ? "INSUFFICIENT_INPUTS"
                        : "ESTIMATED"
                    }
                  />
                  <Badge variant={activeSummary.status === "ready" ? "pine" : "neutral"}>
                    {tv(`statuses.${activeSummary.status}`)}
                  </Badge>
                  {activeSummary.effective_native_resolution_m === 20 ? (
                    <span
                      data-testid="vra-20m-native-pill"
                      className="tabular-data rounded-full border border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) px-2 py-0.5 text-[10px] font-semibold text-(--lg-badge-estimated-text)"
                    >
                      {tv("native20mBadge")}
                    </span>
                  ) : null}
                </div>

                <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                  {tv("assignedZonesCount", {
                    assigned: activeSummary.assigned_zone_count,
                    total: activeSummary.total_zone_count,
                  })}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2 border-t border-(--lg-border) px-3.5 py-2.5">
                <div>
                  <div className="text-[11px] text-(--lg-ink-muted)">
                    {tv(`operations.${activeSummary.operation_type}`)}
                  </div>
                  <div className="font-semibold text-(--lg-ink-primary)">
                    {activeSummary.product_name}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-(--lg-ink-muted)">{tv("totalAreaLabel")}</div>
                  <div className="tabular-data font-semibold text-(--lg-ink-primary)">
                    {formatArea(Number(activeSummary.total_area_ha), preferredUnits)}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-(--lg-ink-muted)">{tv("outOfZoneLabel")}</div>
                  <div className="tabular-data font-medium text-(--lg-ink-primary)">
                    {String(activeSummary.default_out_of_zone_rate)} {activeSummary.rate_unit_label}
                  </div>
                </div>
                <div>
                  <div className="text-[11px] text-(--lg-ink-muted)">{tv("maxCapLabel")}</div>
                  <div className="tabular-data font-medium text-(--lg-ink-primary)">
                    {activeSummary.max_allowed_rate !== null &&
                    activeSummary.max_allowed_rate !== undefined
                      ? `${activeSummary.max_allowed_rate} ${activeSummary.rate_unit_label}`
                      : "—"}
                  </div>
                </div>
              </div>

              <ProvenanceStrip provenance={normalizeProvenance(scopedDetailRes.provenance)} />
            </div>

            {/* Live Phase 13 Inventory Sanity Check */}
            <VraInventorySanityCard
              inventoryCheck={scopedDetailRes.data.inventory_check}
              weightedAvgRate={
                activeSummary.weighted_avg_rate !== null &&
                activeSummary.weighted_avg_rate !== undefined
                  ? String(activeSummary.weighted_avg_rate)
                  : null
              }
              rateUnitLabel={activeSummary.rate_unit_label}
            />

            {/* Lock / Reopen / Clone Banner */}
            {isLocked ? (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3 text-xs">
                <div className="flex min-w-0 items-start gap-2 text-(--lg-ink-secondary)">
                  <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                  <span>{tv("lockedBanner")}</span>
                </div>
                {canWriteOperations && activeSummary.status === "ready" ? (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Button
                      type="button"
                      variant="primary"
                      size="sm"
                      disabled={cloning || reopening}
                      onClick={() => void handleCloneAsDraft()}
                    >
                      <Copy className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                      <span>{cloning ? tv("cloningButton") : tv("cloneButton")}</span>
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={reopening || cloning}
                      onClick={() => void handleReopenDraft()}
                    >
                      <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                      <span>{reopening ? tv("reopeningDraft") : tv("reopenDraftButton")}</span>
                    </Button>
                  </div>
                ) : null}
              </div>
            ) : null}

            {/* Failed / Expired Error Alert & Non-Destructive Clone */}
            {activeSummary.status === "failed" && activeSummary.error_message ? (
              <InlineAlert variant="error">{activeSummary.error_message}</InlineAlert>
            ) : null}
            {activeSummary.status === "expired" ? (
              <InlineAlert variant="info">{te("expiredNotice")}</InlineAlert>
            ) : null}
            {canWriteOperations &&
            (activeSummary.status === "expired" || activeSummary.status === "failed") ? (
              <div className="flex flex-wrap items-center justify-end gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={cloning}
                  onClick={() => void handleCloneAsDraft()}
                >
                  <Copy className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                  <span>{cloning ? tv("cloningButton") : tv("cloneButton")}</span>
                </Button>
              </div>
            ) : null}

            {/* Per-Zone Human-in-the-Loop Rate Editor */}
            <section className="space-y-2 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-display font-semibold text-(--lg-ink-primary)">
                  {tv("colRate", { unit: activeSummary.rate_unit_label })}
                </span>
                {isEditable ? (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={savingRates}
                    onClick={() => void handleSaveZoneRates()}
                  >
                    {savingRates ? tv("savingRates") : tv("saveRatesButton")}
                  </Button>
                ) : null}
              </div>

              {!allRatesEntered && isEditable ? (
                <InlineAlert variant="info">{tv("incompleteRatesWarning")}</InlineAlert>
              ) : null}

              <div className="space-y-2">
                {zoneRates.map((zr) => {
                  const highlighted = highlightedZoneId === zr.id;
                  const draftRate = draftRates[zr.id] ?? "";
                  return (
                    <div
                      key={zr.id}
                      onMouseEnter={() => onHoverZone?.(zr.id)}
                      onMouseLeave={() => onHoverZone?.(null)}
                      className={`rounded-[10px] border p-2.5 transition-colors duration-150 ${
                        highlighted
                          ? "border-(--lg-pine) bg-(--lg-pine-soft)"
                          : "border-(--lg-border) bg-(--lg-canvas)"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex min-w-0 items-center gap-2">
                          <span
                            aria-hidden="true"
                            style={{ backgroundColor: zr.color_hex }}
                            className="h-3 w-3 shrink-0 rounded-[4px] border border-[rgba(20,28,22,0.2)]"
                          />
                          <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                            {zr.zone_code}
                          </span>
                          <span className="truncate text-(--lg-ink-secondary)">{zr.zone_label}</span>
                        </div>
                        <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                          {Number(zr.area_ha).toFixed(2)} ha
                        </span>
                      </div>

                      {isEditable ? (
                        <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                          <Input
                            type="number"
                            min="0"
                            step="any"
                            aria-label={`${zr.zone_code} rate`}
                            value={draftRate}
                            onChange={(e) =>
                              setDraftRates((prev) => ({ ...prev, [zr.id]: e.target.value }))
                            }
                            placeholder={`${tv("rateInputPlaceholder")} (${activeSummary.rate_unit_label})`}
                          />
                          <Input
                            value={draftRationales[zr.id] ?? ""}
                            onChange={(e) =>
                              setDraftRationales((prev) => ({ ...prev, [zr.id]: e.target.value }))
                            }
                            placeholder={tv("rationalePlaceholder")}
                          />
                        </div>
                      ) : (
                        <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                          <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                            {zr.target_rate_per_ha !== null && zr.target_rate_per_ha !== undefined
                              ? `${zr.target_rate_per_ha} ${activeSummary.rate_unit_label}`
                              : tv("unassignedRate")}
                          </span>
                          <span className="tabular-data text-(--lg-ink-secondary)">
                            {zr.zone_total_quantity !== null && zr.zone_total_quantity !== undefined
                              ? `${zr.zone_total_quantity} ${activeSummary.total_product_unit}`
                              : "—"}
                          </span>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>

              {canWriteOperations && activeSummary.status !== "ready" && !isPendingExport ? (
                <div className="pt-1">
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    className="w-full"
                    disabled={
                      activeSummary.assigned_zone_count < activeSummary.total_zone_count ||
                      activeSummary.total_zone_count === 0
                    }
                    onClick={openExportModal}
                  >
                    {tv("approveExportButton")}
                  </Button>
                </div>
              ) : null}
            </section>

            {/* Tractor Controller Presigned Downloads */}
            {activeSummary.status === "ready" &&
            (activeSummary.shapefile_ready || activeSummary.isoxml_ready) ? (
              <section
                data-testid="vra-downloads-card"
                className="space-y-2.5 rounded-[12px] border border-(--lg-badge-measured-border) bg-(--lg-surface) p-3.5 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-display font-semibold text-(--lg-ink-primary)">
                    {te("downloadsHeading")}
                  </span>
                  {activeSummary.expires_at ? (
                    <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                      {te("expiresLabel", { date: activeSummary.expires_at.slice(0, 10) })}
                    </span>
                  ) : null}
                </div>

                {activeSummary.shapefile_ready ? (
                  <div className="space-y-1 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        onClick={() => void handleDownload("shapefile")}
                      >
                        <Download className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                        <span>{te("downloadShapefile")}</span>
                      </Button>
                      <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                        {(activeSummary.shapefile_byte_size / 1024).toFixed(1)} KB
                      </span>
                    </div>
                    {activeSummary.shapefile_sha256 ? (
                      <div className="flex items-center justify-between gap-2 pt-1 text-[10px] text-(--lg-ink-secondary)">
                        <span className="tabular-data min-w-0 flex-1 truncate">
                          SHA-256: {activeSummary.shapefile_sha256}
                        </span>
                        <button
                          type="button"
                          onClick={() => void handleCopySha(activeSummary.shapefile_sha256!)}
                          className="inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 font-medium text-(--lg-pine) hover:bg-(--lg-surface-muted)"
                        >
                          {copiedSha === activeSummary.shapefile_sha256 ? (
                            <Check className="h-3 w-3" strokeWidth={2} aria-hidden="true" />
                          ) : (
                            <Copy className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                          )}
                          <span>
                            {copiedSha === activeSummary.shapefile_sha256
                              ? te("copiedSha256")
                              : te("copySha256")}
                          </span>
                        </button>
                      </div>
                    ) : null}
                  </div>
                ) : null}

                {activeSummary.isoxml_ready ? (
                  <div className="space-y-1 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <Button
                        type="button"
                        variant="primary"
                        size="sm"
                        onClick={() => void handleDownload("isoxml")}
                      >
                        <Download className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                        <span>{te("downloadIsoxml")}</span>
                      </Button>
                      <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                        {(activeSummary.isoxml_byte_size / 1024).toFixed(1)} KB
                      </span>
                    </div>
                    {activeSummary.isoxml_sha256 ? (
                      <div className="flex items-center justify-between gap-2 pt-1 text-[10px] text-(--lg-ink-secondary)">
                        <span className="tabular-data min-w-0 flex-1 truncate">
                          SHA-256: {activeSummary.isoxml_sha256}
                        </span>
                        <button
                          type="button"
                          onClick={() => void handleCopySha(activeSummary.isoxml_sha256!)}
                          className="inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 font-medium text-(--lg-pine) hover:bg-(--lg-surface-muted)"
                        >
                          {copiedSha === activeSummary.isoxml_sha256 ? (
                            <Check className="h-3 w-3" strokeWidth={2} aria-hidden="true" />
                          ) : (
                            <Copy className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                          )}
                          <span>
                            {copiedSha === activeSummary.isoxml_sha256
                              ? te("copiedSha256")
                              : te("copySha256")}
                          </span>
                        </button>
                      </div>
                    ) : null}
                  </div>
                ) : null}
              </section>
            ) : null}
          </div>
        ) : null}
      </DataPanel>

      {/* Create Draft Dialog */}
      <VraPrescriptionDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        farmId={parcel.farm_id}
        parcelId={parcel.id}
        readyZoneMaps={readyZoneMaps}
        defaultZoneMapId={defaultZoneMapId}
        onCreated={(created) => {
          setSelectedId(created.data.prescription.id);
          setDetailRes(created);
          syncDraftsFromDetail(created);
          void reloadPrescriptions(created.data.prescription.id);
        }}
      />

      {/* Approve & Export Modal (with mandatory unchecked label-compliance checkbox!) */}
      <DialogPrimitive.Root open={exportOpen} onOpenChange={setExportOpen}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
          <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] max-h-[90vh] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-4 text-xs text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none sm:p-6">
            <div className="flex items-start justify-between gap-3">
              <div>
                <DialogPrimitive.Title className="font-display text-base font-semibold text-(--lg-ink-primary)">
                  {te("dialogTitle")}
                </DialogPrimitive.Title>
                <DialogPrimitive.Description className="mt-1 text-xs leading-relaxed text-(--lg-ink-secondary)">
                  {te("dialogSubtitle")}
                </DialogPrimitive.Description>
              </div>
              <DialogPrimitive.Close
                aria-label={tc("close")}
                className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.75} />
              </DialogPrimitive.Close>
            </div>

            <form onSubmit={(e) => void handleApproveAndExport(e)} className="mt-4 space-y-3.5">
              {exportError ? <InlineAlert variant="error">{exportError}</InlineAlert> : null}

              <div>
                <label
                  htmlFor="vra-export-format"
                  className="mb-1 block font-medium text-(--lg-ink-secondary)"
                >
                  {te("formatLabel")}
                </label>
                <select
                  id="vra-export-format"
                  value={exportFormat}
                  onChange={(e) => setExportFormat(e.target.value as VraExportFormat)}
                  className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  <option value="both">{te("formats.both")}</option>
                  <option value="shapefile_zip">{te("formats.shapefile_zip")}</option>
                  <option value="isoxml_zip">{te("formats.isoxml_zip")}</option>
                </select>
              </div>

              <label className="flex items-start gap-2 rounded-[10px] border border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) p-3 text-[11px] leading-relaxed text-(--lg-badge-estimated-text)">
                <input
                  type="checkbox"
                  checked={labelSafetyChecked}
                  onChange={(e) => setLabelSafetyChecked(e.target.checked)}
                  className="mt-0.5 h-4 w-4 shrink-0 accent-(--lg-pine)"
                />
                <span>{te("checkboxLabel")}</span>
              </label>

              <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => setExportOpen(false)}
                  disabled={exporting}
                >
                  {tc("cancel")}
                </Button>
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  disabled={!labelSafetyChecked || exporting}
                >
                  {exporting ? te("submittingButton") : te("confirmButton")}
                </Button>
              </div>
            </form>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>

      {/* Archive Confirm Dialog */}
      <ConfirmDialog
        open={archiveConfirmOpen}
        onOpenChange={setArchiveConfirmOpen}
        title={tv("archiveConfirmTitle", { title: activeSummary?.title ?? "" })}
        description={tv("archiveConfirmBody")}
        confirmLabel={tv("archiveConfirmAction")}
        variant="destructive"
        loading={archiving}
        onConfirm={handleArchive}
      />
    </div>
  );
}
