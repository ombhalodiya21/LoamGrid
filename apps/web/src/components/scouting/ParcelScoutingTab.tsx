// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { ClipboardList, Maximize2 } from "lucide-react";
import { useTranslations } from "next-intl";
import type { FarmRole, ParcelSummary } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";
import {
  clearTileCache,
  computeFarmTileUrlsFromBbox,
  getTileCacheStats,
  prefetchFarmTiles,
  type TileCacheStats,
} from "@/lib/pwa/sw-register";
import { useOfflineScouting } from "@/lib/pwa/use-offline-scouting";
import { OfflineStatusBanner } from "@/components/scouting/OfflineStatusBanner";
import { QuickScoutingForm } from "@/components/scouting/QuickScoutingForm";
import { ScoutingTimelineList } from "@/components/scouting/ScoutingTimelineList";
import { SyncConflictDialog } from "@/components/scouting/SyncConflictDialog";
import { InlineAlert } from "@/components/ui/inline-alert";

export interface ParcelScoutingTabProps {
  parcel: ParcelSummary;
  canWriteOperations: boolean;
  userRole: FarmRole | null;
  onFieldEventsChanged?: () => void;
}

export function ParcelScoutingTab({
  parcel,
  canWriteOperations,
  userRole,
  onFieldEventsChanged,
}: ParcelScoutingTabProps) {
  const ts = useTranslations("scouting");
  const { user } = useAuth();
  const [tileStats, setTileStats] = React.useState<TileCacheStats | null>(null);
  const [isCachingTiles, setIsCachingTiles] = React.useState(false);
  const [conflictDialogOpen, setConflictDialogOpen] = React.useState(false);
  const [conflictBusy, setConflictBusy] = React.useState(false);

  const scouting = useOfflineScouting({
    userId: user?.id ?? null,
    farmId: parcel.farm_id,
    parcelId: parcel.id,
    onEventsChanged: onFieldEventsChanged,
  });

  React.useEffect(() => {
    void getTileCacheStats().then((stats) => {
      if (stats) setTileStats(stats);
    });
  }, []);

  async function handleCacheFarmTiles() {
    const bbox = parcel.bbox;
    if (!Array.isArray(bbox) || bbox.length < 4) return;
    setIsCachingTiles(true);
    try {
      const urls = computeFarmTileUrlsFromBbox([
        Number(bbox[0]),
        Number(bbox[1]),
        Number(bbox[2]),
        Number(bbox[3]),
      ]);
      const stats = await prefetchFarmTiles(urls);
      if (stats) setTileStats(stats);
    } finally {
      setIsCachingTiles(false);
    }
  }

  async function handleClearTiles() {
    const stats = await clearTileCache();
    if (stats) setTileStats(stats);
  }

  async function handleResolveConflict(
    conflictId: string,
    choice: "keep_mine" | "keep_server",
  ) {
    setConflictBusy(true);
    try {
      await scouting.resolveConflict(conflictId, choice);
      setConflictDialogOpen(false);
    } finally {
      setConflictBusy(false);
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-(--lg-ink-primary)">
          <ClipboardList className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
          <span>{ts("pageTitle")}</span>
        </div>
        <Link
          href={`/app/parcels/${parcel.id}/scouting`}
          className="inline-flex min-h-9 items-center gap-1.5 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-2.5 py-1 text-xs font-medium text-(--lg-pine) hover:bg-(--lg-surface-muted)"
        >
          <Maximize2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          <span>{ts("openFullWorkspace")}</span>
        </Link>
      </div>

      <OfflineStatusBanner
        isOnline={scouting.isOnline}
        isSyncing={scouting.isSyncing}
        pendingCount={scouting.pendingCount}
        needsAttentionCount={scouting.needsAttentionCount}
        conflictCount={scouting.conflictCount}
        lastSyncedAt={scouting.lastSyncedAt}
        tileStats={tileStats}
        isCachingTiles={isCachingTiles}
        onSyncNow={() => void scouting.syncNow()}
        onOpenConflicts={() => setConflictDialogOpen(true)}
        onCacheFarmTiles={() => void handleCacheFarmTiles()}
        onClearTileCache={() => void handleClearTiles()}
      />

      {!scouting.offlineStorageAvailable ? (
        <InlineAlert variant="warning">{ts("offlineStorageUnavailableNotice")}</InlineAlert>
      ) : null}

      {scouting.error ? <InlineAlert variant="error">{scouting.error}</InlineAlert> : null}

      <QuickScoutingForm
        parcel={parcel}
        canWriteOperations={canWriteOperations}
        userRole={userRole}
        compact
        pendingAttachmentBytes={scouting.pendingAttachmentBytes}
        maxPendingAttachmentBytes={scouting.maxPendingAttachmentBytes}
        onSubmit={async (input, photos) => {
          await scouting.createEventOfflineFirst(input, photos);
        }}
      />

      <ScoutingTimelineList
        items={scouting.mergedEvents}
        provenance={scouting.provenance}
        canWriteOperations={canWriteOperations}
        onEditEvent={async (ev, patch) => {
          await scouting.updateEventOfflineFirst(ev.id, ev.version, patch);
        }}
        onRetryPendingCreate={scouting.retryPendingCreate}
        onRetryPendingEdit={scouting.retryPendingEdit}
        onDiscardPendingEdit={scouting.discardPendingEdit}
        onArchiveSynced={scouting.deleteSyncedEvent}
        onDiscardPending={scouting.deletePendingCreate}
        onGetCleanUrl={scouting.getCleanAttachmentUrl}
      />

      <SyncConflictDialog
        open={conflictDialogOpen}
        onOpenChange={setConflictDialogOpen}
        conflict={scouting.conflicts[0] ?? null}
        busy={conflictBusy}
        onResolve={handleResolveConflict}
      />
    </div>
  );
}
