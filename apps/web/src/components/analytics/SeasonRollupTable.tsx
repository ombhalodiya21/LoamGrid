// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { ArrowUpDown, Table2 } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ParcelSeasonRollupItem } from "@/lib/api/client";
import { normalizeProvenance, type ProvenanceEnvelope } from "@/lib/api/provenance";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { formatCurrency, formatDepthMm, formatYield, parseDecimalNumber } from "@/lib/utils";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export interface SeasonRollupTableProps {
  rollups: ParcelSeasonRollupItem[];
  provenance: ProvenanceEnvelope | null;
  status: DataPanelStatus;
  errorMessage?: string | null;
  requestId?: string | null;
  selectedCurrency: string;
  preferredUnits: PreferredUnitSystem;
  onRetry?: () => void;
}

type SortKey =
  | "season_year"
  | "parcel_name"
  | "yield_t_ha"
  | "water_use_efficiency_kg_m3"
  | "irrigation_mm"
  | "peak_ndvi"
  | "applied_n_kg_ha";

export function SeasonRollupTable({
  rollups,
  provenance,
  status,
  errorMessage,
  requestId,
  selectedCurrency,
  preferredUnits,
  onRetry,
}: SeasonRollupTableProps) {
  const t = useTranslations("analytics");
  const tr = useTranslations("rotation");

  const [sortKey, setSortKey] = React.useState<SortKey>("season_year");
  const [sortAsc, setSortAsc] = React.useState<boolean>(false);

  function toggleSort(nextKey: SortKey) {
    if (sortKey === nextKey) {
      setSortAsc((prev) => !prev);
    } else {
      setSortKey(nextKey);
      setSortAsc(nextKey === "parcel_name");
    }
  }

  const sortedRollups = React.useMemo(() => {
    const copy = [...rollups];
    copy.sort((a, b) => {
      let cmp = 0;
      if (sortKey === "parcel_name") {
        cmp = a.parcel_name.localeCompare(b.parcel_name);
      } else if (sortKey === "season_year") {
        cmp = a.season_year - b.season_year;
      } else {
        const av =
          (sortKey === "peak_ndvi"
            ? a.peak_ndvi
            : parseDecimalNumber(a[sortKey])) ?? null;
        const bv =
          (sortKey === "peak_ndvi"
            ? b.peak_ndvi
            : parseDecimalNumber(b[sortKey])) ?? null;
        if (av === null && bv === null) cmp = 0;
        else if (av === null) cmp = 1;
        else if (bv === null) cmp = -1;
        else cmp = av - bv;
      }
      return sortAsc ? cmp : -cmp;
    });
    return copy;
  }, [rollups, sortKey, sortAsc]);

  return (
    <Card className="min-w-0 max-w-full overflow-hidden" data-testid="season-rollup-table">
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3 border-b border-(--lg-border)">
        <div className="space-y-1">
          <CardTitle className="flex items-center gap-2">
            <Table2 className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            <span>{t("tableTitle")}</span>
          </CardTitle>
          <p className="text-xs text-(--lg-ink-secondary)">{t("tableSubtitle")}</p>
        </div>
        {provenance ? <EpistemicBadge badge={provenance.epistemic_badge} /> : null}
      </CardHeader>

      <CardContent className="space-y-4 pt-4">
        <DataPanel
          status={status}
          errorMessage={errorMessage}
          requestId={requestId}
          onRetry={onRetry}
        >
          <div className="min-w-0 max-w-full overflow-x-auto rounded-[10px] border border-(--lg-border)">
            <table className="w-full min-w-[920px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-(--lg-border) bg-(--lg-canvas)">
                  <th className="px-3 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort("parcel_name")}
                      className="inline-flex items-center gap-1 font-semibold text-(--lg-ink-primary)"
                    >
                      <span>{t("colParcel")}</span>
                      <ArrowUpDown className="h-3 w-3 text-(--lg-ink-muted)" aria-hidden="true" />
                    </button>
                  </th>
                  <th className="px-3 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort("season_year")}
                      className="inline-flex items-center gap-1 font-semibold text-(--lg-ink-primary)"
                    >
                      <span>{t("colYear")}</span>
                      <ArrowUpDown className="h-3 w-3 text-(--lg-ink-muted)" aria-hidden="true" />
                    </button>
                  </th>
                  <th className="px-3 py-2.5 font-semibold text-(--lg-ink-primary)">
                    {t("colCrop")}
                  </th>
                  <th className="px-3 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort("yield_t_ha")}
                      className="inline-flex items-center gap-1 font-semibold text-(--lg-ink-primary)"
                    >
                      <span>{t("colYield")}</span>
                      <ArrowUpDown className="h-3 w-3 text-(--lg-ink-muted)" aria-hidden="true" />
                    </button>
                  </th>
                  <th className="px-3 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort("water_use_efficiency_kg_m3")}
                      className="inline-flex items-center gap-1 font-semibold text-(--lg-ink-primary)"
                    >
                      <span>{t("colWue")}</span>
                      <ArrowUpDown className="h-3 w-3 text-(--lg-ink-muted)" aria-hidden="true" />
                    </button>
                  </th>
                  <th className="px-3 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort("irrigation_mm")}
                      className="inline-flex items-center gap-1 font-semibold text-(--lg-ink-primary)"
                    >
                      <span>{t("colIrrigation")}</span>
                      <ArrowUpDown className="h-3 w-3 text-(--lg-ink-muted)" aria-hidden="true" />
                    </button>
                  </th>
                  <th className="px-3 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort("peak_ndvi")}
                      className="inline-flex items-center gap-1 font-semibold text-(--lg-ink-primary)"
                    >
                      <span>{t("colPeakNdvi")}</span>
                      <ArrowUpDown className="h-3 w-3 text-(--lg-ink-muted)" aria-hidden="true" />
                    </button>
                  </th>
                  <th className="px-3 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort("applied_n_kg_ha")}
                      className="inline-flex items-center gap-1 font-semibold text-(--lg-ink-primary)"
                    >
                      <span>{t("colAppliedN")}</span>
                      <ArrowUpDown className="h-3 w-3 text-(--lg-ink-muted)" aria-hidden="true" />
                    </button>
                  </th>
                  <th className="px-3 py-2.5 font-semibold text-(--lg-ink-primary)">
                    {t("colCalibration")}
                  </th>
                  <th className="px-3 py-2.5 font-semibold text-(--lg-ink-primary)">
                    {t("colMarginHa")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-(--lg-border) bg-(--lg-surface)">
                {sortedRollups.map((row) => {
                  const isCal = row.calibration_status === "calibrated";
                  const econList = row.economics_by_currency ?? [];
                  const econ = selectedCurrency
                    ? econList.find(
                        (e) => e.currency_code === selectedCurrency,
                      )
                    : econList[0];
                  const wueNum = parseDecimalNumber(row.water_use_efficiency_kg_m3);
                  const irrigNum = parseDecimalNumber(row.irrigation_mm);
                  const appliedNNum = parseDecimalNumber(row.applied_n_kg_ha);

                  return (
                    <tr key={row.id} className="hover:bg-(--lg-canvas)">
                      <td className="px-3 py-2.5">
                        <div className="font-semibold text-(--lg-ink-primary)">
                          {row.parcel_name}
                        </div>
                        <div className="tabular-data text-[11px] text-(--lg-ink-muted)">
                          {row.parcel_code}
                        </div>
                      </td>
                      <td className="tabular-data px-3 py-2.5 font-semibold text-(--lg-ink-primary)">
                        {row.season_year}
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="font-medium text-(--lg-ink-primary)">{row.crop_name}</div>
                        <div className="text-[11px] text-(--lg-ink-muted)">
                          {tr(`families.${row.crop_family}`)}
                        </div>
                      </td>
                      <td className="tabular-data px-3 py-2.5 font-medium text-(--lg-ink-primary)">
                        {formatYield(row.yield_t_ha, preferredUnits)}
                      </td>
                      <td className="tabular-data px-3 py-2.5 text-(--lg-ink-primary)">
                        {wueNum !== null ? wueNum.toFixed(3) : "—"}
                      </td>
                      <td className="tabular-data px-3 py-2.5 text-(--lg-ink-primary)">
                        {formatDepthMm(irrigNum, preferredUnits)}
                      </td>
                      <td className="tabular-data px-3 py-2.5">
                        <div className="text-(--lg-ink-primary)">
                          {row.peak_ndvi !== null && row.peak_ndvi !== undefined
                            ? row.peak_ndvi.toFixed(3)
                            : "—"}
                        </div>
                        {row.integrated_ndvi !== null && row.integrated_ndvi !== undefined ? (
                          <div className="text-[10px] text-(--lg-ink-muted)">
                            {t("integratedNdviInline", {
                              value: row.integrated_ndvi.toFixed(1),
                            })}
                          </div>
                        ) : null}
                        {row.spectral_20m_disclosed ? (
                          <div className="text-[10px] text-(--lg-ink-muted)">
                            {t("ndmi20mDisclosure")}
                          </div>
                        ) : null}
                      </td>
                      <td className="tabular-data px-3 py-2.5 text-(--lg-ink-primary)">
                        {appliedNNum !== null ? `${appliedNNum.toFixed(1)} kg/ha` : "0.0 kg/ha"}
                      </td>
                      <td className="px-3 py-2.5">
                        <Badge variant={isCal ? "pine" : "neutral"}>
                          <span className="tabular-data">
                            {isCal
                              ? t("calibratedTag", { taw: Math.round(row.taw_mm_used) })
                              : t("uncalibratedTag", { taw: Math.round(row.taw_mm_used) })}
                          </span>
                        </Badge>
                      </td>
                      <td className="tabular-data px-3 py-2.5 font-medium text-(--lg-ink-primary)">
                        {econ?.margin_per_ha
                          ? formatCurrency(econ.margin_per_ha, econ.currency_code)
                          : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {provenance ? (
            <div className="pt-2">
              <ProvenanceStrip provenance={normalizeProvenance(provenance)} />
            </div>
          ) : null}
        </DataPanel>
      </CardContent>
    </Card>
  );
}
