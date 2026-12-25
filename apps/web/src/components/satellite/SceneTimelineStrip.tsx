// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { ChevronLeft, ChevronRight, CloudOff } from "lucide-react";
import { useTranslations } from "next-intl";
import type { SatelliteSceneItem } from "@/lib/api/client";
import { cn } from "@/lib/utils";

export interface SceneTimelineStripProps {
  scenes: SatelliteSceneItem[];
  selectedSceneId: string | null;
  onSelectScene: (sceneId: string) => void;
  enableKeyboardShortcuts?: boolean;
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  const tag = target.tagName.toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return true;
  if (target instanceof HTMLElement && target.isContentEditable) return true;
  return Boolean(target.closest('[contenteditable]:not([contenteditable="false"])'));
}

function hasOpenModal(): boolean {
  if (typeof document === "undefined") return false;
  return document.querySelector('[role="dialog"], [role="alertdialog"]') !== null;
}

export function SceneTimelineStrip({
  scenes,
  selectedSceneId,
  onSelectScene,
  enableKeyboardShortcuts = true,
}: SceneTimelineStripProps) {
  const ttl = useTranslations("timeline");

  const currentIdx = React.useMemo(
    () => scenes.findIndex((s) => s.id === selectedSceneId),
    [scenes, selectedSceneId],
  );

  // Scenes are ordered newest -> oldest (index 0 = newest, length-1 = oldest)
  const canStepOlder = currentIdx >= 0 && currentIdx < scenes.length - 1;
  const canStepNewer = currentIdx > 0;

  const stepOlder = React.useCallback(() => {
    if (canStepOlder && scenes[currentIdx + 1]) {
      onSelectScene(scenes[currentIdx + 1]!.id);
    }
  }, [canStepOlder, currentIdx, scenes, onSelectScene]);

  const stepNewer = React.useCallback(() => {
    if (canStepNewer && scenes[currentIdx - 1]) {
      onSelectScene(scenes[currentIdx - 1]!.id);
    }
  }, [canStepNewer, currentIdx, scenes, onSelectScene]);

  React.useEffect(() => {
    if (!enableKeyboardShortcuts || scenes.length === 0) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.repeat || event.metaKey || event.ctrlKey || event.altKey) return;
      if (hasOpenModal() || isEditableTarget(event.target)) return;
      if (event.key === "[") {
        event.preventDefault();
        stepOlder();
      } else if (event.key === "]") {
        event.preventDefault();
        stepNewer();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [enableKeyboardShortcuts, scenes.length, stepOlder, stepNewer]);

  return (
    <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <div>
          <div className="font-display font-semibold text-(--lg-ink-primary)">
            {ttl("heading")}
          </div>
          <div className="text-[11px] text-(--lg-ink-muted)">{ttl("shortcutHint")}</div>
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            disabled={!canStepOlder}
            onClick={stepOlder}
            aria-label={ttl("prevPassLabel")}
            title={ttl("prevPassLabel")}
            className="inline-flex h-7 w-7 items-center justify-center rounded-[6px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-primary) hover:bg-(--lg-surface-muted) disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          </button>
          <button
            type="button"
            disabled={!canStepNewer}
            onClick={stepNewer}
            aria-label={ttl("nextPassLabel")}
            title={ttl("nextPassLabel")}
            className="inline-flex h-7 w-7 items-center justify-center rounded-[6px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-primary) hover:bg-(--lg-surface-muted) disabled:opacity-40"
          >
            <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>
      </div>

      <div
        role="listbox"
        aria-label={ttl("heading")}
        className="mt-2.5 flex gap-2 overflow-x-auto pb-1"
      >
        {scenes.map((scene) => {
          const isSelected = scene.id === selectedSceneId;
          const isReady = scene.status === "ready";
          const dateStr = scene.acquired_at.slice(0, 10);
          const validPct = Math.round(scene.valid_pixel_fraction * 100);

          return (
            <button
              key={scene.id}
              type="button"
              role="option"
              aria-selected={isSelected}
              data-testid={`scene-pass-${scene.id}`}
              onClick={() => onSelectScene(scene.id)}
              className={cn(
                "flex min-w-[116px] shrink-0 flex-col items-start rounded-[8px] border px-2.5 py-2 text-left transition-colors duration-150",
                isSelected
                  ? "border-(--lg-pine) bg-(--lg-pine-soft)"
                  : "border-(--lg-border) bg-(--lg-canvas) hover:border-(--lg-border-strong)",
              )}
            >
              <div className="flex w-full items-center justify-between gap-1.5">
                <span className="tabular-data text-[11px] font-semibold text-(--lg-ink-primary)">
                  {dateStr}
                </span>
                {isReady ? (
                  <span
                    aria-label={ttl("statusReady")}
                    className="h-2 w-2 shrink-0 rounded-full bg-(--lg-pine)"
                  />
                ) : (
                  <CloudOff
                    aria-label={ttl("statusUnavailable")}
                    className="h-3.5 w-3.5 shrink-0 text-(--lg-badge-insufficient-text)"
                    strokeWidth={1.75}
                  />
                )}
              </div>

              <div className="tabular-data mt-1 text-[10px] text-(--lg-ink-secondary)">
                {validPct}% valid
              </div>
              <div className="mt-0.5 text-[10px] font-medium text-(--lg-ink-muted)">
                {isReady
                  ? ttl("statusReady")
                  : scene.status === "unavailable_cloudy"
                    ? ttl("statusUnavailable")
                    : ttl("statusFailed")}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
