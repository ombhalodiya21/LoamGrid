// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { AlertTriangle, Repeat } from "lucide-react";
import { useTranslations } from "next-intl";
import type { CropRotationFamily, CropRotationMatrixData } from "@/lib/api/client";
import { formatYield, type UnitPreference } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export interface CropRotationMatrixProps {
  matrix: CropRotationMatrixData;
  preferredUnits: UnitPreference;
}

const FAMILY_PILL_STYLES: Record<
  CropRotationFamily,
  { bg: string; border: string; text: string }
> = {
  cereal: { bg: "#FEF6E4", border: "#E9C77B", text: "#7A4E0B" },
  legume: { bg: "#EAF4EB", border: "#9CC9A0", text: "#155734" },
  oilseed: { bg: "#EEF4FB", border: "#93C5FD", text: "#1E40AF" },
  fiber: { bg: "#F1F5F9", border: "#CBD5E1", text: "#334155" },
  root_tuber: { bg: "#FBF0EC", border: "#E6A993", text: "#8A3418" },
  vegetable: { bg: "#F5EDF7", border: "#C9A3CF", text: "#5C2E63" },
  forage: { bg: "#E9F5F3", border: "#8CC9C2", text: "#165C55" },
  other: { bg: "#F0F2EC", border: "#CDD4C7", text: "#4A554E" },
};

export function CropRotationMatrix({
  matrix,
  preferredUnits,
}: CropRotationMatrixProps) {
  const t = useTranslations("rotation");

  const years = matrix.years;

  return (
    <Card className="min-w-0 max-w-full overflow-hidden" data-testid="crop-rotation-matrix">
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3 border-b border-(--lg-border)">
        <div className="space-y-1">
          <CardTitle className="flex items-center gap-2">
            <Repeat className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            <span>{t("sectionTitle")}</span>
          </CardTitle>
          <p className="text-xs text-(--lg-ink-secondary)">{t("sectionSubtitle")}</p>
        </div>

        <Badge variant={matrix.parcels_with_streak_count > 0 ? "neutral" : "pine"}>
          {matrix.parcels_with_streak_count > 0
            ? t("streakCountBadge", { count: matrix.parcels_with_streak_count })
            : t("noStreaksBadge")}
        </Badge>
      </CardHeader>

      <CardContent className="p-0">
        <div className="min-w-0 max-w-full overflow-x-auto">
          <table className="w-full min-w-[680px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-(--lg-border) bg-(--lg-canvas)">
                <th className="px-4 py-2.5 font-semibold text-(--lg-ink-primary)">
                  {t("colParcel")}
                </th>
                {years.map((yr) => (
                  <th
                    key={yr}
                    className="tabular-data px-3 py-2.5 font-semibold text-(--lg-ink-primary)"
                  >
                    {yr}
                  </th>
                ))}
                <th className="px-3 py-2.5 font-semibold text-(--lg-ink-primary)">
                  {t("colDiversity")}
                </th>
                <th className="px-4 py-2.5 font-semibold text-(--lg-ink-primary)">
                  {t("colObservation")}
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-(--lg-border)">
              {matrix.parcels.map((row) => {
                const byYear = new Map<number, typeof row.seasons>();
                for (const s of row.seasons) {
                  const arr = byYear.get(s.season_year) ?? [];
                  arr.push(s);
                  byYear.set(s.season_year, arr);
                }

                return (
                  <tr key={row.parcel_id} className="align-top hover:bg-(--lg-canvas)">
                    <td className="px-4 py-3">
                      <div className="font-semibold text-(--lg-ink-primary)">{row.parcel_name}</div>
                      <div className="tabular-data text-[11px] text-(--lg-ink-muted)">
                        {row.parcel_code}
                      </div>
                    </td>

                    {years.map((yr) => {
                      const cells = byYear.get(yr) ?? [];
                      if (cells.length === 0) {
                        return (
                          <td key={yr} className="px-3 py-3 text-[11px] text-(--lg-ink-muted)">
                            {t("fallowCell")}
                          </td>
                        );
                      }

                      return (
                        <td key={yr} className="space-y-1.5 px-3 py-3">
                          {cells.map((cell) => {
                            const style =
                              FAMILY_PILL_STYLES[cell.crop_family] ?? FAMILY_PILL_STYLES.other;
                            const isCal = cell.calibration_status === "calibrated";
                            return (
                              <div
                                key={cell.season_id}
                                className="space-y-1 rounded-[8px] border border-(--lg-border) bg-(--lg-surface) p-2"
                              >
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="font-semibold text-(--lg-ink-primary)">
                                    {cell.crop_name}
                                  </span>
                                  <span
                                    style={{
                                      backgroundColor: style.bg,
                                      borderColor: style.border,
                                      color: style.text,
                                    }}
                                    className="inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold"
                                  >
                                    {t(`families.${cell.crop_family}`)}
                                  </span>
                                </div>
                                <div className="tabular-data flex flex-wrap items-center gap-2 text-[11px] text-(--lg-ink-secondary)">
                                  <span>{formatYield(cell.yield_t_ha, preferredUnits)}</span>
                                  <span className="text-(--lg-ink-muted)">
                                    {isCal ? t("calibratedDotLabel") : t("uncalibratedDotLabel")}
                                  </span>
                                </div>
                              </div>
                            );
                          })}
                        </td>
                      );
                    })}

                    <td className="tabular-data px-3 py-3 text-(--lg-ink-primary)">
                      {row.distinct_crop_count} / {row.distinct_family_count}
                    </td>

                    <td className="px-4 py-3">
                      {(() => {
                        const streaks = row.streaks ?? [];
                        const observations = row.observations ?? [];
                        if (row.consecutive_same_crop_count >= 2 && streaks.length > 0) {
                          return (
                            <div className="space-y-1.5">
                              <div className="flex flex-wrap gap-1">
                                {streaks.map((st) => (
                                  <span
                                    key={`${st.crop_slug}-${st.start_year}`}
                                    style={{
                                      backgroundColor: "var(--lg-badge-provisional-bg)",
                                      borderColor: "var(--lg-badge-provisional-border)",
                                      color: "var(--lg-badge-provisional-text)",
                                    }}
                                    className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold"
                                  >
                                    <AlertTriangle className="h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                                    <span>
                                      {t("streakBadge", {
                                        count: st.season_count,
                                        crop: st.crop_name,
                                      })}
                                    </span>
                                  </span>
                                ))}
                              </div>
                              {observations.map((obs) => (
                                <p key={obs} className="text-[11px] leading-snug text-(--lg-ink-secondary)">
                                  {obs}
                                </p>
                              ))}
                            </div>
                          );
                        }
                        return (
                          <span className="text-[11px] text-(--lg-ink-muted)">
                            {t("noObservation")}
                          </span>
                        );
                      })()}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </CardContent>
    </Card>
  );
}
