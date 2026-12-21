// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import { useTranslations } from "next-intl";
import { cn } from "@/lib/utils";

export interface ParcelListRowPreviewProps {
  name: string;
  areaHa: number;
  areaLabel?: string;
  cropName: string;
  growthStage: string;
  previousCrop: string;
  cropColorHex: string;
  statusTone?: "nominal" | "inspect";
  selected?: boolean;
  onClick?: () => void;
}

export function ParcelListRowPreview({
  name,
  areaHa,
  areaLabel,
  cropName,
  growthStage,
  previousCrop,
  cropColorHex,
  statusTone = "nominal",
  selected = false,
  onClick,
}: ParcelListRowPreviewProps) {
  const t = useTranslations("workspace");
  const Tag = onClick ? "button" : "div";

  return (
    <Tag
      {...(onClick ? { type: "button" as const, onClick } : {})}
      className={cn(
        "w-full border-b border-(--lg-border) px-3 py-2.5 text-left transition-colors duration-150",
        selected
          ? "bg-(--lg-pine-soft)"
          : "bg-(--lg-surface) hover:bg-(--lg-canvas)",
        onClick
          ? "focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-(--lg-pine)"
          : "",
      )}
    >
      {/* Line 1: Parcel Name + tabular-nums area */}
      <div className="flex items-baseline justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <span
            aria-hidden="true"
            style={{ backgroundColor: cropColorHex }}
            className="h-2.5 w-2.5 shrink-0 rounded-[3px] border border-[rgba(20,28,22,0.25)]"
          />
          <span className="truncate font-display text-sm font-semibold text-(--lg-ink-primary)">
            {name}
          </span>
        </div>
        <span className="tabular-data shrink-0 text-xs font-medium text-(--lg-ink-primary)">
          {areaLabel ?? `${areaHa.toFixed(2)} ha`}
        </span>
      </div>

      {/* Line 2: Current Crop · Stage */}
      <div className="mt-0.5 truncate pl-4.5 text-xs text-(--lg-ink-secondary)">
        {cropName} · {growthStage}
      </div>

      {/* Line 3: Muted Previous Crop + single status dot */}
      <div className="mt-0.5 flex items-center justify-between gap-2 pl-4.5 text-[11px] text-(--lg-ink-muted)">
        <span className="truncate">
          {t("prevCropPrefix")}: {previousCrop}
        </span>
        <span
          aria-label={statusTone === "inspect" ? t("inspectStatusLabel") : t("nominalStatusLabel")}
          className={cn(
            "h-2 w-2 shrink-0 rounded-full",
            statusTone === "inspect"
              ? "bg-(--lg-destructive)"
              : "bg-(--lg-meadow)",
          )}
        />
      </div>
    </Tag>
  );
}
