// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { ChevronLeft, ChevronRight, Eye, EyeOff } from "lucide-react";
import { useTranslations } from "next-intl";
import type { SpectralIndexCode } from "@/lib/api/client";
import { SPECTRAL_RAMPS } from "@/lib/map/cartography";
import { cn } from "@/lib/utils";

const INDEX_OPTIONS: readonly { code: SpectralIndexCode; label: string }[] = [
  { code: "ndvi", label: "NDVI" },
  { code: "ndmi", label: "NDMI" },
  { code: "evi", label: "EVI" },
  { code: "ndre", label: "NDRE" },
];

export interface SpectralOverlayControlsProps {
  activeIndex: SpectralIndexCode;
  onChangeIndex: (indexCode: SpectralIndexCode) => void;
  visible: boolean;
  onToggleVisible: () => void;
  opacity: number;
  onChangeOpacity: (nextOpacity: number) => void;
  selectedDateLabel: string | null;
  selectedIsUnavailable: boolean;
  canStepOlder: boolean;
  canStepNewer: boolean;
  onStepOlder: () => void;
  onStepNewer: () => void;
}

export function SpectralOverlayControls({
  activeIndex,
  onChangeIndex,
  visible,
  onToggleVisible,
  opacity,
  onChangeOpacity,
  selectedDateLabel,
  selectedIsUnavailable,
  canStepOlder,
  canStepNewer,
  onStepOlder,
  onStepNewer,
}: SpectralOverlayControlsProps) {
  const tsp = useTranslations("spectral");
  const ttl = useTranslations("timeline");

  const upperKey = activeIndex.toUpperCase() as "NDVI" | "NDMI" | "EVI" | "NDRE";
  const ramp = SPECTRAL_RAMPS[upperKey];
  const is20mNative = activeIndex === "ndmi" || activeIndex === "ndre";
  const gradientCss = `linear-gradient(to right, ${ramp.stops.join(", ")})`;

  const roleNote =
    activeIndex === "ndmi"
      ? tsp("ndmiWaterNote")
      : activeIndex === "ndre"
        ? tsp("ndreRedEdgeNote")
        : activeIndex === "evi"
          ? tsp("eviNote")
          : tsp("ndviVigorNote");

  return (
    <div
      data-testid="spectral-overlay-controls"
      className="pointer-events-auto max-w-full rounded-[14px] border border-(--lg-border) bg-(--lg-overlay-surface) p-2.5 text-xs shadow-(--lg-overlay-shadow)"
    >
      {/* Top row: Index tabs + visibility toggle + pass stepper */}
      <div className="flex flex-wrap items-center gap-1.5">
        <div
          role="tablist"
          aria-label="Spectral index selector"
          className="inline-flex items-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface-muted) p-0.5"
        >
          {INDEX_OPTIONS.map((opt) => {
            const active = activeIndex === opt.code;
            return (
              <button
                key={opt.code}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => onChangeIndex(opt.code)}
                className={cn(
                  "rounded-[6px] px-2 py-1 text-[11px] font-semibold transition-colors duration-150",
                  active
                    ? "bg-(--lg-pine) text-(--lg-ink-inverse)"
                    : "text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)",
                )}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          onClick={onToggleVisible}
          aria-pressed={visible}
          aria-label={visible ? tsp("overlayToggleOn") : tsp("overlayToggleOff")}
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
            {visible ? tsp("overlayToggleOn") : tsp("overlayToggleOff")}
          </span>
        </button>

        {/* Compact [ Date ] pass stepper */}
        <div className="inline-flex items-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface)">
          <button
            type="button"
            disabled={!canStepOlder}
            onClick={onStepOlder}
            aria-label={ttl("prevPassLabel")}
            title={ttl("prevPassLabel")}
            className="flex h-7 w-7 items-center justify-center border-r border-(--lg-border) text-(--lg-ink-primary) disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          </button>
          <span className="tabular-data px-2 text-[11px] font-medium text-(--lg-ink-primary)">
            {selectedDateLabel ?? "—"}
          </span>
          <button
            type="button"
            disabled={!canStepNewer}
            onClick={onStepNewer}
            aria-label={ttl("nextPassLabel")}
            title={ttl("nextPassLabel")}
            className="flex h-7 w-7 items-center justify-center border-l border-(--lg-border) text-(--lg-ink-primary) disabled:opacity-40"
          >
            <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* Bottom row: Color ramp legend + 20m native disclosure + opacity */}
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-(--lg-border) pt-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5">
            <span className="tabular-data text-[10px] text-(--lg-ink-muted)">
              {tsp("lowLabel")}
            </span>
            <span
              aria-hidden="true"
              style={{ background: gradientCss }}
              className="h-2.5 w-20 rounded-full border border-(--lg-border) sm:w-24"
            />
            <span className="tabular-data text-[10px] text-(--lg-ink-muted)">
              {tsp("highLabel")}
            </span>
          </div>

          {is20mNative ? (
            <span
              data-testid="legend-20m-native-badge"
              className="tabular-data inline-flex items-center rounded-full border border-(--lg-badge-estimated-border) bg-(--lg-badge-estimated-bg) px-2 py-0.5 text-[10px] font-semibold text-(--lg-badge-estimated-text)"
            >
              {tsp("native20mBadge")}
            </span>
          ) : null}

          <span className="hidden text-[10px] text-(--lg-ink-secondary) md:inline">
            {selectedIsUnavailable ? tsp("selectClearPassHint") : roleNote}
          </span>
        </div>

        <label className="flex items-center gap-1.5 text-[10px] text-(--lg-ink-secondary)">
          <span className="hidden sm:inline">{tsp("opacityLabel")}</span>
          <input
            type="range"
            min={20}
            max={100}
            step={5}
            value={Math.round(opacity * 100)}
            onChange={(e) => onChangeOpacity(Number(e.target.value) / 100)}
            aria-label={tsp("opacityLabel")}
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
