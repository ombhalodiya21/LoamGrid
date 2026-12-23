// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { ShieldAlert } from "lucide-react";
import { useTranslations } from "next-intl";
import type { DiseaseScreeningResponse } from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import { formatDepthMm, type UnitPreference } from "@/lib/utils";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Badge } from "@/components/ui/badge";

export interface DiseaseScreeningCardProps {
  response: DiseaseScreeningResponse | null;
  isLoading: boolean;
  error: string | null;
  requestId?: string | null;
  preferredUnits: UnitPreference;
  onRetry?: () => void;
}

export function DiseaseScreeningCard({
  response,
  isLoading,
  error,
  requestId,
  preferredUnits,
  onRetry,
}: DiseaseScreeningCardProps) {
  const t = useTranslations("diseaseScreening");
  const data = response?.data ?? null;

  let panelStatus: DataPanelStatus = "ready";
  if (isLoading && !response) {
    panelStatus = "loading";
  } else if (error && !response) {
    panelStatus = "error";
  } else if (data?.is_stale_cache) {
    panelStatus = "stale";
  }

  return (
    <section
      aria-label={t("title")}
      className="overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)"
    >
      <div className="flex items-start justify-between gap-2 border-b border-(--lg-border) px-3.5 py-3">
        <div className="min-w-0">
          <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
            {t("title")}
          </h3>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("subtitle")}</p>
        </div>
        <EpistemicBadge badge="PROVISIONAL" />
      </div>

      <div className="p-3.5">
        <DataPanel
          status={panelStatus}
          staleUpdatedAt={response?.provenance.retrieved_at}
          errorMessage={error}
          requestId={requestId}
          onRetry={onRetry}
          onRefresh={onRetry}
          minHeightClassName="min-h-[100px]"
        >
          {data ? (
            <div className="space-y-3 text-xs">
              <div className="grid grid-cols-3 gap-2">
                <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2">
                  <div className="text-[11px] text-(--lg-ink-muted)">{t("riskLabel")}</div>
                  <div className="mt-0.5 font-semibold text-(--lg-ink-primary)">
                    {t(`levels.${data.risk_level}`)}
                  </div>
                </div>
                <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2">
                  <div className="text-[11px] text-(--lg-ink-muted)">{t("matchedHoursLabel")}</div>
                  <div className="tabular-data mt-0.5 font-semibold text-(--lg-ink-primary)">
                    {data.matched_hours}h / {data.evaluated_hours}h
                  </div>
                </div>
                <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2">
                  <div className="text-[11px] text-(--lg-ink-muted)">{t("precip48hLabel")}</div>
                  <div className="tabular-data mt-0.5 font-semibold text-(--lg-ink-primary)">
                    {formatDepthMm(data.precip_48h_mm, preferredUnits)}
                  </div>
                </div>
              </div>

              {(data.rules ?? []).length > 0 ? (
                <div className="space-y-1.5">
                  <div className="text-[11px] font-semibold text-(--lg-ink-secondary)">
                    {t("thresholdsHeading")}
                  </div>
                  {(data.rules ?? []).map((rule) => (
                    <div
                      key={rule.rule_id}
                      className="flex items-start justify-between gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-2.5 py-2"
                    >
                      <div className="min-w-0">
                        <div className="font-medium text-(--lg-ink-primary)">{rule.label}</div>
                        <div className="tabular-data text-[11px] text-(--lg-ink-muted)">
                          {rule.threshold_summary}
                        </div>
                      </div>
                      <Badge variant={rule.triggered ? "neutral" : "neutral"} className="shrink-0">
                        {rule.triggered ? t("triggered") : t("notTriggered")}
                      </Badge>
                    </div>
                  ))}
                </div>
              ) : null}

              <div className="flex items-start gap-2 rounded-[8px] border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) p-2.5 text-[11px] leading-relaxed text-(--lg-badge-provisional-text)">
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                <span>{data.disclaimer}</span>
              </div>
            </div>
          ) : null}
        </DataPanel>
      </div>

      {response ? <ProvenanceStrip provenance={normalizeProvenance(response.provenance)} /> : null}
    </section>
  );
}
