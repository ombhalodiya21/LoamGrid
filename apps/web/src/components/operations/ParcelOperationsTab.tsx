// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { AlertTriangle, ClipboardList, Droplets, Maximize2, Plus, ShieldAlert } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ApplicationLogSchema,
  type CostEntrySchema,
  type HarvestRecordSchema,
  type InputCatalogItemSchema,
  type InventoryLotSchema,
  type OperationsAlertsSummary,
  type ParcelSummary,
  type SeasonSummary,
} from "@/lib/api/client";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { formatCurrency, formatUtcTimestamp, formatYield } from "@/lib/utils";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApplicationLogPanel } from "./ApplicationLogPanel";

export interface ParcelOperationsTabProps {
  parcel: ParcelSummary;
  seasons: SeasonSummary[];
  preferredUnits: PreferredUnitSystem;
  canWriteOperations: boolean;
}

export function ParcelOperationsTab({
  parcel,
  seasons,
  preferredUnits,
  canWriteOperations,
}: ParcelOperationsTabProps) {
  const t = useTranslations("operations");
  const tApp = useTranslations("applications");
  const tCat = useTranslations("catalog");
  const tCost = useTranslations("costs");
  const tHarv = useTranslations("harvests");

  const [loadSeq, setLoadSeq] = React.useState(0);
  const [snapshot, setSnapshot] = React.useState<{
    parcelId: string;
    status: DataPanelStatus;
    errorMsg: string | null;
    applications: ApplicationLogSchema[];
    alerts: OperationsAlertsSummary | null;
    harvests: HarvestRecordSchema[];
    costs: CostEntrySchema[];
    catalogItems: InputCatalogItemSchema[];
    lots: InventoryLotSchema[];
  } | null>(null);
  const [quickAddOpen, setQuickAddOpen] = React.useState(false);

  const reloadData = React.useCallback(() => {
    setLoadSeq((n) => n + 1);
  }, []);

  React.useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const [appsRes, harvRes, costRes, catRes, lotRes] = await Promise.all([
          apiClient.GET("/api/v1/parcels/{parcel_id}/applications", {
            params: { path: { parcel_id: parcel.id }, query: { limit: 15, offset: 0 } },
          }),
          apiClient.GET("/api/v1/parcels/{parcel_id}/harvests", {
            params: { path: { parcel_id: parcel.id }, query: { limit: 10, offset: 0 } },
          }),
          apiClient.GET("/api/v1/farms/{farm_id}/costs", {
            params: {
              path: { farm_id: parcel.farm_id },
              query: { parcel_id: parcel.id, limit: 10, offset: 0 },
            },
          }),
          apiClient.GET("/api/v1/farms/{farm_id}/catalog", {
            params: { path: { farm_id: parcel.farm_id }, query: { limit: 100, offset: 0 } },
          }),
          apiClient.GET("/api/v1/farms/{farm_id}/inventory-lots", {
            params: {
              path: { farm_id: parcel.farm_id },
              query: { include_empty: false, limit: 100, offset: 0 },
            },
          }),
        ]);

        if (cancelled) return;
        if (appsRes.data && harvRes.data && costRes.data) {
          setSnapshot({
            parcelId: parcel.id,
            status: "ready",
            errorMsg: null,
            applications: appsRes.data.data.items ?? [],
            alerts: appsRes.data.data.alerts ?? null,
            harvests: harvRes.data.items ?? [],
            costs: costRes.data.items ?? [],
            catalogItems: catRes.data?.items ?? [],
            lots: lotRes.data?.items ?? [],
          });
          return;
        }
        setSnapshot({
          parcelId: parcel.id,
          status: "error",
          errorMsg: extractErrorMessage(
            appsRes.error ?? harvRes.error ?? costRes.error,
            t("loadErrorFallback"),
          ),
          applications: [],
          alerts: null,
          harvests: [],
          costs: [],
          catalogItems: [],
          lots: [],
        });
      } catch (err) {
        if (cancelled) return;
        setSnapshot({
          parcelId: parcel.id,
          status: "error",
          errorMsg: extractErrorMessage(err, t("loadErrorFallback")),
          applications: [],
          alerts: null,
          harvests: [],
          costs: [],
          catalogItems: [],
          lots: [],
        });
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [parcel.id, parcel.farm_id, loadSeq, t]);

  const activeSnapshot = snapshot?.parcelId === parcel.id ? snapshot : null;
  const status: DataPanelStatus = activeSnapshot ? activeSnapshot.status : "loading";
  const errorMsg = activeSnapshot?.errorMsg ?? null;
  const applications = activeSnapshot?.applications ?? [];
  const alerts = activeSnapshot?.alerts ?? null;
  const harvests = activeSnapshot?.harvests ?? [];
  const costs = activeSnapshot?.costs ?? [];
  const catalogItems = activeSnapshot?.catalogItems ?? [];
  const lots = activeSnapshot?.lots ?? [];
  const activePhiList = alerts?.active_phi ?? [];
  const activeReiList = alerts?.active_rei ?? [];

  return (
    <div className="min-w-0 max-w-full space-y-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-(--lg-ink-primary)">
          <ClipboardList className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
          <span>{t("parcelTabTitle")}</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {canWriteOperations ? (
            <Button variant="primary" size="sm" onClick={() => setQuickAddOpen(true)}>
              <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              {tApp("addButton")}
            </Button>
          ) : null}
          <Link
            href={`/app/operations?parcelId=${parcel.id}`}
            className="inline-flex min-h-8 items-center gap-1 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-2.5 text-[11px] font-medium text-(--lg-pine) hover:bg-(--lg-surface-muted)"
          >
            <Maximize2 className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
            <span>{t("openFullOperations")}</span>
          </Link>
        </div>
      </div>

      <DataPanel
        status={status}
        errorMessage={errorMsg}
        onRetry={reloadData}
        minHeightClassName="min-h-[120px]"
      >
        <div className="space-y-3">
          {activePhiList.length > 0 || activeReiList.length > 0 ? (
            <div
              data-testid="parcel-active-safety-pills"
              className="space-y-1.5 rounded-[10px] border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) p-2.5 text-[11px] text-(--lg-badge-provisional-text)"
            >
              <div className="flex items-center gap-1.5 font-semibold">
                <ShieldAlert className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                <span>{t("activeSafetyHeading")}</span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {activePhiList.map((phi) => (
                  <span
                    key={`phi-${phi.application_id}`}
                    className="tabular-data inline-flex items-center rounded-full border border-(--lg-badge-provisional-border) bg-(--lg-surface) px-2 py-0.5 font-medium"
                  >
                    {tApp("safeHarvestPill", { date: phi.earliest_safe_harvest_date })}
                    {phi.input_item_name ? ` (${phi.input_item_name})` : ""}
                  </span>
                ))}
                {activeReiList.map((rei) => (
                  <span
                    key={`rei-${rei.application_id}`}
                    className="tabular-data inline-flex items-center rounded-full border border-(--lg-badge-provisional-border) bg-(--lg-surface) px-2 py-0.5 font-medium"
                  >
                    {tApp("reentryPill", { time: formatUtcTimestamp(rei.earliest_reentry_at) })}
                    {rei.input_item_name ? ` (${rei.input_item_name})` : ""}
                  </span>
                ))}
              </div>
            </div>
          ) : null}

          {/* Recent Applications */}
          <div className="space-y-2 rounded-[10px] border border-(--lg-border) bg-(--lg-surface) p-3">
            <h4 className="text-xs font-semibold text-(--lg-ink-primary)">
              {t("recentApplicationsHeading")}
            </h4>
            {applications.length === 0 ? (
              <p className="text-xs text-(--lg-ink-secondary)">{t("emptyParcelApplications")}</p>
            ) : (
              <div className="space-y-2">
                {applications.slice(0, 5).map((app) => (
                  <div
                    key={app.id}
                    className="space-y-1 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5 text-xs"
                  >
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge variant="pine">{tApp(`types.${app.operation_type}`)}</Badge>
                      {app.input_item_name ? (
                        <span className="font-medium text-(--lg-ink-primary)">
                          {app.input_item_name}
                        </span>
                      ) : null}
                      {app.irrigation_mm !== null && app.irrigation_mm !== undefined ? (
                        <Badge variant="pine">
                          <Droplets className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                          <span className="tabular-data">
                            {tApp("irrigationMmBadge", {
                              mm: Number(app.irrigation_mm).toFixed(1),
                            })}
                          </span>
                        </Badge>
                      ) : null}
                    </div>
                    <div className="tabular-data text-[11px] text-(--lg-ink-muted)">
                      {formatUtcTimestamp(app.applied_at)}
                      {app.quantity_total && app.unit
                        ? ` · ${Number(app.quantity_total).toFixed(2)} ${tCat(`units.${app.unit}`)}`
                        : ""}
                    </div>
                    {app.earliest_safe_harvest_date || app.earliest_reentry_at ? (
                      <div className="flex flex-wrap items-center gap-1 text-[11px] text-(--lg-badge-provisional-text)">
                        <ShieldAlert className="h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                        {app.earliest_safe_harvest_date ? (
                          <span className="tabular-data">
                            {tApp("safeHarvestPill", { date: app.earliest_safe_harvest_date })}
                          </span>
                        ) : null}
                        {app.earliest_reentry_at ? (
                          <span className="tabular-data">
                            · {tApp("reentryPill", { time: formatUtcTimestamp(app.earliest_reentry_at) })}
                          </span>
                        ) : null}
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Harvests */}
          <div className="space-y-2 rounded-[10px] border border-(--lg-border) bg-(--lg-surface) p-3">
            <h4 className="text-xs font-semibold text-(--lg-ink-primary)">
              {t("recentHarvestsHeading")}
            </h4>
            {harvests.length === 0 ? (
              <p className="text-xs text-(--lg-ink-secondary)">{t("emptyParcelHarvests")}</p>
            ) : (
              <div className="space-y-1.5">
                {harvests.slice(0, 5).map((h) => (
                  <div
                    key={h.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-2.5 py-2 text-xs"
                  >
                    <div>
                      <div className="flex items-center gap-1.5 font-medium text-(--lg-ink-primary)">
                        <span>{h.crop_name}</span>
                        {h.phi_warning_flag ? (
                          <span className="inline-flex items-center gap-1 rounded-full border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-2.5 py-0.5 text-[11px] font-medium text-(--lg-badge-provisional-text)">
                            <AlertTriangle className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                            <span>{tHarv("phiWarningTitle")}</span>
                          </span>
                        ) : null}
                      </div>
                      <div className="tabular-data text-[11px] text-(--lg-ink-muted)">
                        {h.harvested_at} · {formatYield(h.yield_t_ha, preferredUnits)}
                      </div>
                    </div>
                    {h.gross_revenue && h.currency_code ? (
                      <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                        {formatCurrency(h.gross_revenue, h.currency_code)}
                      </span>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Costs */}
          <div className="space-y-2 rounded-[10px] border border-(--lg-border) bg-(--lg-surface) p-3">
            <h4 className="text-xs font-semibold text-(--lg-ink-primary)">
              {t("recentCostsHeading")}
            </h4>
            {costs.length === 0 ? (
              <p className="text-xs text-(--lg-ink-secondary)">{t("emptyParcelCosts")}</p>
            ) : (
              <div className="space-y-1.5">
                {costs.slice(0, 5).map((c) => (
                  <div
                    key={c.id}
                    className="flex items-center justify-between gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-2.5 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="truncate font-medium text-(--lg-ink-primary)">
                        {c.description}
                      </div>
                      <div className="tabular-data text-[11px] text-(--lg-ink-muted)">
                        {c.incurred_on} · {tCost(`categories.${c.category}`)}
                      </div>
                    </div>
                    <span className="tabular-data shrink-0 font-semibold text-(--lg-ink-primary)">
                      {formatCurrency(c.amount, c.currency_code)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </DataPanel>

      {/* Hidden-list dialog host for Quick Log Application */}
      {quickAddOpen ? (
        <div className="hidden" aria-hidden="true">
          <ApplicationLogPanel
            parcels={[parcel]}
            fixedParcelId={parcel.id}
            seasonsByParcel={{ [parcel.id]: seasons }}
            catalogItems={catalogItems}
            lots={lots}
            applications={[]}
            canWriteOperations={canWriteOperations}
            onChanged={reloadData}
            externalDialogOpen={quickAddOpen}
            onExternalDialogOpenChange={setQuickAddOpen}
          />
        </div>
      ) : null}
    </div>
  );
}
