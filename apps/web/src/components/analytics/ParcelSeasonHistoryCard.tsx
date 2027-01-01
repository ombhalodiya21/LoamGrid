// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { AlertTriangle, ArrowRight, History } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  type MultiSeasonAnalyticsResponse,
} from "@/lib/api/client";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { formatYield, parseDecimalNumber } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";

export interface ParcelSeasonHistoryCardProps {
  parcelId: string;
  preferredUnits: PreferredUnitSystem;
}

export function ParcelSeasonHistoryCard({
  parcelId,
  preferredUnits,
}: ParcelSeasonHistoryCardProps) {
  const t = useTranslations("analytics");
  const tr = useTranslations("rotation");

  const [payload, setPayload] = React.useState<{
    parcelId: string;
    data: MultiSeasonAnalyticsResponse["data"] | null;
  } | null>(null);

  React.useEffect(() => {
    let cancelled = false;
    void apiClient
      .GET("/api/v1/parcels/{parcel_id}/analytics/multi-season", {
        params: { path: { parcel_id: parcelId } },
      })
      .then((res) => {
        if (!cancelled && res.data) {
          setPayload({ parcelId, data: res.data.data });
        }
      })
      .catch(() => {
        if (!cancelled) {
          setPayload({ parcelId, data: null });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [parcelId]);

  const data = payload?.parcelId === parcelId ? payload.data : null;
  const rollups = data?.parcel_rollups ?? [];
  const yearly = data?.yearly_farm_series ?? [];
  const rotation = data?.rotation_summary ?? null;

  const latestActivePoint =
    [...yearly].reverse().find((pt) => pt.has_seasons) ?? null;
  const calibratedCount = rollups.filter(
    (r) => r.calibration_status === "calibrated",
  ).length;

  return (
    <div
      data-testid="parcel-season-history-card"
      className="space-y-3 rounded-[12px] border border-(--lg-border) bg-(--lg-canvas) p-3.5 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-0.5">
          <div className="flex items-center gap-1.5 font-semibold text-(--lg-ink-primary)">
            <History className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            <span>{t("parcelCardTitle")}</span>
          </div>
          <p className="text-[11px] text-(--lg-ink-secondary)">{t("parcelCardSubtitle")}</p>
        </div>
        {rotation && rotation.consecutive_same_crop_count >= 2 ? (
          <span
            style={{
              backgroundColor: "var(--lg-badge-provisional-bg)",
              borderColor: "var(--lg-badge-provisional-border)",
              color: "var(--lg-badge-provisional-text)",
            }}
            className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold"
          >
            <AlertTriangle className="h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />
            <span>{rotation.consecutive_same_crop_count}x</span>
          </span>
        ) : null}
      </div>

      {rollups.length === 0 ? (
        <p className="text-[11px] text-(--lg-ink-muted)">{t("parcelCardEmpty")}</p>
      ) : (
        <div className="space-y-2.5">
          <div className="flex flex-wrap gap-1.5">
            {rollups.map((r) => (
              <Badge key={r.season_id} variant={r.calibration_status === "calibrated" ? "pine" : "neutral"}>
                <span className="tabular-data">{r.season_year}</span>
                <span>· {r.crop_name}</span>
                <span className="text-[10px]">({tr(`families.${r.crop_family}`)})</span>
              </Badge>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <div className="min-w-0 rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-2.5 py-2">
              <div className="text-[10px] text-(--lg-ink-muted)">{t("parcelCardLatestYield")}</div>
              <div className="tabular-data mt-0.5 font-semibold text-(--lg-ink-primary)">
                {formatYield(latestActivePoint?.weighted_yield_t_ha, preferredUnits)}
              </div>
              {latestActivePoint?.yoy_yield_delta?.pct_delta ? (
                <div className="tabular-data text-[10px] text-(--lg-pine)">
                  YoY {Number(latestActivePoint.yoy_yield_delta.pct_delta) > 0 ? "+" : ""}
                  {latestActivePoint.yoy_yield_delta.pct_delta}%
                </div>
              ) : null}
            </div>

            <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-2.5 py-2">
              <div className="text-[10px] text-(--lg-ink-muted)">{t("parcelCardLatestWue")}</div>
              <div className="tabular-data mt-0.5 font-semibold text-(--lg-ink-primary)">
                {(() => {
                  const n = parseDecimalNumber(latestActivePoint?.weighted_wue_kg_m3);
                  return n !== null ? `${n.toFixed(3)} kg/m3` : "—";
                })()}
              </div>
              {latestActivePoint?.yoy_wue_delta?.pct_delta ? (
                <div className="tabular-data text-[10px] text-(--lg-pine)">
                  YoY {Number(latestActivePoint.yoy_wue_delta.pct_delta) > 0 ? "+" : ""}
                  {latestActivePoint.yoy_wue_delta.pct_delta}%
                </div>
              ) : null}
            </div>

            <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-2.5 py-2">
              <div className="text-[10px] text-(--lg-ink-muted)">
                {t("parcelCardCalibrationCount")}
              </div>
              <div className="tabular-data mt-0.5 font-semibold text-(--lg-ink-primary)">
                {t("summaryRatioValue", {
                  calibrated: calibratedCount,
                  total: rollups.length,
                })}
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="pt-0.5">
        <Link
          href={`/app/analytics?parcelId=${encodeURIComponent(parcelId)}`}
          className="inline-flex items-center gap-1 text-xs font-semibold text-(--lg-pine) hover:underline"
        >
          <span>{t("parcelCardOpenLink")}</span>
          <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
        </Link>
      </div>
    </div>
  );
}
