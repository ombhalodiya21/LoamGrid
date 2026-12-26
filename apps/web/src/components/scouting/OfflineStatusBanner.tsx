// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { AlertTriangle, CloudDownload, RefreshCw, Trash2, Wifi, WifiOff } from "lucide-react";
import { useTranslations } from "next-intl";
import { MAX_CACHED_TILES, type TileCacheStats } from "@/lib/pwa/sw-register";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export interface OfflineStatusBannerProps {
  isOnline: boolean;
  isSyncing: boolean;
  pendingCount: number;
  needsAttentionCount?: number;
  conflictCount: number;
  lastSyncedAt: string | null;
  tileStats?: TileCacheStats | null;
  isCachingTiles?: boolean;
  onSyncNow: () => void;
  onOpenConflicts?: () => void;
  onCacheFarmTiles?: () => void;
  onClearTileCache?: () => void;
  className?: string;
}

export function OfflineStatusBanner({
  isOnline,
  isSyncing,
  pendingCount,
  needsAttentionCount = 0,
  conflictCount,
  lastSyncedAt,
  tileStats,
  isCachingTiles = false,
  onSyncNow,
  onOpenConflicts,
  onCacheFarmTiles,
  onClearTileCache,
  className,
}: OfflineStatusBannerProps) {
  const toff = useTranslations("offline");
  const tc = useTranslations("conflicts");

  let statusText = toff("statusOnlineSynced");
  let pillTone =
    "border-(--lg-badge-measured-border) bg-(--lg-badge-measured-bg) text-(--lg-badge-measured-text)";

  if (conflictCount > 0) {
    statusText = toff("statusConflictCount", { count: conflictCount });
    pillTone =
      "border-(--lg-badge-inspect-border) bg-(--lg-badge-inspect-bg) text-(--lg-badge-inspect-text)";
  } else if (needsAttentionCount > 0 && isOnline && !isSyncing) {
    statusText = toff("statusNeedsAttentionCount", { count: needsAttentionCount });
    pillTone =
      "border-(--lg-badge-inspect-border) bg-(--lg-badge-inspect-bg) text-(--lg-badge-inspect-text)";
  } else if (!isOnline) {
    statusText = toff("statusOfflineSaving");
    pillTone =
      "border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) text-(--lg-badge-provisional-text)";
  } else if (isSyncing) {
    statusText = toff("statusSyncing", { count: Math.max(1, pendingCount - needsAttentionCount) });
    pillTone =
      "border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) text-(--lg-badge-provisional-text)";
  } else if (pendingCount > 0) {
    statusText = toff("statusPendingCount", { count: pendingCount });
    pillTone =
      "border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) text-(--lg-badge-provisional-text)";
  }

  return (
    <div
      data-testid="offline-status-banner"
      className={cn(
        "flex flex-col gap-2.5 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3 text-xs",
        className,
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={cn(
              "tabular-data inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold",
              pillTone,
            )}
          >
            {!isOnline ? (
              <WifiOff className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
            ) : conflictCount > 0 ? (
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
            ) : (
              <Wifi className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
            )}
            <span>{statusText}</span>
          </span>

          {lastSyncedAt && isOnline && pendingCount === 0 ? (
            <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
              {toff("lastSyncedLabel")}: {lastSyncedAt.slice(11, 19)} UTC
            </span>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {conflictCount > 0 && onOpenConflicts ? (
            <Button
              variant="destructive"
              size="sm"
              onClick={onOpenConflicts}
              className="min-h-12"
            >
              {tc("bannerAction")}
            </Button>
          ) : null}

          {isOnline ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={onSyncNow}
              disabled={isSyncing}
              className="min-h-12"
            >
              <RefreshCw
                className={cn("h-3.5 w-3.5", isSyncing && "animate-spin")}
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <span>{toff("syncNowButton")}</span>
            </Button>
          ) : null}
        </div>
      </div>

      {onCacheFarmTiles ? (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-(--lg-border) pt-2">
          <span className="tabular-data text-[11px] text-(--lg-ink-secondary)">
            {toff("tileStatsLabel", {
              count: tileStats?.tileCount ?? 0,
              max: tileStats?.maxTiles ?? MAX_CACHED_TILES,
            })}
          </span>
          <div className="flex flex-wrap items-center gap-1.5">
            <Button
              variant="secondary"
              size="sm"
              onClick={onCacheFarmTiles}
              disabled={!isOnline || isCachingTiles}
              className="min-h-12"
            >
              <CloudDownload className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              <span>{isCachingTiles ? toff("cachingMapButton") : toff("cacheMapButton")}</span>
            </Button>
            {onClearTileCache && (tileStats?.tileCount ?? 0) > 0 ? (
              <Button
                variant="ghost"
                size="sm"
                onClick={onClearTileCache}
                className="min-h-12 text-(--lg-ink-secondary)"
              >
                <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                <span>{toff("clearCacheButton")}</span>
              </Button>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}
