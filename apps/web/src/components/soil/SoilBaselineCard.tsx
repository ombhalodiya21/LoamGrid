// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { Info } from "lucide-react";
import { useTranslations } from "next-intl";
import type { SoilEstimatesResponse, SoilPropertyCode } from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import { cn } from "@/lib/utils";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { InlineAlert } from "@/components/ui/inline-alert";

export interface SoilBaselineCardProps {
  response: SoilEstimatesResponse | null;
  isLoading: boolean;
  error: string | null;
  requestId?: string | null;
  selectedProperty: SoilPropertyCode;
  onSelectProperty: (prop: SoilPropertyCode) => void;
  onRetry?: () => void;
}

const SHORT_PROP_LABELS: Record<SoilPropertyCode, string> = {
  phh2o: "pH",
  soc: "SOC",
  clay: "Clay",
  sand: "Sand",
  silt: "Silt",
  bdod: "Bulk Dens.",
  cec: "CEC",
  nitrogen: "Total N",
};

function formatSoilVal(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return Number.isInteger(val) ? String(val) : val.toFixed(2).replace(/\.?0+$/, "");
}

export function SoilBaselineCard({
  response,
  isLoading,
  error,
  requestId,
  selectedProperty,
  onSelectProperty,
  onRetry,
}: SoilBaselineCardProps) {
  const t = useTranslations("soil");

  const data = response?.data ?? null;
  const properties = React.useMemo(() => data?.properties ?? [], [data]);
  const activeSeries =
    properties.find((p) => p.property_code === selectedProperty) ?? properties[0] ?? null;

  let panelStatus: DataPanelStatus = "ready";
  if (isLoading && !response) {
    panelStatus = "loading";
  } else if (error && !response) {
    panelStatus = "error";
  } else if (!data || data.status === "not_synced" || properties.length === 0) {
    panelStatus = "empty";
  } else if (data.is_stale_cache) {
    panelStatus = "stale";
  }

  return (
    <section
      aria-label={t("baselineTitle")}
      className="min-w-0 max-w-full overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)"
    >
      <div className="flex items-start justify-between gap-2 border-b border-(--lg-border) px-3.5 py-3">
        <div className="min-w-0">
          <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
            {t("baselineTitle")}
          </h3>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("baselineSubtitle")}</p>
        </div>
        {response ? (
          <EpistemicBadge badge={response.provenance.epistemic_badge} />
        ) : null}
      </div>

      <div className="border-b border-(--lg-border) bg-(--lg-canvas) px-3.5 py-2 text-[11px] leading-relaxed text-(--lg-ink-secondary)">
        <span className="inline-flex items-start gap-1.5">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
          <span>{t("baselineDisclaimer")}</span>
        </span>
      </div>

      <div className="min-w-0 max-w-full p-3.5">
        <DataPanel
          status={panelStatus}
          staleUpdatedAt={response?.provenance.retrieved_at}
          emptyTitle={t("emptyTitle")}
          emptyDescription={t("emptyBody")}
          errorMessage={error}
          requestId={requestId}
          onRetry={onRetry}
          onRefresh={onRetry}
          minHeightClassName="min-h-[140px]"
        >
          {data && activeSeries ? (
            <div className="space-y-3">
              {data.latest_job_error_code && data.is_stale_cache ? (
                <InlineAlert variant="warning">
                  {data.latest_job_error_code}
                </InlineAlert>
              ) : null}

              {data.inferred_topsoil_texture ? (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3 py-2 text-xs">
                  <span className="text-(--lg-ink-secondary)">{t("inferredTextureLabel")}</span>
                  <div className="flex items-center gap-1.5">
                    <span className="font-semibold text-(--lg-ink-primary)">
                      {data.inferred_topsoil_texture}
                    </span>
                    <EpistemicBadge badge="ESTIMATED" />
                  </div>
                </div>
              ) : null}

              <div className="flex flex-wrap gap-1.5" role="group" aria-label={t("baselineTitle")}>
                {properties.map((prop) => {
                  const isActive = prop.property_code === activeSeries.property_code;
                  return (
                    <button
                      key={prop.property_code}
                      type="button"
                      onClick={() => onSelectProperty(prop.property_code)}
                      aria-pressed={isActive}
                      className={cn(
                        "rounded-[8px] border px-2.5 py-1 text-[11px] font-medium transition-colors duration-150",
                        isActive
                          ? "border-(--lg-pine) bg-(--lg-pine-soft) text-(--lg-pine)"
                          : "border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)",
                      )}
                    >
                      {SHORT_PROP_LABELS[prop.property_code] ?? prop.label}
                    </button>
                  );
                })}
              </div>

              <div className="min-w-0 max-w-full overflow-x-auto rounded-[8px] border border-(--lg-border)">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-(--lg-border) bg-(--lg-canvas) text-[11px] text-(--lg-ink-secondary)">
                    <tr>
                      <th className="px-2.5 py-2 font-medium">{t("depthColumn")}</th>
                      <th className="px-2.5 py-2 font-medium">{t("meanColumn")}</th>
                      <th className="px-2.5 py-2 font-medium">{t("intervalColumn")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-(--lg-border)">
                    {(activeSeries.depths ?? []).map((depth) => (
                      <tr key={depth.depth_label} className="bg-(--lg-surface)">
                        <td className="tabular-data px-2.5 py-2 font-medium text-(--lg-ink-primary)">
                          {depth.depth_label}
                        </td>
                        {depth.status === "unavailable_masked" || depth.mean_value === null ? (
                          <td colSpan={2} className="px-2.5 py-2">
                            <span className="inline-flex items-center gap-1.5">
                              <EpistemicBadge badge="UNAVAILABLE" />
                              <span className="text-[11px] text-(--lg-ink-muted)">
                                {t("maskedUnavailable")}
                              </span>
                            </span>
                          </td>
                        ) : (
                          <>
                            <td className="tabular-data px-2.5 py-2 font-semibold text-(--lg-ink-primary)">
                              {formatSoilVal(depth.mean_value)} {depth.unit}
                            </td>
                            <td className="tabular-data px-2.5 py-2 text-(--lg-ink-secondary)">
                              {formatSoilVal(depth.q05_value)} – {formatSoilVal(depth.q95_value)}{" "}
                              {depth.unit}
                            </td>
                          </>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </DataPanel>
      </div>

      {response ? <ProvenanceStrip provenance={normalizeProvenance(response.provenance)} /> : null}
    </section>
  );
}
