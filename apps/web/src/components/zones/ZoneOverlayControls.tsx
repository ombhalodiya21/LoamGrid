// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { Eye, EyeOff, Grid2X2 } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ManagementZoneItem, ZoneMapSummaryItem } from "@/lib/api/client";
import { cn } from "@/lib/utils";

export interface ZoneOverlayControlsProps {
  zoneMap: ZoneMapSummaryItem;
  zones: ManagementZoneItem[];
  visible: boolean;
  onToggleVisible: () => void;
  opacity: number;
  onChangeOpacity: (nextOpacity: number) => void;
  highlightedZoneId: string | null;
  onHoverZone: (zoneId: string | null) => void;
  onSelectZone: (zoneId: string) => void;
}

export function ZoneOverlayControls({
  zoneMap,
  zones,
  visible,
  onToggleVisible,
  opacity,
  onChangeOpacity,
  highlightedZoneId,
  onHoverZone,
  onSelectZone,
}: ZoneOverlayControlsProps) {
  const tz = useTranslations("zones");
  const is20mNative = zoneMap.effective_native_resolution_m === 20;

  return (
    <div
      data-testid="zone-overlay-controls"
      className="pointer-events-auto max-w-full rounded-[14px] border border-(--lg-border) bg-(--lg-overlay-surface) p-2.5 text-xs shadow-(--lg-overlay-shadow)"
    >
      {/* Top row: Title, 20m native pill, visibility toggle */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-1.5">
          <Grid2X2 className="h-3.5 w-3.5 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
          <span className="max-w-[165px] truncate font-display font-semibold text-(--lg-ink-primary) sm:max-w-[220px]">
            {zoneMap.title}
          </span>
          {is20mNative ? (
            <span
              data-testid="zone-overlay-20m-pill"
              className="tabular-data shrink-0 rounded-full border border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) px-2 py-0.5 text-[10px] font-semibold text-(--lg-badge-estimated-text)"
            >
              {tz("native20mBadge")}
            </span>
          ) : null}
        </div>

        <button
          type="button"
          onClick={onToggleVisible}
          aria-pressed={visible}
          aria-label={visible ? tz("overlayToggleOn") : tz("overlayToggleOff")}
          className={cn(
            "inline-flex h-7 items-center gap-1 rounded-[8px] border px-2 text-[11px] font-medium transition-colors duration-150",
            visible
              ? "border-(--lg-pine) bg-(--lg-pine-soft) text-(--lg-pine)"
              : "border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary)",
          )}
        >
          {visible ? (
            <Eye className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          ) : (
            <EyeOff className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          )}
          <span className="hidden sm:inline">
            {visible ? tz("overlayToggleOn") : tz("overlayToggleOff")}
          </span>
        </button>
      </div>

      {/* Bottom row: Color-coded Z1-Z5 legend chips + opacity slider (collapses cleanly on 390px) */}
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-(--lg-border) pt-2">
        <div className="flex flex-wrap items-center gap-1">
          {zones.map((z) => {
            const highlighted = highlightedZoneId === z.id;
            return (
              <button
                key={z.id}
                type="button"
                onMouseEnter={() => onHoverZone(z.id)}
                onMouseLeave={() => onHoverZone(null)}
                onClick={() => onSelectZone(z.id)}
                title={`${z.label} (${z.area_ha.toFixed(2)} ha)`}
                className={cn(
                  "tabular-data inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold transition-colors duration-150",
                  highlighted
                    ? "border-(--lg-ink-primary) bg-(--lg-surface-muted) text-(--lg-ink-primary)"
                    : "border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)",
                )}
              >
                <span
                  aria-hidden="true"
                  style={{ backgroundColor: z.color_hex }}
                  className="h-2.5 w-2.5 shrink-0 rounded-full border border-[rgba(20,28,22,0.2)]"
                />
                <span>{z.zone_code}</span>
              </button>
            );
          })}
        </div>

        <label className="hidden items-center gap-1.5 text-[10px] text-(--lg-ink-secondary) sm:flex">
          <span>{tz("opacityLabel")}</span>
          <input
            type="range"
            min={20}
            max={90}
            step={5}
            value={Math.round(opacity * 100)}
            onChange={(e) => onChangeOpacity(Number(e.target.value) / 100)}
            aria-label={tz("opacityLabel")}
            className="h-1.5 w-16 accent-(--lg-pine)"
          />
          <span className="tabular-data w-8 text-right font-medium text-(--lg-ink-primary)">
            {Math.round(opacity * 100)}%
          </span>
        </label>
      </div>
    </div>
  );
}
