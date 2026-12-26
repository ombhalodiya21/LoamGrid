// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { Droplets, Plus, ShieldAlert, Trash2, Wrench, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ApplicationLogResponse,
  type ApplicationLogSchema,
  type InputCatalogItemSchema,
  type InventoryLotSchema,
  type MeasurementUnit,
  type OperationType,
  type ParcelSummary,
  type SeasonSummary,
} from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import { formatCurrency, formatUtcTimestamp, parseDecimalNumber } from "@/lib/utils";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface ApplicationLogPanelProps {
  parcels: ParcelSummary[];
  fixedParcelId?: string;
  seasonsByParcel?: Record<string, SeasonSummary[]>;
  catalogItems: InputCatalogItemSchema[];
  lots: InventoryLotSchema[];
  applications: ApplicationLogSchema[];
  provenance?: ApplicationLogResponse["provenance"] | null;
  canWriteOperations: boolean;
  onChanged: () => void;
  externalDialogOpen?: boolean;
  onExternalDialogOpenChange?: (open: boolean) => void;
}

const OPERATION_TYPES: readonly OperationType[] = [
  "fertilization",
  "spraying",
  "irrigation",
  "seeding",
  "tillage",
  "amendment",
  "other",
];

const MEASUREMENT_UNITS: readonly MeasurementUnit[] = [
  "kg",
  "g",
  "l",
  "ml",
  "m3",
  "mm",
  "bag",
  "unit",
];

export function computePreviewIrrigationMm(
  quantityStr: string,
  unit: MeasurementUnit,
  areaStr: string,
): number | null {
  const qty = Number.parseFloat(quantityStr);
  const area = Number.parseFloat(areaStr);
  if (!Number.isFinite(qty) || qty <= 0 || !Number.isFinite(area) || area <= 0) {
    return null;
  }
  if (unit === "mm") return qty;
  if (unit === "m3") return qty / (area * 10);
  if (unit === "l") return qty / (area * 10_000);
  return null;
}

function addDaysIso(dateStr: string, days: number): string {
  const base = new Date(`${dateStr}T00:00:00Z`);
  if (Number.isNaN(base.getTime())) return dateStr;
  base.setUTCDate(base.getUTCDate() + days);
  return base.toISOString().slice(0, 10);
}

function addHoursIso(isoStr: string, hours: number): string {
  const base = new Date(isoStr);
  if (Number.isNaN(base.getTime())) return isoStr;
  base.setTime(base.getTime() + hours * 3_600_000);
  return formatUtcTimestamp(base.toISOString());
}

