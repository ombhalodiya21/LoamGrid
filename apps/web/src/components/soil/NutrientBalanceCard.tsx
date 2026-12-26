// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { ClipboardList, FileWarning, Sprout } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type CropPresetSummary,
  type NutrientBalanceResponse,
  type ParcelSummary,
  type SeasonSummary,
} from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { parseDecimalNumber } from "@/lib/utils";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface NutrientBalanceCardProps {
  parcel: ParcelSummary;
  cropPresets: CropPresetSummary[];
  activeYearSeason: SeasonSummary | null;
  preferredUnits: PreferredUnitSystem;
}

const T_HA_PER_TON_ACRE = 2.2417023;
const KG_HA_PER_LB_ACRE = 1.12085116;

function formatRate(kgPerHa: number | null | undefined, units: PreferredUnitSystem): string {
  if (kgPerHa === null || kgPerHa === undefined || Number.isNaN(kgPerHa)) return "—";
  if (units === "imperial") {
    return `${(kgPerHa / KG_HA_PER_LB_ACRE).toFixed(1)} lb/ac`;
  }
  return `${kgPerHa.toFixed(1)} kg/ha`;
}

function formatTotalMass(kg: number | null | undefined, units: PreferredUnitSystem): string {
  if (kg === null || kg === undefined || Number.isNaN(kg)) return "—";
  if (units === "imperial") {
    return `${Math.round(kg * 2.20462262).toLocaleString("en-US")} lb`;
  }
  return `${Math.round(kg).toLocaleString("en-US")} kg`;
}

