// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { Package, Plus, Trash2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type InputCatalogItemSchema,
  type InputCategory,
  type MeasurementUnit,
} from "@/lib/api/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface InputCatalogPanelProps {
  farmId: string;
  items: InputCatalogItemSchema[];
  canWriteParcels: boolean;
  onChanged: () => void;
}

const INPUT_CATEGORIES: readonly InputCategory[] = [
  "seed",
  "fertilizer",
  "crop_protection",
  "soil_amendment",
  "irrigation_water",
  "fuel_energy",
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

export function InputCatalogPanel({
  farmId,
  items,
  canWriteParcels,
  onChanged,
}: InputCatalogPanelProps) {
  const t = useTranslations("catalog");
  const tc = useTranslations("common");

  const [dialogOpen, setDialogOpen] = React.useState(false);
  const [name, setName] = React.useState("");
  const [category, setCategory] = React.useState<InputCategory>("fertilizer");
  const [unit, setUnit] = React.useState<MeasurementUnit>("kg");
  const [brand, setBrand] = React.useState("");
  const [activeIngredient, setActiveIngredient] = React.useState("");
  const [nPct, setNPct] = React.useState("");
  const [pPct, setPPct] = React.useState("");
  const [kPct, setKPct] = React.useState("");
  const [phiDays, setPhiDays] = React.useState("");
  const [reiHours, setReiHours] = React.useState("");
  const [notes, setNotes] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [formError, setFormError] = React.useState<string | null>(null);

  const [archiveTarget, setArchiveTarget] = React.useState<InputCatalogItemSchema | null>(null);
  const [archiving, setArchiving] = React.useState(false);
  const [actionError, setActionError] = React.useState<string | null>(null);

  const showNpkFields = category === "fertilizer" || category === "soil_amendment";

  async function handleCreate(event: React.FormEvent) {
    event.preventDefault();
    setFormError(null);
    setSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/catalog", {
        params: { path: { farm_id: farmId } },
        body: {
          name: name.trim(),
          category,
          unit,
          brand: brand.trim() || null,
          active_ingredient: activeIngredient.trim() || null,
          n_pct: nPct.trim() ? nPct.trim() : null,
          p2o5_pct: pPct.trim() ? pPct.trim() : null,
          k2o_pct: kPct.trim() ? kPct.trim() : null,
          phi_days: phiDays.trim() ? Number.parseInt(phiDays, 10) : null,
          rei_hours: reiHours.trim() ? Number.parseInt(reiHours, 10) : null,
          notes: notes.trim() || null,
        },
      });
      if (res.data) {
        setName("");
        setBrand("");
        setActiveIngredient("");
        setNPct("");
        setPPct("");
        setKPct("");
        setPhiDays("");
        setReiHours("");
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
      const res = await apiClient.DELETE("/api/v1/catalog/{item_id}", {
        params: { path: { item_id: archiveTarget.id } },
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
          <CardTitle className="flex items-center gap-2">
            <Package className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            <span>{t("title")}</span>
          </CardTitle>
          <p className="mt-1 text-xs text-(--lg-ink-secondary)">{t("subtitle")}</p>
        </div>

        {canWriteParcels ? (
          <Button variant="primary" size="sm" onClick={() => setDialogOpen(true)}>
            <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            {t("addButton")}
          </Button>
        ) : null}
      </CardHeader>

      <CardContent className="space-y-3">
        {actionError ? <InlineAlert variant="error">{actionError}</InlineAlert> : null}

        {items.length === 0 ? (
          <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-4 text-xs">
            <div className="font-semibold text-(--lg-ink-primary)">{t("emptyTitle")}</div>
            <p className="mt-1 text-(--lg-ink-secondary)">{t("emptyBody")}</p>
          </div>
        ) : (
          <div className="min-w-0 max-w-full overflow-x-auto rounded-[10px] border border-(--lg-border)">
            <table className="w-full min-w-[640px] border-collapse text-left text-xs">
              <thead className="border-b border-(--lg-border) bg-(--lg-canvas) text-[11px] text-(--lg-ink-muted)">
                <tr>
                  <th className="px-3.5 py-2.5 font-semibold">{t("colName")}</th>
                  <th className="px-3.5 py-2.5 font-semibold">{t("colCategory")}</th>
                  <th className="px-3.5 py-2.5 font-semibold">{t("colUnit")}</th>
                  <th className="px-3.5 py-2.5 font-semibold">{t("colNpk")}</th>
                  <th className="px-3.5 py-2.5 font-semibold">{t("colSafety")}</th>
                  {canWriteParcels ? (
                    <th className="px-3.5 py-2.5 text-right font-semibold">{t("colActions")}</th>
                  ) : null}
                </tr>
              </thead>
              <tbody className="divide-y divide-(--lg-border) bg-(--lg-surface)">
                {items.map((item) => {
                  const hasNpk =
                    item.n_pct !== null || item.p2o5_pct !== null || item.k2o_pct !== null;
                  return (
                    <tr key={item.id}>
                      <td className="px-3.5 py-2.5">
                        <div className="font-semibold text-(--lg-ink-primary)">{item.name}</div>
                        {item.brand || item.active_ingredient ? (
                          <div className="mt-0.5 text-[11px] text-(--lg-ink-muted)">
                            {[item.brand, item.active_ingredient].filter(Boolean).join(" · ")}
                          </div>
                        ) : null}
                      </td>
                      <td className="px-3.5 py-2.5">
                        <Badge variant="neutral">{t(`categories.${item.category}`)}</Badge>
                      </td>
                      <td className="tabular-data px-3.5 py-2.5 font-medium text-(--lg-ink-primary)">
                        {t(`units.${item.unit}`)}
                      </td>
                      <td className="tabular-data px-3.5 py-2.5 text-(--lg-ink-secondary)">
                        {hasNpk
                          ? `${Number(item.n_pct ?? 0).toFixed(0)}-${Number(item.p2o5_pct ?? 0).toFixed(0)}-${Number(item.k2o_pct ?? 0).toFixed(0)}`
                          : "—"}
                      </td>
                      <td className="px-3.5 py-2.5">
                        <div className="flex flex-wrap gap-1">
                          {item.phi_days !== null && item.phi_days !== undefined ? (
                            <span className="inline-flex items-center rounded-full border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-2.5 py-0.5 text-[11px] font-medium text-(--lg-badge-provisional-text)">
                              <span className="tabular-data">
                                {t("phiBadge", { days: item.phi_days })}
                              </span>
                            </span>
                          ) : null}
                          {item.rei_hours !== null && item.rei_hours !== undefined ? (
                            <span className="inline-flex items-center rounded-full border border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) px-2.5 py-0.5 text-[11px] font-medium text-(--lg-badge-estimated-text)">
                              <span className="tabular-data">
                                {t("reiBadge", { hours: item.rei_hours })}
                              </span>
                            </span>
                          ) : null}
                          {item.phi_days === null && item.rei_hours === null ? (
                            <span className="text-(--lg-ink-muted)">—</span>
                          ) : null}
                        </div>
                      </td>
                      {canWriteParcels ? (
                        <td className="px-3.5 py-2.5 text-right">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setArchiveTarget(item)}
                            className="h-7 px-2 text-[11px] text-(--lg-destructive)"
                          >
                            <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                            {t("archiveButton")}
                          </Button>
                        </td>
                      ) : null}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>

      {/* Add Catalog Input Dialog */}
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

              <FormField label={t("nameLabel")} htmlFor="cat-name" required>
                <Input
                  id="cat-name"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder={t("namePlaceholder")}
                />
              </FormField>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={t("categoryLabel")} htmlFor="cat-category" required>
                  <select
                    id="cat-category"
                    value={category}
                    onChange={(e) => setCategory(e.target.value as InputCategory)}
                    className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-sm text-(--lg-ink-primary)"
                  >
                    {INPUT_CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {t(`categories.${c}`)}
                      </option>
                    ))}
                  </select>
                </FormField>

                <FormField label={t("unitLabel")} htmlFor="cat-unit" required>
                  <select
                    id="cat-unit"
                    value={unit}
                    onChange={(e) => setUnit(e.target.value as MeasurementUnit)}
                    className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-sm text-(--lg-ink-primary)"
                  >
                    {MEASUREMENT_UNITS.map((u) => (
                      <option key={u} value={u}>
                        {t(`units.${u}`)}
                      </option>
                    ))}
                  </select>
                </FormField>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={t("brandLabel")} htmlFor="cat-brand">
                  <Input
                    id="cat-brand"
                    value={brand}
                    onChange={(e) => setBrand(e.target.value)}
                  />
                </FormField>
                <FormField label={t("activeIngredientLabel")} htmlFor="cat-ai">
                  <Input
                    id="cat-ai"
                    value={activeIngredient}
                    onChange={(e) => setActiveIngredient(e.target.value)}
                  />
                </FormField>
              </div>

              {showNpkFields ? (
                <div className="grid grid-cols-3 gap-2.5">
                  <FormField label={t("nPctLabel")} htmlFor="cat-n">
                    <Input
                      id="cat-n"
                      type="number"
                      step="0.01"
                      min={0}
                      max={100}
                      value={nPct}
                      onChange={(e) => setNPct(e.target.value)}
                      className="tabular-data"
                    />
                  </FormField>
                  <FormField label={t("pPctLabel")} htmlFor="cat-p">
                    <Input
                      id="cat-p"
                      type="number"
                      step="0.01"
                      min={0}
                      max={100}
                      value={pPct}
                      onChange={(e) => setPPct(e.target.value)}
                      className="tabular-data"
                    />
                  </FormField>
                  <FormField label={t("kPctLabel")} htmlFor="cat-k">
                    <Input
                      id="cat-k"
                      type="number"
                      step="0.01"
                      min={0}
                      max={100}
                      value={kPct}
                      onChange={(e) => setKPct(e.target.value)}
                      className="tabular-data"
                    />
                  </FormField>
                </div>
              ) : null}

              <div className="grid grid-cols-2 gap-3">
                <FormField label={t("phiDaysLabel")} htmlFor="cat-phi">
                  <Input
                    id="cat-phi"
                    type="number"
                    min={0}
                    max={3650}
                    value={phiDays}
                    onChange={(e) => setPhiDays(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
                <FormField label={t("reiHoursLabel")} htmlFor="cat-rei">
                  <Input
                    id="cat-rei"
                    type="number"
                    min={0}
                    max={8760}
                    value={reiHours}
                    onChange={(e) => setReiHours(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
              </div>

              <FormField label={t("notesLabel")} htmlFor="cat-notes">
                <Input id="cat-notes" value={notes} onChange={(e) => setNotes(e.target.value)} />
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
        title={t("archiveTitle", { name: archiveTarget?.name ?? "" })}
        description={t("archiveBody")}
        confirmLabel={t("archiveButton")}
        variant="destructive"
        loading={archiving}
        onConfirm={handleArchiveConfirm}
      />
    </Card>
  );
}
