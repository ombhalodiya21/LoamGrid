// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Map as MapIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type FarmRole,
  type ParcelDetailResponse,
  type ParcelSummary,
} from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";
import { useFarms } from "@/lib/workspace/farm-context";
import { getFarmPermissions } from "@/lib/workspace/permissions";
import { formatArea, type PreferredUnitSystem } from "@/lib/map/units";
import {
  cacheAppRouteShell,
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
import { Badge } from "@/components/ui/badge";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Skeleton } from "@/components/ui/skeleton";

function readCachedParcelMeta(parcelId: string): ParcelSummary | null {
  try {
    if (typeof window === "undefined") return null;
    const raw = window.localStorage.getItem(`loamgrid_parcel_meta:${parcelId}`);
    if (!raw) return null;
    return JSON.parse(raw) as ParcelSummary;
  } catch {
    return null;
  }
}

function writeCachedParcelMeta(parcel: ParcelSummary): void {
  try {
    if (typeof window === "undefined") return;
    window.localStorage.setItem(
      `loamgrid_parcel_meta:${parcel.id}`,
      JSON.stringify(parcel),
    );
  } catch {
    // Ignore storage quota errors.
  }
}

export default function ParcelScoutingPage() {
  const params = useParams<{ parcelId: string }>();
  const parcelId = typeof params?.parcelId === "string" ? params.parcelId : "";

  const ts = useTranslations("scouting");
  const tp = useTranslations("parcels");
  const toff = useTranslations("offline");

  const { user } = useAuth();
  const { farms } = useFarms();
  const preferredUnits: PreferredUnitSystem =
    user?.preferred_units === "imperial" ? "imperial" : "metric";

  const [detail, setDetail] = React.useState<ParcelDetailResponse | null>(null);
  const [cachedParcel, setCachedParcel] = React.useState<ParcelSummary | null>(() =>
    parcelId ? readCachedParcelMeta(parcelId) : null,
  );
  const [loadedParcelId, setLoadedParcelId] = React.useState<string | null>(null);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [tileStats, setTileStats] = React.useState<TileCacheStats | null>(null);
  const [isCachingTiles, setIsCachingTiles] = React.useState(false);
  const [conflictDialogOpen, setConflictDialogOpen] = React.useState(false);
  const [conflictBusy, setConflictBusy] = React.useState(false);

  const loadingParcel = Boolean(parcelId) && loadedParcelId !== parcelId;

  React.useEffect(() => {
    if (!parcelId) return;
    let cancelled = false;

    void apiClient
      .GET("/api/v1/parcels/{parcel_id}", {
        params: { path: { parcel_id: parcelId } },
      })
      .then((res) => {
        if (cancelled) return;
        if (res.data) {
          setDetail(res.data);
          setCachedParcel(res.data.parcel);
          setLoadError(null);
          writeCachedParcelMeta(res.data.parcel);
        } else {
          const fallback = readCachedParcelMeta(parcelId);
          if (fallback) {
            setCachedParcel(fallback);
            setLoadError(null);
          } else {
            setLoadError(extractErrorMessage(res.error, tp("notFoundBody")));
          }
        }
        setLoadedParcelId(parcelId);
      })
      .catch(() => {
        if (cancelled) return;
        const fallback = readCachedParcelMeta(parcelId);
        if (fallback) {
          setCachedParcel(fallback);
          setLoadError(null);
        } else {
          setLoadError(tp("notFoundBody"));
        }
        setLoadedParcelId(parcelId);
      });

    return () => {
      cancelled = true;
    };
  }, [parcelId, tp]);

  React.useEffect(() => {
    void getTileCacheStats().then((stats) => {
      if (stats) setTileStats(stats);
    });
    if (parcelId && (typeof navigator === "undefined" || navigator.onLine)) {
      void cacheAppRouteShell(`/app/parcels/${parcelId}/scouting`);
    }
  }, [parcelId]);

  const parcel = detail?.parcel ?? cachedParcel;
  const farmForParcel = parcel ? farms.find((f) => f.id === parcel.farm_id) ?? null : null;
  const userRole: FarmRole | null = farmForParcel?.my_role ?? null;
  const permissions = getFarmPermissions(userRole);
  const canWriteOperations = userRole !== null ? permissions.canWriteOperations : true;

  const scouting = useOfflineScouting({
    userId: user?.id ?? null,
    farmId: parcel?.farm_id ?? null,
    parcelId,
  });

  async function handleCacheFarmTiles() {
    if (!parcel?.bbox || parcel.bbox.length < 4) return;
    setIsCachingTiles(true);
    try {
      const urls = computeFarmTileUrlsFromBbox([
        Number(parcel.bbox[0]),
        Number(parcel.bbox[1]),
        Number(parcel.bbox[2]),
        Number(parcel.bbox[3]),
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

  if (loadingParcel && !parcel) {
    return (
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-6">
        <div className="mx-auto max-w-3xl space-y-4">
          <Skeleton className="h-10 w-64" />
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-80 w-full" />
        </div>
      </div>
    );
  }

  if (!parcel) {
    return (
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-8">
        <div className="mx-auto max-w-lg rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 text-sm">
          <h1 className="font-display text-lg font-semibold text-(--lg-ink-primary)">
            {tp("notFoundTitle")}
          </h1>
          <p className="mt-1.5 text-xs text-(--lg-ink-secondary)">
            {loadError ?? tp("notFoundBody")}
          </p>
          <Link
            href="/app"
            className="mt-4 inline-flex min-h-11 items-center gap-1.5 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3.5 py-2 text-xs font-medium text-(--lg-ink-primary)"
          >
            <ArrowLeft className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            <span>{tp("deepLinkBackFarm")}</span>
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-0 flex-1 overflow-y-auto bg-(--lg-canvas)">
      <div className="mx-auto max-w-3xl space-y-4 px-4 py-5 pb-10">
        {/* Header & Back Links */}
        <header className="flex flex-wrap items-start justify-between gap-3 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Link
                href={`/app/parcels/${parcel.id}`}
                className="inline-flex min-h-10 items-center gap-1 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-2.5 py-1 text-xs font-medium text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)"
              >
                <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                <span>{ts("backToParcel")}</span>
              </Link>
              <Link
                href={`/app/parcels/${parcel.id}/map`}
                className="inline-flex min-h-10 items-center gap-1 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-2.5 py-1 text-xs font-medium text-(--lg-pine) hover:bg-(--lg-surface-muted)"
              >
                <MapIcon className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                <span>{tp("deepLinkMapButton")}</span>
              </Link>
            </div>
            <h1 className="mt-2.5 font-display text-xl font-semibold text-(--lg-ink-primary)">
              {parcel.name} · {ts("pageTitle")}
            </h1>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-(--lg-ink-secondary)">
              <Badge variant="neutral">
                <span className="tabular-data">{parcel.parcel_code}</span>
              </Badge>
              <span className="tabular-data">{formatArea(parcel.area_ha, preferredUnits)}</span>
              {parcel.active_season ? <span>· {parcel.active_season.crop_name}</span> : null}
            </div>
          </div>
        </header>

        {!scouting.isOnline ? (
          <InlineAlert variant="info">{toff("offlineShellNotice")}</InlineAlert>
        ) : null}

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
    </div>
  );
}