export function NutrientBalanceCard({
  parcel,
  cropPresets,
  activeYearSeason,
  preferredUnits,
}: NutrientBalanceCardProps) {
  const t = useTranslations("nutrientBalance");

  const defaultSlug = activeYearSeason?.crop_preset_slug ?? "";
  const [cropSlugOverride, setCropSlugOverride] = React.useState<string | null>(null);
  const cropSlug = cropSlugOverride ?? defaultSlug;
  const [targetYield, setTargetYield] = React.useState("");
  const [appliedN, setAppliedN] = React.useState("");
  const [appliedP, setAppliedP] = React.useState("");
  const [appliedK, setAppliedK] = React.useState("");
  const [loading, setLoading] = React.useState(false);
  const [loadingLogs, setLoadingLogs] = React.useState(false);
  const [logsNotice, setLogsNotice] = React.useState<{
    count: number;
    skipped: string[];
    scopeNote?: string | null;
  } | null>(null);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [response, setResponse] = React.useState<NutrientBalanceResponse | null>(null);

  async function handleLoadFromLogs() {
    setLoadingLogs(true);
    setErrorMsg(null);
    setLogsNotice(null);
    try {
      const res = await apiClient.GET("/api/v1/parcels/{parcel_id}/applied-nutrients", {
        params: {
          path: { parcel_id: parcel.id },
          query: activeYearSeason?.id ? { season_id: activeYearSeason.id } : undefined,
        },
      });
      if (res.data) {
        const d = res.data.data;
        const fromKgHa = (raw: string | number): string => {
          const val = parseDecimalNumber(raw) ?? 0;
          const converted = preferredUnits === "imperial" ? val / KG_HA_PER_LB_ACRE : val;
          return converted.toFixed(1);
        };
        setAppliedN(fromKgHa(d.applied_n_kg_ha));
        setAppliedP(fromKgHa(d.applied_p2o5_kg_ha));
        setAppliedK(fromKgHa(d.applied_k2o_kg_ha));
        setLogsNotice({
          count: d.fertilizer_application_count,
          skipped: d.skipped_non_mass_entries ?? [],
          scopeNote: d.scope_note ?? null,
        });
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, t("loadedFromLogsError")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, t("loadedFromLogsError")));
    } finally {
      setLoadingLogs(false);
    }
  }

  async function evaluateBalance(event?: React.FormEvent) {
    event?.preventDefault();
    setLoading(true);
    setErrorMsg(null);

    const parsedYield = Number.parseFloat(targetYield);
    const yieldTHa =
      Number.isFinite(parsedYield) && parsedYield > 0
        ? preferredUnits === "imperial"
          ? parsedYield * T_HA_PER_TON_ACRE
          : parsedYield
        : null;

    const toKgHa = (raw: string): number | null => {
      const trimmed = raw.trim();
      if (!trimmed) return null;
      const val = Number.parseFloat(trimmed);
      if (!Number.isFinite(val) || val < 0) return null;
      return preferredUnits === "imperial" ? val * KG_HA_PER_LB_ACRE : val;
    };

    try {
      const res = await apiClient.POST("/api/v1/parcels/{parcel_id}/soil/nutrient-balance", {
        params: { path: { parcel_id: parcel.id } },
        body: {
          crop_slug: cropSlug || null,
          target_yield_t_ha: yieldTHa,
          applied_n_kg_ha: toKgHa(appliedN),
          applied_p2o5_kg_ha: toKgHa(appliedP),
          applied_k2o_kg_ha: toKgHa(appliedK),
        },
      });
      if (res.data) {
        setResponse(res.data);
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, t("errorFallback")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, t("errorFallback")));
    } finally {
      setLoading(false);
    }
  }

  const data = response?.data ?? null;

  return (
    <section
      aria-label={t("title")}
      className="min-w-0 max-w-full overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)"
    >
      <div className="flex items-start justify-between gap-2 border-b border-(--lg-border) px-3.5 py-3">
        <div className="min-w-0">
          <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
            {t("title")}
          </h3>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("subtitle")}</p>
        </div>
        {response ? (
          <EpistemicBadge badge={response.provenance.epistemic_badge} />
        ) : (
          <EpistemicBadge badge="INSUFFICIENT_INPUTS" />
        )}
      </div>

      <div className="space-y-3 p-3.5">
        <form onSubmit={(e) => void evaluateBalance(e)} className="space-y-2.5">
          {errorMsg ? <InlineAlert variant="error">{errorMsg}</InlineAlert> : null}

          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            <FormField label={t("cropLabel")} htmlFor="nb-crop-slug">
              <select
                id="nb-crop-slug"
                value={cropSlug}
                onChange={(e) => setCropSlugOverride(e.target.value)}
                className="flex h-9 w-full rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
              >
                <option value="">{t("selectCropPlaceholder")}</option>
                {cropPresets.map((preset) => (
                  <option key={preset.slug} value={preset.slug}>
                    {preset.name}
                  </option>
                ))}
              </select>
            </FormField>

            <FormField
              label={
                preferredUnits === "imperial"
                  ? t("targetYieldLabelImperial")
                  : t("targetYieldLabelMetric")
              }
              htmlFor="nb-target-yield"
            >
              <Input
                id="nb-target-yield"
                type="number"
                step="any"
                min={0.01}
                value={targetYield}
                onChange={(e) => setTargetYield(e.target.value)}
                placeholder="5.0"
                className="h-9 text-xs tabular-data"
              />
            </FormField>
          </div>

          <div className="grid grid-cols-3 gap-2">
            <FormField
              label={preferredUnits === "imperial" ? t("appliedNLabelImperial") : t("appliedNLabelMetric")}
              htmlFor="nb-applied-n"
            >
              <Input
                id="nb-applied-n"
                type="number"
                step="any"
                min={0}
                value={appliedN}
                onChange={(e) => setAppliedN(e.target.value)}
                className="h-8 text-xs tabular-data"
              />
            </FormField>
            <FormField
              label={preferredUnits === "imperial" ? t("appliedPLabelImperial") : t("appliedPLabelMetric")}
              htmlFor="nb-applied-p"
            >
              <Input
                id="nb-applied-p"
                type="number"
                step="any"
                min={0}
                value={appliedP}
                onChange={(e) => setAppliedP(e.target.value)}
                className="h-8 text-xs tabular-data"
              />
            </FormField>
            <FormField
              label={preferredUnits === "imperial" ? t("appliedKLabelImperial") : t("appliedKLabelMetric")}
              htmlFor="nb-applied-k"
            >
              <Input
                id="nb-applied-k"
                type="number"
                step="any"
                min={0}
                value={appliedK}
                onChange={(e) => setAppliedK(e.target.value)}
                className="h-8 text-xs tabular-data"
              />
            </FormField>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={loadingLogs || loading}
              onClick={() => void handleLoadFromLogs()}
            >
              <ClipboardList className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              {loadingLogs ? t("loadingFromLogsButton") : t("loadFromLogsButton")}
            </Button>
            <Button type="submit" variant="secondary" size="sm" disabled={loading}>
              <Sprout className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              {loading ? t("computingButton") : t("computeButton")}
            </Button>
          </div>
          {logsNotice ? (
            <div className="flex flex-wrap items-center gap-2 rounded-[8px] border border-(--lg-badge-measured-border) bg-(--lg-badge-measured-bg) px-2.5 py-1.5 text-[11px] text-(--lg-badge-measured-text)">
              <EpistemicBadge badge="MEASURED" />
              <span>
                {logsNotice.count > 0
                  ? t("loadedFromLogsNote", { count: logsNotice.count })
                  : t("loadedFromLogsEmpty")}
              </span>
              {logsNotice.scopeNote ? (
                <span className="text-(--lg-ink-secondary)">({logsNotice.scopeNote})</span>
              ) : null}
              {logsNotice.skipped.length > 0 ? (
                <span className="text-(--lg-ink-secondary)">
                  ({logsNotice.skipped.join("; ")})
                </span>
              ) : null}
            </div>
          ) : null}
        </form>

        {data?.status === "insufficient_inputs" ? (
          <div className="space-y-2 rounded-[10px] border border-(--lg-badge-insufficient-border) bg-(--lg-badge-insufficient-bg) p-3 text-xs text-(--lg-badge-insufficient-text)">
            <div className="flex items-start gap-2 font-semibold">
              <FileWarning className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
              <span>{t("insufficientTitle")}</span>
            </div>
            <p className="leading-relaxed">{t("insufficientBody")}</p>
            {(data.missing_inputs ?? []).length > 0 ? (
              <ul className="tabular-data list-disc space-y-0.5 pl-4">
                {(data.missing_inputs ?? []).map((field) => (
                  <li key={field}>{field}</li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}

        {data?.status === "computed" ? (
          <div className="space-y-2.5">
            {data.nitrogen_fixing ? (
              <InlineAlert variant="info">{t("legumeNotice")}</InlineAlert>
            ) : null}

            <div className="min-w-0 max-w-full overflow-x-auto rounded-[8px] border border-(--lg-border)">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-(--lg-border) bg-(--lg-canvas) text-[11px] text-(--lg-ink-secondary)">
                  <tr>
                    <th className="px-2.5 py-2 font-medium">{t("colNutrient")}</th>
                    <th className="px-2.5 py-2 font-medium">{t("colRemoval")}</th>
                    <th className="px-2.5 py-2 font-medium">{t("colApplied")}</th>
                    <th className="px-2.5 py-2 font-medium">{t("colNet")}</th>
                    <th className="px-2.5 py-2 font-medium">{t("colParcelTotal")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-(--lg-border)">
                  {(data.lines ?? []).map((line) => (
                    <tr key={line.nutrient} className="bg-(--lg-surface)">
                      <td className="tabular-data px-2.5 py-2 font-semibold text-(--lg-ink-primary)">
                        {line.nutrient}
                      </td>
                      <td className="tabular-data px-2.5 py-2 text-(--lg-ink-secondary)">
                        {formatRate(line.crop_removal_kg_ha, preferredUnits)}
                      </td>
                      <td className="tabular-data px-2.5 py-2 text-(--lg-ink-primary)">
                        {formatRate(line.applied_kg_ha, preferredUnits)}
                      </td>
                      <td className="tabular-data px-2.5 py-2 font-semibold text-(--lg-ink-primary)">
                        {line.net_balance_kg_ha !== null && line.net_balance_kg_ha !== undefined
                          ? `${line.net_balance_kg_ha >= 0 ? "+" : ""}${formatRate(
                              line.net_balance_kg_ha,
                              preferredUnits,
                            )}`
                          : "—"}
                      </td>
                      <td className="tabular-data px-2.5 py-2 text-(--lg-ink-secondary)">
                        {line.net_balance_parcel_kg !== null &&
                        line.net_balance_parcel_kg !== undefined
                          ? `${line.net_balance_parcel_kg >= 0 ? "+" : ""}${formatTotalMass(
                              line.net_balance_parcel_kg,
                              preferredUnits,
                            )}`
                          : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}
      </div>

      {response ? <ProvenanceStrip provenance={normalizeProvenance(response.provenance)} /> : null}
    </section>
  );
}
