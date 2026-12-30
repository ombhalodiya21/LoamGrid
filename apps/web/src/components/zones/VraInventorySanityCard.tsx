// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { AlertTriangle, CheckCircle2, Info, Package } from "lucide-react";
import { useTranslations } from "next-intl";
import type { VraInventorySanityItem } from "@/lib/api/client";
import { cn } from "@/lib/utils";

export interface VraInventorySanityCardProps {
  inventoryCheck: VraInventorySanityItem;
  weightedAvgRate?: string | null;
  rateUnitLabel: string;
}

function formatQty(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const num = Number(value);
  if (!Number.isFinite(num)) return String(value);
  return num.toLocaleString(undefined, { maximumFractionDigits: 4 });
}

function formatMoney(value: string | number, currencyCode: string): string {
  const num = Number(value);
  if (!Number.isFinite(num)) return `${currencyCode} ${value}`;
  return `${currencyCode} ${num.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function VraInventorySanityCard({
  inventoryCheck,
  weightedAvgRate,
  rateUnitLabel,
}: VraInventorySanityCardProps) {
  const ti = useTranslations("vraInventory");
  const tv = useTranslations("vra");

  const status = inventoryCheck.status;
  const isSufficient = status === "sufficient";
  const isShortfall = status === "deficit" || status === "no_stock_recorded";

  const pillClasses = isSufficient
    ? "border-(--lg-badge-measured-border) bg-(--lg-badge-measured-bg) text-(--lg-badge-measured-text)"
    : isShortfall
      ? "border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) text-(--lg-badge-estimated-text)"
      : "border-(--lg-border) bg-(--lg-surface-muted) text-(--lg-ink-secondary)";

  const remainingAfter =
    isSufficient &&
    inventoryCheck.available_quantity !== null &&
    inventoryCheck.available_quantity !== undefined &&
    inventoryCheck.required_quantity !== null &&
    inventoryCheck.required_quantity !== undefined
      ? Math.max(
          0,
          Number(inventoryCheck.available_quantity) - Number(inventoryCheck.required_quantity),
        )
      : null;

  return (
    <section
      data-testid="vra-inventory-sanity-card"
      className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3.5 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <Package
            className="h-3.5 w-3.5 shrink-0 text-(--lg-pine)"
            strokeWidth={1.75}
            aria-hidden="true"
          />
          <span className="font-display font-semibold text-(--lg-ink-primary)">
            {ti("title")}
          </span>
        </div>

        <span
          data-testid="vra-inventory-status-pill"
          className={cn(
            "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold",
            pillClasses,
          )}
        >
          {isSufficient ? (
            <CheckCircle2 className="h-3 w-3" strokeWidth={2} aria-hidden="true" />
          ) : isShortfall ? (
            <AlertTriangle className="h-3 w-3" strokeWidth={2} aria-hidden="true" />
          ) : (
            <Info className="h-3 w-3" strokeWidth={2} aria-hidden="true" />
          )}
          <span>{ti(`statuses.${status}`)}</span>
        </span>
      </div>

      <div className="mt-2.5 grid grid-cols-2 gap-2 border-t border-(--lg-border) pt-2.5">
        <div className="min-w-0">
          <div className="text-[11px] text-(--lg-ink-muted)">{ti("requiredLabel")}</div>
          <div className="tabular-data break-words font-semibold text-(--lg-ink-primary)">
            {inventoryCheck.required_quantity !== null &&
            inventoryCheck.required_quantity !== undefined
              ? `${formatQty(inventoryCheck.required_quantity)} ${inventoryCheck.unit}`
              : "—"}
          </div>
        </div>

        <div className="min-w-0">
          <div className="text-[11px] text-(--lg-ink-muted)">{tv("weightedAvgLabel")}</div>
          <div className="tabular-data break-words font-semibold text-(--lg-ink-primary)">
            {weightedAvgRate ? `${formatQty(weightedAvgRate)} ${rateUnitLabel}` : "—"}
          </div>
        </div>

        <div className="min-w-0">
          <div className="text-[11px] text-(--lg-ink-muted)">{ti("availableLabel")}</div>
          <div className="tabular-data break-words font-semibold text-(--lg-ink-primary)">
            {inventoryCheck.available_quantity !== null &&
            inventoryCheck.available_quantity !== undefined
              ? `${formatQty(inventoryCheck.available_quantity)} ${inventoryCheck.unit}`
              : "—"}
          </div>
        </div>

        <div className="min-w-0">
          <div className="text-[11px] text-(--lg-ink-muted)">
            {isShortfall ? ti("shortfallLabel") : ti("remainingLabel")}
          </div>
          <div
            className={cn(
              "tabular-data break-words font-semibold",
              isShortfall ? "text-(--lg-badge-estimated-text)" : "text-(--lg-ink-primary)",
            )}
          >
            {isShortfall &&
            inventoryCheck.shortfall_quantity !== null &&
            inventoryCheck.shortfall_quantity !== undefined
              ? `-${formatQty(inventoryCheck.shortfall_quantity)} ${inventoryCheck.unit}`
              : remainingAfter !== null
                ? `${formatQty(remainingAfter)} ${inventoryCheck.unit}`
                : "—"}
          </div>
        </div>
      </div>

      <p className="mt-2 text-[11px] leading-relaxed text-(--lg-ink-secondary)">
        {inventoryCheck.note}
      </p>

      {(inventoryCheck.active_lot_count > 0 || inventoryCheck.expiring_soon_lot_count > 0) ? (
        <div className="tabular-data mt-1.5 flex flex-wrap items-center gap-2 text-[11px] text-(--lg-ink-muted)">
          <span>{ti("activeLotsCount", { count: inventoryCheck.active_lot_count })}</span>
          {inventoryCheck.expiring_soon_lot_count > 0 ? (
            <span className="rounded-full border border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) px-2 py-0.5 text-[10px] font-medium text-(--lg-badge-estimated-text)">
              {ti("expiringSoonNotice", { count: inventoryCheck.expiring_soon_lot_count })}
            </span>
          ) : null}
        </div>
      ) : null}

      {((inventoryCheck.estimated_costs_by_currency ?? []).length > 0 ||
        (inventoryCheck.unpriced_lot_count ?? 0) > 0) ? (
        <div className="mt-2.5 border-t border-(--lg-border) pt-2">
          <div className="text-[11px] text-(--lg-ink-muted)">{ti("estimatedCostHeading")}</div>
          {(inventoryCheck.estimated_costs_by_currency ?? []).length > 0 ? (
            <div className="mt-1 flex flex-wrap gap-1.5">
              {(inventoryCheck.estimated_costs_by_currency ?? []).map((cost) => (
                <span
                  key={cost.currency_code}
                  className="tabular-data rounded-full border border-(--lg-border) bg-(--lg-canvas) px-2 py-0.5 text-[11px] font-semibold text-(--lg-ink-primary)"
                >
                  {formatMoney(cost.estimated_cost, cost.currency_code)}
                </span>
              ))}
            </div>
          ) : null}
          {(inventoryCheck.unpriced_lot_count ?? 0) > 0 ? (
            <p
              data-testid="vra-inventory-unpriced-note"
              className="mt-1 text-[11px] text-(--lg-badge-estimated-text)"
            >
              {ti("unpricedLotsNotice", { count: inventoryCheck.unpriced_lot_count ?? 0 })}
            </p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
