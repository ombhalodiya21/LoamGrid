// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { ArrowRight } from "lucide-react";
import { useTranslations } from "next-intl";
import type { SpectralAnomaliesResponse, SpectralIndexCode } from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Button } from "@/components/ui/button";

export interface SatelliteAlertsCardProps {
  anomalies: SpectralAnomaliesResponse | null;
  onInspectPass: (sceneId: string, indexCode: SpectralIndexCode) => void;
}

export function SatelliteAlertsCard({
  anomalies,
  onInspectPass,
}: SatelliteAlertsCardProps) {
  const ta = useTranslations("anomalies");
  const tsp = useTranslations("spectral");

  const alerts = anomalies?.data.alerts ?? [];

  return (
    <section className="overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)">
      <div className="flex items-start justify-between gap-2 px-3.5 py-3 text-xs">
        <div>
          <h4 className="font-display font-semibold text-(--lg-ink-primary)">{ta("title")}</h4>
          <p className="mt-0.5 text-[11px] text-(--lg-ink-secondary)">{ta("subtitle")}</p>
        </div>
        {anomalies ? (
          <EpistemicBadge badge={anomalies.provenance.epistemic_badge} />
        ) : null}
      </div>

      <div className="space-y-2.5 px-3.5 pb-3.5 text-xs">
        {alerts.length === 0 ? (
          <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-3">
            <div className="font-semibold text-(--lg-ink-primary)">{ta("emptyTitle")}</div>
            <p className="mt-1 text-[11px] text-(--lg-ink-secondary)">{ta("emptyBody")}</p>
          </div>
        ) : (
          alerts.map((alert) => (
            <article
              key={`${alert.rule_code}-${alert.current_scene_id}`}
              className="rounded-[8px] border border-(--lg-badge-inspect-border) bg-(--lg-badge-inspect-bg)/35 p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <EpistemicBadge badge="INSPECT" />
                  <span className="font-display font-semibold text-(--lg-ink-primary)">
                    {alert.title}
                  </span>
                </div>

                <span className="tabular-data rounded-full border border-(--lg-badge-inspect-border) bg-(--lg-surface) px-2 py-0.5 text-[11px] font-semibold text-(--lg-badge-inspect-text)">
                  {alert.index_code.toUpperCase()} {alert.delta_value >= 0 ? "+" : ""}
                  {alert.delta_value.toFixed(3)}
                </span>
              </div>

              <p className="mt-2 leading-relaxed text-(--lg-ink-secondary)">{alert.reason}</p>

              <div className="tabular-data mt-2 grid grid-cols-2 gap-2 rounded-[6px] border border-(--lg-border) bg-(--lg-surface) p-2 text-[11px]">
                <div>
                  <div className="text-[10px] text-(--lg-ink-muted)">
                    {ta("previousPassLabel")}
                  </div>
                  <div className="font-medium text-(--lg-ink-primary)">
                    {alert.previous_acquired_at.slice(0, 10)} ·{" "}
                    {Math.round(alert.previous_valid_pixel_fraction * 100)}% px
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-(--lg-ink-muted)">
                    {ta("currentPassLabel")}
                  </div>
                  <div className="font-medium text-(--lg-ink-primary)">
                    {alert.current_acquired_at.slice(0, 10)} ·{" "}
                    {Math.round(alert.current_valid_pixel_fraction * 100)}% px
                  </div>
                </div>
              </div>

              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5">
                  {alert.native_resolution_m === 20 ? (
                    <span className="tabular-data rounded-full border border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) px-2 py-0.5 text-[10px] font-semibold text-(--lg-badge-estimated-text)">
                      {tsp("native20mBadge")}
                    </span>
                  ) : null}
                  <span className="tabular-data text-[10px] text-(--lg-ink-muted)">
                    {ta("gapDaysLabel", { days: alert.days_between_passes.toFixed(0) })}
                  </span>
                </div>

                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() =>
                    onInspectPass(
                      alert.current_scene_id,
                      alert.index_code as SpectralIndexCode,
                    )
                  }
                  className="h-7 px-2.5 text-[11px]"
                >
                  <span>{ta("inspectPassButton")}</span>
                  <ArrowRight className="h-3 w-3 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                </Button>
              </div>
            </article>
          ))
        )}
      </div>

      {anomalies ? (
        <ProvenanceStrip provenance={normalizeProvenance(anomalies.provenance)} />
      ) : null}
    </section>
  );
}
