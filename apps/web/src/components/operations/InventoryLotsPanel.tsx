// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { Boxes, Plus, Trash2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type InputCatalogItemSchema,
  type InventoryLotSchema,
} from "@/lib/api/client";
import { formatCurrency, parseDecimalNumber } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface InventoryLotsPanelProps {
  farmId: string;
  catalogItems: InputCatalogItemSchema[];
  lots: InventoryLotSchema[];
  defaultCurrency?: string;
  canWriteParcels: boolean;
  onChanged: () => void;
}

export function InventoryLotsPanel({
  farmId,
  catalogItems,
  lots,
  defaultCurrency = "USD",
  canWriteParcels,
  onChanged,
}: InventoryLotsPanelProps) {
  const t = useTranslations("inventory");
  const tCat = useTranslations("catalog");
  const tc = useTranslations("common");

  const [dialogOpen, setDialogOpen] = React.useState(false);
  const [inputItemId, setInputItemId] = React.useState("");
  const [batchCode, setBatchCode] = React.useState("");
  const [supplierName, setSupplierName] = React.useState("");
  const [quantityInitial, setQuantityInitial] = React.useState("");
  const [unitCost, setUnitCost] = React.useState("");
  const [currencyCode, setCurrencyCode] = React.useState(defaultCurrency);
  const [purchasedAt, setPurchasedAt] = React.useState("2026-06-01");
  const [expiresAt, setExpiresAt] = React.useState("");
  const [notes, setNotes] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [formError, setFormError] = React.useState<string | null>(null);

  const [archiveTarget, setArchiveTarget] = React.useState<InventoryLotSchema | null>(null);
  const [archiving, setArchiving] = React.useState(false);
  const [actionError, setActionError] = React.useState<string | null>(null);

  const effectiveInputId = inputItemId || catalogItems[0]?.id || "";
  const selectedItem = catalogItems.find((i) => i.id === effectiveInputId) ?? null;

  async function handleCreate(event: React.FormEvent) {
    event.preventDefault();
    if (!effectiveInputId) return;
    setFormError(null);
    setSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/inventory-lots", {
        params: { path: { farm_id: farmId } },
        body: {
          input_item_id: effectiveInputId,
          batch_code: batchCode.trim(),
          supplier_name: supplierName.trim() || null,
          quantity_initial: quantityInitial.trim(),
          unit_cost: unitCost.trim() ? unitCost.trim() : null,
          currency_code: currencyCode.trim().toUpperCase() || "USD",
          purchased_at: purchasedAt,
          expires_at: expiresAt.trim() ? expiresAt.trim() : null,
          notes: notes.trim() || null,
        },
      });
      if (res.data) {
        setBatchCode("");
        setSupplierName("");
        setQuantityInitial("");
        setUnitCost("");
        setExpiresAt("");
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
      const res = await apiClient.DELETE("/api/v1/inventory-lots/{lot_id}", {
        params: { path: { lot_id: archiveTarget.id } },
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
            <Boxes className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            <span>{t("title")}</span>
          </CardTitle>
          <p className="mt-1 text-xs text-(--lg-ink-secondary)">{t("subtitle")}</p>
        </div>

        {canWriteParcels ? (
          <Button
            variant="primary"
            size="sm"
            disabled={catalogItems.length === 0}
            onClick={() => setDialogOpen(true)}
          >
            <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            {t("addButton")}
          </Button>
        ) : null}
      </CardHeader>

      <CardContent className="space-y-3">
        {actionError ? <InlineAlert variant="error">{actionError}</InlineAlert> : null}

        {canWriteParcels && catalogItems.length === 0 ? (
          <InlineAlert variant="info">{t("needCatalogNotice")}</InlineAlert>
        ) : null}

        {lots.length === 0 ? (
          <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-4 text-xs">
            <div className="font-semibold text-(--lg-ink-primary)">{t("emptyTitle")}</div>
            <p className="mt-1 text-(--lg-ink-secondary)">{t("emptyBody")}</p>
          </div>
        ) : (
          <div className="min-w-0 max-w-full overflow-x-auto rounded-[10px] border border-(--lg-border)">
            <table className="w-full min-w-[680px] border-collapse text-left text-xs">
              <thead className="border-b border-(--lg-border) bg-(--lg-canvas) text-[11px] text-(--lg-ink-muted)">
                <tr>
                  <th className="px-3.5 py-2.5 font-semibold">{t("colBatch")}</th>
                  <th className="px-3.5 py-2.5 font-semibold">{t("colRemaining")}</th>
                  <th className="px-3.5 py-2.5 font-semibold">{t("colUnitCost")}</th>
                  <th className="px-3.5 py-2.5 font-semibold">{t("colPurchased")}</th>
                  {canWriteParcels ? (
                    <th className="px-3.5 py-2.5 text-right font-semibold">{t("colActions")}</th>
                  ) : null}
                </tr>
              </thead>
              <tbody className="divide-y divide-(--lg-border) bg-(--lg-surface)">
                {lots.map((lot) => {
                  const initNum = parseDecimalNumber(lot.quantity_initial) ?? 0;
                  const remNum = parseDecimalNumber(lot.quantity_remaining) ?? 0;
                  const ratio = initNum > 0 ? Math.max(0, Math.min(1, remNum / initNum)) : 0;
                  const isEmpty = remNum <= 0;
                  const isLow = !isEmpty && ratio <= 0.15;
                  const unitLabel = tCat(`units.${lot.input_item_unit}`);

                  return (
                    <tr key={lot.id}>
                      <td className="px-3.5 py-2.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                            {lot.batch_code}
                          </span>
                          {isEmpty ? (
                            <span className="inline-flex items-center rounded-full border border-(--lg-badge-unavailable-border) bg-(--lg-badge-unavailable-bg) px-2.5 py-0.5 text-[11px] font-medium text-(--lg-badge-unavailable-text)">
                              {t("emptyStockBadge")}
                            </span>
                          ) : isLow ? (
                            <span className="inline-flex items-center rounded-full border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-2.5 py-0.5 text-[11px] font-medium text-(--lg-badge-provisional-text)">
                              {t("lowStockBadge")}
                            </span>
                          ) : null}
                        </div>
                        <div className="mt-0.5 text-[11px] text-(--lg-ink-secondary)">
                          {lot.input_item_name}
                          {lot.supplier_name ? ` · ${lot.supplier_name}` : ""}
                        </div>
                      </td>
                      <td className="px-3.5 py-2.5">
                        <div className="tabular-data font-semibold text-(--lg-ink-primary)">
                          {Number(remNum).toFixed(2)} / {Number(initNum).toFixed(2)} {unitLabel}
                        </div>
                        <div className="mt-1 h-1.5 w-32 overflow-hidden rounded-full bg-(--lg-surface-muted)">
                          <div
                            style={{ width: `${Math.round(ratio * 100)}%` }}
                            className="h-full rounded-full bg-(--lg-pine) transition-all duration-150"
                          />
                        </div>
                      </td>
                      <td className="tabular-data px-3.5 py-2.5 text-(--lg-ink-primary)">
                        {lot.unit_cost !== null && lot.unit_cost !== undefined
                          ? `${formatCurrency(lot.unit_cost, lot.currency_code)} / ${unitLabel}`
                          : "—"}
                      </td>
                      <td className="tabular-data px-3.5 py-2.5 text-(--lg-ink-secondary)">
                        <div>{lot.purchased_at}</div>
                        {lot.expires_at ? (
                          <div className="mt-0.5 text-[11px] text-(--lg-ink-muted)">
                            {t("expiresLabel", { date: lot.expires_at })}
                          </div>
                        ) : null}
                      </td>
                      {canWriteParcels ? (
                        <td className="px-3.5 py-2.5 text-right">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setArchiveTarget(lot)}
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

      {/* Receive Stock Lot Dialog */}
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

              <FormField label={t("inputItemLabel")} htmlFor="lot-item" required>
                <select
                  id="lot-item"
                  value={effectiveInputId}
                  onChange={(e) => setInputItemId(e.target.value)}
                  className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-sm text-(--lg-ink-primary)"
                >
                  {catalogItems.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name} ({tCat(`units.${item.unit}`)})
                    </option>
                  ))}
                </select>
              </FormField>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={t("batchCodeLabel")} htmlFor="lot-batch" required>
                  <Input
                    id="lot-batch"
                    required
                    value={batchCode}
                    onChange={(e) => setBatchCode(e.target.value)}
                    placeholder={t("batchCodePlaceholder")}
                    className="tabular-data"
                  />
                </FormField>
                <FormField label={t("supplierLabel")} htmlFor="lot-supplier">
                  <Input
                    id="lot-supplier"
                    value={supplierName}
                    onChange={(e) => setSupplierName(e.target.value)}
                  />
                </FormField>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <FormField
                  label={t("quantityLabel", {
                    unit: selectedItem ? tCat(`units.${selectedItem.unit}`) : "unit",
                  })}
                  htmlFor="lot-qty"
                  required
                >
                  <Input
                    id="lot-qty"
                    type="number"
                    step="0.0001"
                    min="0.0001"
                    required
                    value={quantityInitial}
                    onChange={(e) => setQuantityInitial(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>

                <FormField
                  label={t("unitCostLabel", {
                    unit: selectedItem ? tCat(`units.${selectedItem.unit}`) : "unit",
                  })}
                  htmlFor="lot-cost"
                >
                  <Input
                    id="lot-cost"
                    type="number"
                    step="0.0001"
                    min="0"
                    value={unitCost}
                    onChange={(e) => setUnitCost(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>

                <FormField label={t("currencyLabel")} htmlFor="lot-currency">
                  <Input
                    id="lot-currency"
                    maxLength={3}
                    value={currencyCode}
                    onChange={(e) => setCurrencyCode(e.target.value.toUpperCase())}
                    className="tabular-data uppercase"
                  />
                </FormField>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={t("purchasedAtLabel")} htmlFor="lot-purchased" required>
                  <Input
                    id="lot-purchased"
                    type="date"
                    required
                    value={purchasedAt}
                    onChange={(e) => setPurchasedAt(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
                <FormField label={t("expiresAtLabel")} htmlFor="lot-expires">
                  <Input
                    id="lot-expires"
                    type="date"
                    value={expiresAt}
                    onChange={(e) => setExpiresAt(e.target.value)}
                    className="tabular-data"
                  />
                </FormField>
              </div>

              <FormField label={t("notesLabel")} htmlFor="lot-notes">
                <Input id="lot-notes" value={notes} onChange={(e) => setNotes(e.target.value)} />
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
        title={t("archiveTitle", { batch: archiveTarget?.batch_code ?? "" })}
        description={t("archiveBody")}
        confirmLabel={t("archiveButton")}
        variant="destructive"
        loading={archiving}
        onConfirm={handleArchiveConfirm}
      />
    </Card>
  );
}
