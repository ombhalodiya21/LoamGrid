// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import type { FarmQuotaStatusResponse } from "@/lib/api/client";
import { useOptionalAuth } from "@/lib/auth/auth-context";
import { convertAreaHa, type PreferredUnitSystem } from "@/lib/map/units";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export interface QuotaUsageCardProps {
  quotas: FarmQuotaStatusResponse;
  preferredUnits?: PreferredUnitSystem;
  className?: string;
}

interface QuotaRowProps {
  label: string;
  used: number;
  limit: number;
  unitLabel?: string;
  fractionDigits?: number;
}

function QuotaProgressRow({
  label,
  used,
  limit,
  unitLabel,
  fractionDigits = 0,
}: QuotaRowProps) {
  const ratio = limit > 0 ? Math.min(1, Math.max(0, used / limit)) : 0;
  const pct = Math.round(ratio * 100);
  const usedDisplay = used.toFixed(fractionDigits);
  const limitDisplay = limit.toFixed(fractionDigits);

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
        <span className="font-medium text-(--lg-ink-secondary)">{label}</span>
        <span className="tabular-data font-semibold text-(--lg-ink-primary)">
          {usedDisplay} / {limitDisplay}
          {unitLabel ? ` ${unitLabel}` : ""}
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-(--lg-surface-muted)">
        <div
          role="progressbar"
          aria-label={label}
          aria-valuenow={Math.min(used, limit)}
          aria-valuemin={0}
          aria-valuemax={limit}
          style={{ width: `${pct}%` }}
          className="h-full rounded-full bg-(--lg-pine) transition-all duration-150"
        />
      </div>
    </div>
  );
}

export function QuotaUsageCard({ quotas, preferredUnits, className }: QuotaUsageCardProps) {
  const t = useTranslations("quotas");
  const auth = useOptionalAuth();
  const units: PreferredUnitSystem =
    preferredUnits ?? (auth?.user?.preferred_units === "imperial" ? "imperial" : "metric");
  const areaUnitLabel = units === "imperial" ? t("unitAc") : t("unitHa");

  const usedTotalArea = convertAreaHa(quotas.total_area_ha_used, units);
  const limitTotalArea = convertAreaHa(quotas.limits.max_total_area_ha, units);
  const limitSingleParcelArea = convertAreaHa(quotas.limits.max_parcel_area_ha, units);

  return (
    <Card className={className}>
      <CardHeader>
        <div>
          <CardTitle>{t("title")}</CardTitle>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("subtitle")}</p>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <QuotaProgressRow
          label={t("parcelsLabel")}
          used={quotas.parcels_used}
          limit={quotas.limits.max_parcels}
        />

        <QuotaProgressRow
          label={t("totalAreaLabel")}
          used={usedTotalArea}
          limit={limitTotalArea}
          unitLabel={areaUnitLabel}
          fractionDigits={1}
        />

        <QuotaProgressRow
          label={t("dailyStacLabel")}
          used={quotas.daily_stac_jobs_used}
          limit={quotas.limits.max_daily_stac_jobs}
          unitLabel={t("unitJobs")}
        />

        <QuotaProgressRow
          label={t("storageLabel")}
          used={quotas.storage_mb_used}
          limit={quotas.limits.max_storage_mb}
          unitLabel={t("unitMb")}
          fractionDigits={1}
        />

        <div className="flex items-center justify-between border-t border-(--lg-border) pt-3 text-xs">
          <span className="text-(--lg-ink-secondary)">{t("maxParcelAreaLabel")}</span>
          <span className="tabular-data font-semibold text-(--lg-ink-primary)">
            {limitSingleParcelArea.toFixed(1)} {areaUnitLabel}
          </span>
        </div>
      </CardContent>
    </Card>
  );
}