export function ApplicationLogPanel({
  parcels,
  fixedParcelId,
  seasonsByParcel = {},
  catalogItems,
  lots,
  applications,
  provenance,
  canWriteOperations,
  onChanged,
  externalDialogOpen,
  onExternalDialogOpenChange,
}: ApplicationLogPanelProps) {
  const t = useTranslations("applications");
  const tCat = useTranslations("catalog");
  const tc = useTranslations("common");

  const [internalOpen, setInternalOpen] = React.useState(false);
  const dialogOpen = externalDialogOpen !== undefined ? externalDialogOpen : internalOpen;
  const setDialogOpen = onExternalDialogOpenChange ?? setInternalOpen;

  const [typeFilter, setTypeFilter] = React.useState<string>("all");
  const [parcelId, setParcelId] = React.useState<string>(fixedParcelId ?? "");
  const [seasonIdOverride, setSeasonIdOverride] = React.useState<string | null>(null);
  const [operationType, setOperationType] = React.useState<OperationType>("fertilization");
  const [inputItemId, setInputItemId] = React.useState<string>("");
  const [lotId, setLotId] = React.useState<string>("");
  const [appliedAtLocal, setAppliedAtLocal] = React.useState<string>("2026-06-15T08:00");
  const [quantityTotal, setQuantityTotal] = React.useState<string>("");
  const [unit, setUnit] = React.useState<MeasurementUnit>("kg");
  const [areaTreated, setAreaTreated] = React.useState<string>("");
  const [autoRecordCost, setAutoRecordCost] = React.useState<boolean>(true);
  const [notes, setNotes] = React.useState<string>("");
  const [submitting, setSubmitting] = React.useState(false);
  const [formError, setFormError] = React.useState<string | null>(null);

  const [archiveTarget, setArchiveTarget] = React.useState<ApplicationLogSchema | null>(null);
  const [archiving, setArchiving] = React.useState(false);
  const [actionError, setActionError] = React.useState<string | null>(null);

  const effectiveParcelId = fixedParcelId ?? (parcelId || parcels[0]?.id || "");
  const selectedParcel = parcels.find((p) => p.id === effectiveParcelId) ?? null;
  const effectiveAreaStr = areaTreated || (selectedParcel ? selectedParcel.area_ha.toFixed(4) : "");
  const availableSeasons = seasonsByParcel[effectiveParcelId] ?? [];
  const activeSeasonDefaultId =
    availableSeasons.find((s) => s.status === "active")?.id ?? "";
  const effectiveSeasonId =
    seasonIdOverride !== null ? seasonIdOverride : activeSeasonDefaultId;

  const selectedLot = lots.find((l) => l.id === lotId) ?? null;
  const resolvedInputId = selectedLot ? selectedLot.input_item_id : inputItemId;
  const selectedInput = catalogItems.find((i) => i.id === resolvedInputId) ?? null;
  const effectiveUnit: MeasurementUnit = selectedLot
    ? selectedLot.input_item_unit
    : (selectedInput && !quantityTotal ? selectedInput.unit : unit);

  const matchingLots = React.useMemo(() => {
    const activeLots = lots.filter((l) => (parseDecimalNumber(l.quantity_remaining) ?? 0) > 0);
    if (!inputItemId) return activeLots;
    return activeLots.filter((l) => l.input_item_id === inputItemId);
  }, [lots, inputItemId]);

  const filteredApplications = React.useMemo(() => {
    if (typeFilter === "all") return applications;
    return applications.filter((a) => a.operation_type === typeFilter);
  }, [applications, typeFilter]);

  const previewRatePerHa = React.useMemo(() => {
    if (effectiveUnit === "mm") return null;
    const qty = Number.parseFloat(quantityTotal);
    const area = Number.parseFloat(effectiveAreaStr);
    if (!Number.isFinite(qty) || qty <= 0 || !Number.isFinite(area) || area <= 0) return null;
    return qty / area;
  }, [quantityTotal, effectiveAreaStr, effectiveUnit]);

  const previewAutoCost = React.useMemo(() => {
    if (!autoRecordCost || !selectedLot || selectedLot.unit_cost === null) return null;
    const qty = Number.parseFloat(quantityTotal);
    const uCost = parseDecimalNumber(selectedLot.unit_cost);
    if (!Number.isFinite(qty) || qty <= 0 || uCost === null) return null;
    return {
      amount: qty * uCost,
      currency: selectedLot.currency_code,
    };
  }, [autoRecordCost, selectedLot, quantityTotal]);

  const previewIrrigationMm = React.useMemo(() => {
    if (operationType !== "irrigation") return null;
    return computePreviewIrrigationMm(quantityTotal, effectiveUnit, effectiveAreaStr);
  }, [operationType, quantityTotal, effectiveUnit, effectiveAreaStr]);

  const appliedIsoUtc = React.useMemo(() => {
    const trimmed = appliedAtLocal.trim();
    if (!trimmed) return "";
    return trimmed.endsWith("Z") ? trimmed : `${trimmed}:00Z`;
  }, [appliedAtLocal]);

  const previewSafeHarvestDate = React.useMemo(() => {
    if (!selectedInput?.phi_days || selectedInput.phi_days <= 0 || !appliedAtLocal) return null;
    return addDaysIso(appliedAtLocal.slice(0, 10), selectedInput.phi_days);
  }, [selectedInput, appliedAtLocal]);

  const previewReentryAt = React.useMemo(() => {
    if (!selectedInput?.rei_hours || selectedInput.rei_hours <= 0 || !appliedIsoUtc) return null;
    return addHoursIso(appliedIsoUtc, selectedInput.rei_hours);
  }, [selectedInput, appliedIsoUtc]);

  function handleSelectInputItem(nextId: string) {
    setInputItemId(nextId);
    const found = catalogItems.find((i) => i.id === nextId);
    if (found) {
      setUnit(found.unit);
      if (selectedLot && selectedLot.input_item_id !== nextId) {
        setLotId("");
      }
    }
  }

  function handleSelectLot(nextLotId: string) {
    setLotId(nextLotId);
    const foundLot = lots.find((l) => l.id === nextLotId);
    if (foundLot) {
      setInputItemId(foundLot.input_item_id);
      setUnit(foundLot.input_item_unit);
    }
  }

  function handleOperationTypeChange(nextType: OperationType) {
    setOperationType(nextType);
    if (nextType === "irrigation" && !selectedLot && !selectedInput) {
      setUnit("mm");
    }
  }

  async function handleCreate(event: React.FormEvent) {
    event.preventDefault();
    if (!effectiveParcelId) return;
    setFormError(null);
    setSubmitting(true);

    try {
      const res = await apiClient.POST("/api/v1/parcels/{parcel_id}/applications", {
        params: { path: { parcel_id: effectiveParcelId } },
        body: {
          season_id: effectiveSeasonId || null,
          operation_type: operationType,
          input_item_id: resolvedInputId || null,
          inventory_lot_id: lotId || null,
          applied_at: appliedIsoUtc || new Date().toISOString(),
          quantity_total: quantityTotal.trim() ? quantityTotal.trim() : null,
          unit: quantityTotal.trim() ? effectiveUnit : null,
          area_treated_ha: effectiveAreaStr.trim() ? effectiveAreaStr.trim() : null,
          auto_record_cost: autoRecordCost,
          notes: notes.trim() || null,
        },
      });
      if (res.data) {
        setQuantityTotal("");
        setLotId("");
        setNotes("");
        setDialogOpen(false);
        onChanged();
        return;
      }
      setFormError(extractErrorMessage(res.error, t("saveErrorFallback")));
    } catch (err) {
      setFormError(extractErrorMessage(err, t("saveErrorFallback")));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleArchiveConfirm() {
    if (!archiveTarget) return;
    setArchiving(true);
    setActionError(null);
    try {
      const res = await apiClient.DELETE("/api/v1/applications/{application_id}", {
        params: { path: { application_id: archiveTarget.id } },
      });
      if (res.data) {
        setArchiveTarget(null);
        onChanged();
        return;
      }
      setActionError(extractErrorMessage(res.error, t("saveErrorFallback")));
      setArchiveTarget(null);
    } catch (err) {
      setActionError(extractErrorMessage(err, t("saveErrorFallback")));
      setArchiveTarget(null);
    } finally {
      setArchiving(false);
    }
  }

  return (
    <Card className="min-w-0 max-w-full overflow-hidden">
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle className="flex items-center gap-2">
              <Wrench className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              <span>{t("title")}</span>
            </CardTitle>
            {provenance ? <EpistemicBadge badge={provenance.epistemic_badge} /> : null}
          </div>
          <p className="mt-1 text-xs text-(--lg-ink-secondary)">{t("subtitle")}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label={t("typeFilterLabel")}
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="h-8 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
          >
            <option value="all">{t("allTypesOption")}</option>
            {OPERATION_TYPES.map((op) => (
              <option key={op} value={op}>
                {t(`types.${op}`)}
              </option>
            ))}
          </select>

          {canWriteOperations ? (
            <Button
              variant="primary"
              size="sm"
              disabled={parcels.length === 0}
              onClick={() => setDialogOpen(true)}
            >
              <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              {t("addButton")}
            </Button>
          ) : null}
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        {actionError ? <InlineAlert variant="error">{actionError}</InlineAlert> : null}

        {filteredApplications.length === 0 ? (
          <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-4 text-xs">
            <div className="font-semibold text-(--lg-ink-primary)">{t("emptyTitle")}</div>
            <p className="mt-1 text-(--lg-ink-secondary)">{t("emptyBody")}</p>
          </div>
        ) : (
          <div className="space-y-2.5">
            {filteredApplications.map((app) => (
              <div
                key={app.id}
                className="rounded-[10px] border border-(--lg-border) bg-(--lg-surface) p-3.5 text-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge variant="pine">{t(`types.${app.operation_type}`)}</Badge>
                      {app.parcel_name && !fixedParcelId ? (
                        <span className="font-semibold text-(--lg-ink-primary)">
                          {app.parcel_name}
                        </span>
                      ) : null}
                      {app.input_item_name ? (
                        <span className="font-medium text-(--lg-ink-primary)">
                          · {app.input_item_name}
                        </span>
                      ) : null}
                      {app.inventory_batch_code ? (
                        <Badge variant="neutral">
                          <span className="tabular-data">{app.inventory_batch_code}</span>
                        </Badge>
                      ) : null}
                      {app.irrigation_mm !== null && app.irrigation_mm !== undefined ? (
                        <Badge variant="pine">
                          <Droplets className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                          <span className="tabular-data">
                            {t("irrigationMmBadge", {
                              mm: Number(app.irrigation_mm).toFixed(1),
                            })}
                          </span>
                        </Badge>
                      ) : null}
                      {app.auto_cost_entry_id ? (
                        <Badge variant="neutral">{t("autoCostBadge")}</Badge>
                      ) : null}
                    </div>

                    <div className="tabular-data flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-(--lg-ink-muted)">
                      <span>{formatUtcTimestamp(app.applied_at)}</span>
                      {app.quantity_total && app.unit ? (
                        <span>
                          {Number(app.quantity_total).toFixed(2)} {tCat(`units.${app.unit}`)} ·{" "}
                          {Number(app.area_treated_ha).toFixed(2)} ha
                          {app.rate_per_ha
                            ? ` (${Number(app.rate_per_ha).toFixed(2)} ${tCat(`units.${app.unit}`)}/ha)`
                            : ""}
                        </span>
                      ) : (
                        <span>{Number(app.area_treated_ha).toFixed(2)} ha</span>
                      )}
                    </div>
                  </div>

                  {canWriteOperations ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setArchiveTarget(app)}
                      className="h-7 px-2 text-[11px] text-(--lg-destructive)"
                    >
                      <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                      {t("archiveButton")}
                    </Button>
                  ) : null}
                </div>

                {app.earliest_safe_harvest_date || app.earliest_reentry_at ? (
                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5 rounded-[8px] border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-2.5 py-1.5 text-[11px] text-(--lg-badge-provisional-text)">
                    <ShieldAlert className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                    {app.earliest_safe_harvest_date ? (
                      <span className="tabular-data font-medium">
                        {t("safeHarvestPill", { date: app.earliest_safe_harvest_date })}
                      </span>
                    ) : null}
                    {app.earliest_reentry_at ? (
                      <span className="tabular-data font-medium">
                        · {t("reentryPill", { time: formatUtcTimestamp(app.earliest_reentry_at) })}
                      </span>
                    ) : null}
                  </div>
                ) : null}

                {app.notes ? (
                  <p className="mt-2 text-(--lg-ink-secondary)">{app.notes}</p>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </CardContent>

      {provenance ? <ProvenanceStrip provenance={normalizeProvenance(provenance)} /> : null}

      {/* Log Application Dialog */}
      <DialogPrimitive.Root open={dialogOpen} onOpenChange={(o) => !submitting && setDialogOpen(o)}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
          <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 shadow-(--lg-overlay-shadow) outline-none">
            <div className="flex items-start justify-between gap-3">
              <DialogPrimitive.Title className="font-display text-base font-semibold text-(--lg-ink-primary)">
                {t("dialogTitle")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Close
                disabled={submitting}
                aria-label={tc("close")}
                className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.75} />
              </DialogPrimitive.Close>
            </div>

            <form onSubmit={(e) => void handleCreate(e)} className="mt-4 space-y-3">
              {formError ? <InlineAlert variant="error">{formError}</InlineAlert> : null}

              {!fixedParcelId ? (
                <FormField label={t("parcelLabel")} htmlFor="app-parcel" required>
                  <select
                    id="app-parcel"
                    value={effectiveParcelId}
                    onChange={(e) => {
                      setParcelId(e.target.value);
                      setAreaTreated("");
                      setSeasonIdOverride(null);
                    }}
                    className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-sm text-(--lg-ink-primary)"
                  >
                    {parcels.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.area_ha.toFixed(2)} ha)
                      </option>
                    ))}
                  </select>
                </FormField>
              ) : null}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={t("operationTypeLabel")} htmlFor="app-type" required>
                  <select
                    id="app-type"
                    value={operationType}
                    onChange={(e) => handleOperationTypeChange(e.target.value as OperationType)}
                    className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-sm text-(--lg-ink-primary)"
                  >
                    {OPERATION_TYPES.map((op) => (
                      <option key={op} value={op}>
                        {t(`types.${op}`)}
                      </option>
                    ))}
                  </select>
                </FormField>

                <FormField label={t("seasonLabel")} htmlFor="app-season">
                  <select
                    id="app-season"
                    value={effectiveSeasonId}
                    onChange={(e) => setSeasonIdOverride(e.target.value)}
                    className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-sm text-(--lg-ink-primary)"
                  >
                    <option value="">{t("noSeasonOption")}</option>
                    {availableSeasons.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.season_year} · {s.crop_name}
                      </option>
                    ))}
                  </select>
                </FormField>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={t("inputItemLabel")} htmlFor="app-input">
                  <select
                    id="app-input"
                    value={resolvedInputId}
                    onChange={(e) => handleSelectInputItem(e.target.value)}
                    className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-sm text-(--lg-ink-primary)"
                  >
                    <option value="">{t("noInputOption")}</option>
                    {catalogItems.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name} ({tCat(`units.${item.unit}`)})
                      </option>
                    ))}
                  </select>
                </FormField>

                <FormField label={t("lotLabel")} htmlFor="app-lot">
                  <select
                    id="app-lot"
                    value={lotId}
                    onChange={(e) => handleSelectLot(e.target.value)}
                    className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-sm text-(--lg-ink-primary)"
                  >
                    <option value="">{t("noLotOption")}</option>
                    {matchingLots.map((lot) => (
                      <option key={lot.id} value={lot.id}>
                        {lot.batch_code} · {lot.input_item_name} (
                        {Number(lot.quantity_remaining).toFixed(2)}{" "}
                        {tCat(`units.${lot.input_item_unit}`)})
                      </option>
                    ))}
                  </select>
                </FormField>
              </div>

              {selectedLot ? (
                <div className="tabular-data rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3 py-2 text-xs text-(--lg-ink-secondary)">
                  {t("lotRemainingHint", {
                    remaining: Number(selectedLot.quantity_remaining).toFixed(2),
                    unit: tCat(`units.${selectedLot.input_item_unit}`),
                  })}
                </div>
              ) : null}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <FormField label={t("quantityLabel")} htmlFor="app-qty">
                  <Input
                    id="app-qty"
                    type="number"
                    step="0.0001"
                    min="0.0001"
                    value={quantityTotal}
                    onChange={(e) => setQuantityTotal(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>

                <FormField label={t("unitLabel")} htmlFor="app-unit">
                  <select
                    id="app-unit"
                    value={effectiveUnit}
                    disabled={Boolean(selectedLot)}
                    onChange={(e) => setUnit(e.target.value as MeasurementUnit)}
                    className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-sm text-(--lg-ink-primary) disabled:opacity-60"
                  >
                    {MEASUREMENT_UNITS.map((u) => (
                      <option key={u} value={u}>
                        {tCat(`units.${u}`)}
                      </option>
                    ))}
                  </select>
                </FormField>

                <FormField label={t("areaTreatedLabel")} htmlFor="app-area" required>
                  <Input
                    id="app-area"
                    type="number"
                    step="0.0001"
                    min="0.0001"
                    required
                    value={effectiveAreaStr}
                    onChange={(e) => setAreaTreated(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
              </div>

              {previewRatePerHa !== null || previewAutoCost !== null || previewIrrigationMm !== null ? (
                <div className="space-y-1 rounded-[8px] border border-(--lg-badge-measured-border) bg-(--lg-badge-measured-bg) px-3 py-2 text-xs text-(--lg-badge-measured-text)">
                  {previewRatePerHa !== null ? (
                    <div className="tabular-data font-medium">
                      {t("ratePreviewLabel", {
                        rate: previewRatePerHa.toFixed(2),
                        unit: tCat(`units.${effectiveUnit}`),
                      })}
                    </div>
                  ) : null}
                  {previewAutoCost !== null ? (
                    <div className="tabular-data font-medium">
                      {t("autoCostPreviewLabel", {
                        amount: formatCurrency(previewAutoCost.amount, previewAutoCost.currency),
                      })}
                    </div>
                  ) : null}
                  {previewIrrigationMm !== null ? (
                    <div className="tabular-data font-semibold">
                      {t("irrigationMmPreview", { mm: previewIrrigationMm.toFixed(1) })}
                    </div>
                  ) : null}
                </div>
              ) : null}

              {previewSafeHarvestDate || previewReentryAt ? (
                <div className="space-y-1 rounded-[8px] border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-3 py-2 text-xs text-(--lg-badge-provisional-text)">
                  <div className="font-semibold">{t("safetyPreviewHeading")}</div>
                  <div className="tabular-data flex flex-wrap gap-x-3 gap-y-1">
                    {previewSafeHarvestDate ? (
                      <span>{t("safeHarvestPill", { date: previewSafeHarvestDate })}</span>
                    ) : null}
                    {previewReentryAt ? (
                      <span>{t("reentryPill", { time: previewReentryAt })}</span>
                    ) : null}
                  </div>
                </div>
              ) : null}

              <FormField label={t("appliedAtLabel")} htmlFor="app-at" required>
                <Input
                  id="app-at"
                  type="datetime-local"
                  required
                  value={appliedAtLocal}
                  onChange={(e) => setAppliedAtLocal(e.target.value)}
                  className="tabular-data"
                />
              </FormField>

              {selectedLot && selectedLot.unit_cost !== null ? (
                <label className="flex items-center gap-2 text-xs text-(--lg-ink-primary)">
                  <input
                    type="checkbox"
                    checked={autoRecordCost}
                    onChange={(e) => setAutoRecordCost(e.target.checked)}
                    className="h-4 w-4 rounded border-(--lg-border-strong)"
                  />
                  <span>{t("autoRecordCostLabel")}</span>
                </label>
              ) : null}

              <FormField label={t("notesLabel")} htmlFor="app-notes">
                <Input id="app-notes" value={notes} onChange={(e) => setNotes(e.target.value)} />
              </FormField>

              <div className="flex justify-end gap-2 pt-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={submitting}
                  onClick={() => setDialogOpen(false)}
                >
                  {tc("cancel")}
                </Button>
                <Button type="submit" variant="primary" size="sm" disabled={submitting}>
                  {submitting ? t("savingButton") : t("saveButton")}
                </Button>
              </div>
            </form>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>

      <ConfirmDialog
        open={archiveTarget !== null}
        onOpenChange={(o) => !o && setArchiveTarget(null)}
        title={t("archiveTitle")}
        description={t("archiveBody")}
        confirmLabel={t("archiveButton")}
        variant="destructive"
        loading={archiving}
        onConfirm={handleArchiveConfirm}
      />
    </Card>
  );
}
