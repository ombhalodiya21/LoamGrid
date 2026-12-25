// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { Crosshair, MapPin } from "lucide-react";
import { useTranslations } from "next-intl";
import type { LocationSource } from "@/lib/api/client";
import { cn } from "@/lib/utils";

export interface GpsAccuracyBadgeProps {
  accuracyM: number | null | undefined;
  locationSource: LocationSource;
  className?: string;
}

export function GpsAccuracyBadge({
  accuracyM,
  locationSource,
  className,
}: GpsAccuracyBadgeProps) {
  const tg = useTranslations("gps");

  if (locationSource === "parcel_label_point" || (locationSource !== "gps_live" && accuracyM == null)) {
    return (
      <span
        data-testid="gps-accuracy-badge"
        data-tier="pin"
        className={cn(
          "tabular-data inline-flex items-center gap-1 rounded-full border border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) px-2 py-0.5 text-[11px] font-medium text-(--lg-badge-estimated-text)",
          className,
        )}
      >
        <MapPin className="h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />
        <span>
          {locationSource === "parcel_label_point" ? tg("parcelPinBadge") : tg("manualPinBadge")}
        </span>
      </span>
    );
  }

  if (accuracyM == null) {
    return (
      <span
        data-testid="gps-accuracy-badge"
        data-tier="pin"
        className={cn(
          "tabular-data inline-flex items-center gap-1 rounded-full border border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) px-2 py-0.5 text-[11px] font-medium text-(--lg-badge-estimated-text)",
          className,
        )}
      >
        <MapPin className="h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />
        <span>{tg("manualPinBadge")}</span>
      </span>
    );
  }

  const meters = Math.round(accuracyM);
  const tier = accuracyM <= 15 ? "high" : accuracyM <= 35 ? "moderate" : "low";
  const badgeClasses =
    tier === "high"
      ? "border-(--lg-badge-measured-border) bg-(--lg-badge-measured-bg) text-(--lg-badge-measured-text)"
      : tier === "moderate"
        ? "border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) text-(--lg-badge-provisional-text)"
        : "border-(--lg-badge-inspect-border) bg-(--lg-badge-inspect-bg) text-(--lg-badge-inspect-text)";

  const label =
    tier === "high"
      ? tg("highBadge", { meters })
      : tier === "moderate"
        ? tg("moderateBadge", { meters })
        : tg("lowBadge", { meters });

  return (
    <span
      data-testid="gps-accuracy-badge"
      data-tier={tier}
      className={cn(
        "tabular-data inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium",
        badgeClasses,
        className,
      )}
    >
      <Crosshair className="h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}
