// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { AlertTriangle, Coins, Plus, Trash2, Wheat, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type CostCategory,
  type CostEntrySchema,
  type HarvestRecordSchema,
  type ParcelSummary,
  type SeasonSummary,
} from "@/lib/api/client";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { formatCurrency, formatYield } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export interface CostsAndHarvestsPanelProps {
  farmId: string;
  parcels: ParcelSummary[];
  seasonsByParcel?: Record<string, SeasonSummary[]>;
  costs: CostEntrySchema[];
  harvests: HarvestRecordSchema[];
  defaultCurrency?: string;
  preferredUnits: PreferredUnitSystem;
  canWriteParcels: boolean;
  onChanged: () => void;
}

const COST_CATEGORIES: readonly CostCategory[] = [
  "seed",
  "fertilizer",
  "crop_protection",
  "irrigation",
  "labor",
  "machinery",
  "fuel",
  "land_lease",
  "harvest_transport",
  "other",
];

export function CostsAndHarvestsPanel({
  farmId,
  parcels,
  seasonsByParcel = {},
  costs,
  harvests,
  defaultCurrency = "USD",
  preferredUnits,
  canWriteParcels,
  onChanged,
}: CostsAndHarvestsPanelProps) {
  const tCost = useTranslations("costs");
  const tHarv = useTranslations("harvests");
  const tc = useTranslations("common");

  const [activeTab, setActiveTab] = React.useState("costs");
  const [actionError, setActionError] = React.useState<string | null>(null);

  // Cost Dialog State
  const [costOpen, setCostOpen] = React.useState(false);
  const [costParcelId, setCostParcelId] = React.useState("");
  const [costCategory, setCostCategory] = React.useState<CostCategory>("labor");
  const [costDesc, setCostDesc] = React.useState("");
  const [costDate, setCostDate] = React.useState("2026-06-20");
  const [costAmount, setCostAmount] = React.useState("");
  const [costCurrency, setCostCurrency] = React.useState(defaultCurrency);
  const [costNotes, setCostNotes] = React.useState("");
  const [costSubmitting, setCostSubmitting] = React.useState(false);
  const [costFormError, setCostFormError] = React.useState<string | null>(null);

  // Harvest Dialog State
  const [harvOpen, setHarvOpen] = React.useState(false);
  const [harvParcelId, setHarvParcelId] = React.useState("");
  const [harvSeasonId, setHarvSeasonId] = React.useState("");
  const [harvDate, setHarvDate] = React.useState("2026-08-10");
  const [harvCrop, setHarvCrop] = React.useState("");
  const [harvArea, setHarvArea] = React.useState("");
  const [harvGrossKg, setHarvGrossKg] = React.useState("");
  const [harvMoisture, setHarvMoisture] = React.useState("");
  const [harvStdMoisture, setHarvStdMoisture] = React.useState("");
  const [harvPrice, setHarvPrice] = React.useState("");
  const [harvCurrency, setHarvCurrency] = React.useState(defaultCurrency);
  const [harvBuyer, setHarvBuyer] = React.useState("");
  const [harvNotes, setHarvNotes] = React.useState("");
  const [harvSubmitting, setHarvSubmitting] = React.useState(false);
  const [harvFormError, setHarvFormError] = React.useState<string | null>(null);

  const [archiveTarget, setArchiveTarget] = React.useState<
    | { kind: "cost"; row: CostEntrySchema }
    | { kind: "harvest"; row: HarvestRecordSchema }
    | null
  >(null);
  const [archiving, setArchiving] = React.useState(false);

  const effectiveHarvParcelId = harvParcelId || parcels[0]?.id || "";
  const selectedHarvParcel = parcels.find((p) => p.id === effectiveHarvParcelId) ?? null;
  const effectiveHarvArea =
    harvArea || (selectedHarvParcel ? selectedHarvParcel.area_ha.toFixed(4) : "");
  const availableHarvSeasons = seasonsByParcel[effectiveHarvParcelId] ?? [];

  const previewYieldTHa = React.useMemo(() => {
    const gross = Number.parseFloat(harvGrossKg);
    const area = Number.parseFloat(effectiveHarvArea);
    if (!Number.isFinite(gross) || gross <= 0 || !Number.isFinite(area) || area <= 0) return null;
    const mAct = Number.parseFloat(harvMoisture);
    const mStd = Number.parseFloat(harvStdMoisture);
    const effKg =
      Number.isFinite(mAct) && Number.isFinite(mStd) && mStd < 100
        ? (gross * (100 - mAct)) / (100 - mStd)
        : gross;
    return effKg / 1000 / area;
  }, [harvGrossKg, effectiveHarvArea, harvMoisture, harvStdMoisture]);

  async function handleCreateCost(event: React.FormEvent) {
    event.preventDefault();
    setCostFormError(null);
    setCostSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/costs", {
        params: { path: { farm_id: farmId } },
        body: {
          parcel_id: costParcelId || null,
          category: costCategory,
          description: costDesc.trim(),
          incurred_on: costDate,
          amount: costAmount.trim(),
          currency_code: costCurrency.trim().toUpperCase() || "USD",
          notes: costNotes.trim() || null,
        },
      });
      if (res.data) {
        setCostDesc("");
        setCostAmount("");
        setCostNotes("");
        setCostOpen(false);
        onChanged();
        return;
      }
      setCostFormError(extractErrorMessage(res.error, tCost("saveErrorFallback")));
    } catch (err) {
      setCostFormError(extractErrorMessage(err, tCost("saveErrorFallback")));
    } finally {
      setCostSubmitting(false);
    }
  }

  async function handleCreateHarvest(event: React.FormEvent) {
    event.preventDefault();
    if (!effectiveHarvParcelId) return;
    setHarvFormError(null);
    setHarvSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/parcels/{parcel_id}/harvests", {
        params: { path: { parcel_id: effectiveHarvParcelId } },
        body: {
          season_id: harvSeasonId || null,
          harvested_at: harvDate,
          crop_name: harvCrop.trim(),
          harvested_area_ha: effectiveHarvArea.trim() ? effectiveHarvArea.trim() : null,
          gross_quantity_kg: harvGrossKg.trim(),
          moisture_pct: harvMoisture.trim() ? harvMoisture.trim() : null,
          standard_moisture_pct: harvStdMoisture.trim() ? harvStdMoisture.trim() : null,
          sale_price_per_kg: harvPrice.trim() ? harvPrice.trim() : null,
          currency_code: harvPrice.trim()
            ? harvCurrency.trim().toUpperCase() || "USD"
            : null,
          buyer_or_lot_note: harvBuyer.trim() || null,
          notes: harvNotes.trim() || null,
        },
      });
      if (res.data) {
        setHarvCrop("");
        setHarvGrossKg("");
        setHarvMoisture("");
        setHarvStdMoisture("");
        setHarvPrice("");
        setHarvBuyer("");
        setHarvNotes("");
        setHarvOpen(false);
        onChanged();
        return;
      }
      setHarvFormError(extractErrorMessage(res.error, tHarv("saveErrorFallback")));
    } catch (err) {
      setHarvFormError(extractErrorMessage(err, tHarv("saveErrorFallback")));
    } finally {
      setHarvSubmitting(false);
    }
  }

  async function handleArchiveConfirm() {
    if (!archiveTarget) return;
    setArchiving(true);
    setActionError(null);
    try {
      const res =
        archiveTarget.kind === "cost"
          ? await apiClient.DELETE("/api/v1/costs/{cost_id}", {
              params: { path: { cost_id: archiveTarget.row.id } },
            })
          : await apiClient.DELETE("/api/v1/harvests/{harvest_id}", {
              params: { path: { harvest_id: archiveTarget.row.id } },
            });
      if (res.data) {
        setArchiveTarget(null);
        onChanged();
        return;
      }
      setActionError(
        extractErrorMessage(
          res.error,
          archiveTarget.kind === "cost"
            ? tCost("saveErrorFallback")
            : tHarv("saveErrorFallback"),
        ),
      );
      setArchiveTarget(null);
    } catch (err) {
      setActionError(
        extractErrorMessage(
          err,
          archiveTarget.kind === "cost"
            ? tCost("saveErrorFallback")
            : tHarv("saveErrorFallback"),
        ),
      );
      setArchiveTarget(null);
    } finally {
      setArchiving(false);
    }
  }

  return (
    <Card className="min-w-0 max-w-full overflow-hidden">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
        <CardTitle className="flex items-center gap-2">
          <Coins className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
          <span>{activeTab === "costs" ? tCost("title") : tHarv("title")}</span>
        </CardTitle>

        {canWriteParcels ? (
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => setCostOpen(true)}>
              <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              {tCost("addButton")}
            </Button>
            <Button
              variant="primary"
              size="sm"
              disabled={parcels.length === 0}
              onClick={() => setHarvOpen(true)}
            >
              <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              {tHarv("addButton")}
            </Button>
          </div>
        ) : null}
      </CardHeader>

      <CardContent className="space-y-4">
        {actionError ? <InlineAlert variant="error">{actionError}</InlineAlert> : null}

        <Tabs value={activeTab} onValueChange={setActiveTab}>
          <TabsList>
            <TabsTrigger value="costs">{tCost("title")}</TabsTrigger>
            <TabsTrigger value="harvests">{tHarv("title")}</TabsTrigger>
          </TabsList>

          <TabsContent value="costs" className="pt-2">
            {costs.length === 0 ? (
              <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-4 text-xs">
                <div className="font-semibold text-(--lg-ink-primary)">{tCost("emptyTitle")}</div>
                <p className="mt-1 text-(--lg-ink-secondary)">{tCost("emptyBody")}</p>
              </div>
            ) : (
              <div className="space-y-2">
                {costs.map((cost) => (
                  <div
                    key={cost.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-(--lg-border) bg-(--lg-surface) px-3.5 py-2.5 text-xs"
                  >
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant="neutral">{tCost(`categories.${cost.category}`)}</Badge>
                        <span className="font-semibold text-(--lg-ink-primary)">
                          {cost.description}
                        </span>
                        {cost.auto_generated ? (
                          <Badge variant="neutral">{tCost("autoGeneratedBadge")}</Badge>
                        ) : null}
                      </div>
                      <div className="tabular-data text-[11px] text-(--lg-ink-muted)">
                        {cost.incurred_on}
                        {cost.parcel_name ? ` · ${cost.parcel_name}` : ""}
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                        {formatCurrency(cost.amount, cost.currency_code)}
                      </span>
                      {canWriteParcels ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setArchiveTarget({ kind: "cost", row: cost })}
                          className="h-7 px-2 text-[11px] text-(--lg-destructive)"
                        >
                          <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                          {tCost("archiveButton")}
                        </Button>
                      ) : null}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </TabsContent>

          <TabsContent value="harvests" className="pt-2">
            {harvests.length === 0 ? (
              <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-4 text-xs">
                <div className="font-semibold text-(--lg-ink-primary)">{tHarv("emptyTitle")}</div>
                <p className="mt-1 text-(--lg-ink-secondary)">{tHarv("emptyBody")}</p>
              </div>
            ) : (
              <div className="space-y-2.5">
                {harvests.map((h) => (
                  <div
                    key={h.id}
                    className="space-y-2 rounded-[10px] border border-(--lg-border) bg-(--lg-surface) p-3.5 text-xs"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="space-y-0.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Wheat className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                          <span className="font-semibold text-(--lg-ink-primary)">
                            {h.crop_name}
                          </span>
                          {h.parcel_name ? (
                            <span className="text-(--lg-ink-secondary)">· {h.parcel_name}</span>
                          ) : null}
                          <Badge variant="pine">
                            <span className="tabular-data">
                              {formatYield(h.yield_t_ha, preferredUnits)}
                            </span>
                          </Badge>
                        </div>
                        <div className="tabular-data text-[11px] text-(--lg-ink-muted)">
                          {h.harvested_at} · {Number(h.gross_quantity_kg).toLocaleString("en-US")} kg
                          {h.dry_quantity_kg
                            ? ` (adj. ${Number(h.dry_quantity_kg).toLocaleString("en-US")} kg)`
                            : ""}
                          {" · "}
                          {Number(h.harvested_area_ha).toFixed(2)} ha
                        </div>
                      </div>

                      <div className="flex items-center gap-2">
                        {h.gross_revenue !== null && h.currency_code ? (
                          <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                            {formatCurrency(h.gross_revenue, h.currency_code)}
                          </span>
                        ) : null}
                        {canWriteParcels ? (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setArchiveTarget({ kind: "harvest", row: h })}
                            className="h-7 px-2 text-[11px] text-(--lg-destructive)"
                          >
                            <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                            {tHarv("archiveButton")}
                          </Button>
                        ) : null}
                      </div>
                    </div>

                    {h.phi_warning_flag ? (
                      <div className="flex items-start gap-2 rounded-[8px] border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-2.5 py-2 text-[11px] text-(--lg-badge-provisional-text)">
                        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                        <div>
                          <div className="font-semibold">{tHarv("phiWarningTitle")}</div>
                          <p>{h.phi_warning_message}</p>
                        </div>
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </TabsContent>
        </Tabs>
      </CardContent>

      {/* Record Cost Dialog */}
      <DialogPrimitive.Root open={costOpen} onOpenChange={(o) => !costSubmitting && setCostOpen(o)}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
          <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 shadow-(--lg-overlay-shadow) outline-none">
            <div className="flex items-start justify-between gap-3">
              <DialogPrimitive.Title className="font-display text-base font-semibold text-(--lg-ink-primary)">
                {tCost("dialogTitle")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Close
                disabled={costSubmitting}
                aria-label={tc("close")}
                className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary)"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.75} />
              </DialogPrimitive.Close>
            </div>

            <form onSubmit={(e) => void handleCreateCost(e)} className="mt-4 space-y-3">
              {costFormError ? <InlineAlert variant="error">{costFormError}</InlineAlert> : null}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={tCost("categoryLabel")} htmlFor="cost-cat" required>
                  <select
                    id="cost-cat"
                    value={costCategory}
                    onChange={(e) => setCostCategory(e.target.value as CostCategory)}
                    className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-sm text-(--lg-ink-primary)"
                  >
                    {COST_CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {tCost(`categories.${c}`)}
                      </option>
                    ))}
                  </select>
                </FormField>

                <FormField label={tCost("parcelLabel")} htmlFor="cost-parcel">
                  <select
                    id="cost-parcel"
                    value={costParcelId}
                    onChange={(e) => setCostParcelId(e.target.value)}
                    className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-sm text-(--lg-ink-primary)"
                  >
                    <option value="">{tCost("farmWideOption")}</option>
                    {parcels.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </FormField>
              </div>

              <FormField label={tCost("descriptionLabel")} htmlFor="cost-desc" required>
                <Input
                  id="cost-desc"
                  required
                  value={costDesc}
                  onChange={(e) => setCostDesc(e.target.value)}
                  placeholder={tCost("descriptionPlaceholder")}
                />
              </FormField>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <FormField label={tCost("incurredOnLabel")} htmlFor="cost-date" required>
                  <Input
                    id="cost-date"
                    type="date"
                    required
                    value={costDate}
                    onChange={(e) => setCostDate(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
                <FormField label={tCost("amountLabel")} htmlFor="cost-amt" required>
                  <Input
                    id="cost-amt"
                    type="number"
                    step="0.01"
                    min="0"
                    required
                    value={costAmount}
                    onChange={(e) => setCostAmount(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
                <FormField label={tCost("currencyLabel")} htmlFor="cost-cur" required>
                  <Input
                    id="cost-cur"
                    maxLength={3}
                    required
                    value={costCurrency}
                    onChange={(e) => setCostCurrency(e.target.value.toUpperCase())}
                    className="tabular-data uppercase"
                  />
                </FormField>
              </div>

              <FormField label={tCost("notesLabel")} htmlFor="cost-notes">
                <Input id="cost-notes" value={costNotes} onChange={(e) => setCostNotes(e.target.value)} />
              </FormField>

              <div className="flex justify-end gap-2 pt-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={costSubmitting}
                  onClick={() => setCostOpen(false)}
                >
                  {tc("cancel")}
                </Button>
                <Button type="submit" variant="primary" size="sm" disabled={costSubmitting}>
                  {costSubmitting ? tCost("savingButton") : tCost("saveButton")}
                </Button>
              </div>
            </form>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>

      {/* Record Harvest Dialog */}
      <DialogPrimitive.Root open={harvOpen} onOpenChange={(o) => !harvSubmitting && setHarvOpen(o)}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
          <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 shadow-(--lg-overlay-shadow) outline-none">
            <div className="flex items-start justify-between gap-3">
              <DialogPrimitive.Title className="font-display text-base font-semibold text-(--lg-ink-primary)">
                {tHarv("dialogTitle")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Close
                disabled={harvSubmitting}
                aria-label={tc("close")}
                className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary)"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.75} />
              </DialogPrimitive.Close>
            </div>

            <form onSubmit={(e) => void handleCreateHarvest(e)} className="mt-4 space-y-3">
              {harvFormError ? <InlineAlert variant="error">{harvFormError}</InlineAlert> : null}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={tHarv("parcelLabel")} htmlFor="harv-parcel" required>
                  <select
                    id="harv-parcel"
                    value={effectiveHarvParcelId}
                    onChange={(e) => {
                      setHarvParcelId(e.target.value);
                      setHarvArea("");
                      setHarvSeasonId("");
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

                <FormField label={tHarv("seasonLabel")} htmlFor="harv-season">
                  <select
                    id="harv-season"
                    value={harvSeasonId}
                    onChange={(e) => setHarvSeasonId(e.target.value)}
                    className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-sm text-(--lg-ink-primary)"
                  >
                    <option value="">{tHarv("noSeasonOption")}</option>
                    {availableHarvSeasons.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.season_year} · {s.crop_name}
                      </option>
                    ))}
                  </select>
                </FormField>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={tHarv("harvestedAtLabel")} htmlFor="harv-date" required>
                  <Input
                    id="harv-date"
                    type="date"
                    required
                    value={harvDate}
                    onChange={(e) => setHarvDate(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
                <FormField label={tHarv("cropNameLabel")} htmlFor="harv-crop" required>
                  <Input
                    id="harv-crop"
                    required
                    value={harvCrop}
                    onChange={(e) => setHarvCrop(e.target.value)}
                    placeholder={tHarv("cropNamePlaceholder")}
                  />
                </FormField>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={tHarv("grossKgLabel")} htmlFor="harv-kg" required>
                  <Input
                    id="harv-kg"
                    type="number"
                    step="0.01"
                    min="0.01"
                    required
                    value={harvGrossKg}
                    onChange={(e) => setHarvGrossKg(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
                <FormField label={tHarv("areaLabel")} htmlFor="harv-area" required>
                  <Input
                    id="harv-area"
                    type="number"
                    step="0.0001"
                    min="0.0001"
                    required
                    value={effectiveHarvArea}
                    onChange={(e) => setHarvArea(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <FormField label={tHarv("moisturePctLabel")} htmlFor="harv-moist">
                  <Input
                    id="harv-moist"
                    type="number"
                    step="0.01"
                    min="0"
                    max="95"
                    value={harvMoisture}
                    onChange={(e) => setHarvMoisture(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
                <FormField label={tHarv("stdMoisturePctLabel")} htmlFor="harv-std-moist">
                  <Input
                    id="harv-std-moist"
                    type="number"
                    step="0.01"
                    min="0"
                    max="95"
                    value={harvStdMoisture}
                    onChange={(e) => setHarvStdMoisture(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
              </div>

              {previewYieldTHa !== null ? (
                <div className="tabular-data rounded-[8px] border border-(--lg-badge-measured-border) bg-(--lg-badge-measured-bg) px-3 py-2 text-xs font-semibold text-(--lg-badge-measured-text)">
                  {tHarv("previewDryYield", {
                    yieldLabel: formatYield(previewYieldTHa, preferredUnits),
                  })}
                </div>
              ) : null}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={tHarv("salePriceLabel")} htmlFor="harv-price">
                  <Input
                    id="harv-price"
                    type="number"
                    step="0.0001"
                    min="0"
                    value={harvPrice}
                    onChange={(e) => setHarvPrice(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
                <FormField label={tHarv("currencyLabel")} htmlFor="harv-cur">
                  <Input
                    id="harv-cur"
                    maxLength={3}
                    value={harvCurrency}
                    onChange={(e) => setHarvCurrency(e.target.value.toUpperCase())}
                    className="tabular-data uppercase"
                  />
                </FormField>
              </div>

              <FormField label={tHarv("buyerNoteLabel")} htmlFor="harv-buyer">
                <Input id="harv-buyer" value={harvBuyer} onChange={(e) => setHarvBuyer(e.target.value)} />
              </FormField>

              <FormField label={tHarv("notesLabel")} htmlFor="harv-notes">
                <Input id="harv-notes" value={harvNotes} onChange={(e) => setHarvNotes(e.target.value)} />
              </FormField>

              <div className="flex justify-end gap-2 pt-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={harvSubmitting}
                  onClick={() => setHarvOpen(false)}
                >
                  {tc("cancel")}
                </Button>
                <Button type="submit" variant="primary" size="sm" disabled={harvSubmitting}>
                  {harvSubmitting ? tHarv("savingButton") : tHarv("saveButton")}
                </Button>
              </div>
            </form>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>

      <ConfirmDialog
        open={archiveTarget !== null}
        onOpenChange={(o) => !o && setArchiveTarget(null)}
        title={
          archiveTarget?.kind === "cost"
            ? tCost("archiveTitle")
            : tHarv("archiveTitle")
        }
        description={
          archiveTarget?.kind === "cost"
            ? tCost("archiveBody")
            : tHarv("archiveBody")
        }
        confirmLabel={
          archiveTarget?.kind === "cost"
            ? tCost("archiveButton")
            : tHarv("archiveButton")
        }
        variant="destructive"
        loading={archiving}
        onConfirm={handleArchiveConfirm}
      />
    </Card>
  );
}
