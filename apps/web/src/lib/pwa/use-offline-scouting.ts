// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import {
  apiClient,
  extractErrorCode,
  extractErrorMessage,
  type ErrorEnvelope,
  type FieldEventCategory,
  type FieldEventItem,
  type FieldEventSeverity,
  type LocationSource,
} from "@/lib/api/client";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import {
  enqueuePendingAttachment,
  enqueuePendingOp,
  getCachedEvents,
  listPendingAttachmentsForEvent,
  listPendingOps,
  listSyncConflicts,
  putCachedEvents,
  putSyncConflict,
  removePendingAttachment,
  removePendingOp,
  removeSyncConflict,
  updatePendingOp,
  type CreateFieldEventPayload,
  type PendingAttachmentRecord,
  type PendingCreateOp,
  type PendingEditOp,
  type PendingOp,
  type SyncConflictRecord,
  type UpdateFieldEventPayload,
} from "@/lib/pwa/offline-db";

export interface ScoutingPhotoDraft {
  id: string;
  file: File;
  previewUrl: string;
}

export interface CreateScoutingEventInput {
  parcelId: string;
  farmId: string;
  category: FieldEventCategory;
  severity: FieldEventSeverity;
  title: string;
  notes?: string | null;
  tags?: string[];
  longitude: number;
  latitude: number;
  gps_accuracy_m?: number | null;
  location_source: LocationSource;
  observed_at: string;
  season_id?: string | null;
}

export type MergedTimelineItem =
  | {
      kind: "pending_create";
      key: string;
      op: PendingCreateOp;
      attachments: PendingAttachmentRecord[];
      observed_at: string;
    }
  | {
      kind: "synced";
      key: string;
      event: FieldEventItem;
      pendingEdit: PendingEditOp | null;
      observed_at: string;
    };

function makeUuid(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = Math.floor(Math.random() * 16);
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

function isNetworkOrTransientError(status: number | undefined): boolean {
  if (status === undefined) return true;
  return status >= 500 || status === 429 || status === 408;
}

export interface UseOfflineScoutingOptions {
  userId: string | null;
  farmId: string | null;
  parcelId: string;
  onEventsChanged?: () => void;
}

export function useOfflineScouting({
  userId,
  farmId,
  parcelId,
  onEventsChanged,
}: UseOfflineScoutingOptions) {
  const [isOnline, setIsOnline] = React.useState<boolean>(() =>
    typeof navigator === "undefined" ? true : navigator.onLine,
  );
  const [syncedEvents, setSyncedEvents] = React.useState<FieldEventItem[]>([]);
  const [provenance, setProvenance] = React.useState<ProvenanceEnvelope | null>(null);
  const [pendingOps, setPendingOps] = React.useState<PendingOp[]>([]);
  const [pendingAttachments, setPendingAttachments] = React.useState<
    Record<string, PendingAttachmentRecord[]>
  >({});
  const [conflicts, setConflicts] = React.useState<SyncConflictRecord[]>([]);
  const [isLoading, setIsLoading] = React.useState<boolean>(true);
  const [isSyncing, setIsSyncing] = React.useState<boolean>(false);
  const [lastSyncedAt, setLastSyncedAt] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  const syncInFlightRef = React.useRef<boolean>(false);
  const mountedRef = React.useRef<boolean>(true);
  const onEventsChangedRef = React.useRef(onEventsChanged);

  React.useEffect(() => {
    onEventsChangedRef.current = onEventsChanged;
  }, [onEventsChanged]);

  React.useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const refreshLocalStores = React.useCallback(async () => {
    if (!userId || !parcelId) {
      if (mountedRef.current) {
        setPendingOps([]);
        setPendingAttachments({});
        setConflicts([]);
      }
      return;
    }

    const [ops, conflictRows] = await Promise.all([
      listPendingOps(userId, parcelId),
      listSyncConflicts(userId, parcelId),
    ]);

    const attEntries = await Promise.all(
      ops
        .filter((op): op is PendingCreateOp => op.kind === "create")
        .map(async (op) => [
          op.client_event_id,
          await listPendingAttachmentsForEvent(userId, op.client_event_id),
        ] as const),
    );
    const attMap: Record<string, PendingAttachmentRecord[]> = {};
    for (const [cid, list] of attEntries) {
      attMap[cid] = list;
    }

    if (mountedRef.current) {
      setPendingOps(ops);
      setPendingAttachments(attMap);
      setConflicts(conflictRows);
    }
  }, [userId, parcelId]);

  const fetchServerEvents = React.useCallback(async (): Promise<void> => {
    if (!userId || !parcelId) {
      if (mountedRef.current) {
        setSyncedEvents([]);
        setIsLoading(false);
      }
      return;
    }

    const onlineNow = typeof navigator === "undefined" ? isOnline : navigator.onLine;
    if (!onlineNow) {
      const cached = await getCachedEvents(userId, parcelId);
      if (mountedRef.current) {
        setSyncedEvents(cached);
        setIsLoading(false);
      }
      return;
    }

    try {
      const res = await apiClient.GET("/api/v1/parcels/{parcel_id}/field-events", {
        params: { path: { parcel_id: parcelId }, query: { limit: 100, offset: 0 } },
      });
      if (res.data) {
        const serverItems = res.data.data.items ?? [];
        await putCachedEvents(userId, parcelId, serverItems);
        if (mountedRef.current) {
          setSyncedEvents(serverItems);
          setProvenance(res.data.provenance as unknown as ProvenanceEnvelope);
          setError(null);
          setIsLoading(false);
        }
        return;
      }
      const cached = await getCachedEvents(userId, parcelId);
      if (mountedRef.current) {
        setSyncedEvents(cached);
        setError(extractErrorMessage(res.error, "Unable to load parcel scouting events."));
        setIsLoading(false);
      }
    } catch {
      const cached = await getCachedEvents(userId, parcelId);
      if (mountedRef.current) {
        setSyncedEvents(cached);
        setIsLoading(false);
      }
    }
  }, [userId, parcelId, isOnline]);

  const syncNow = React.useCallback(async (): Promise<void> => {
    if (!userId || !parcelId) return;
    const onlineNow = typeof navigator === "undefined" ? isOnline : navigator.onLine;
    if (!onlineNow || syncInFlightRef.current) return;

    syncInFlightRef.current = true;
    if (mountedRef.current) {
      setIsSyncing(true);
      setError(null);
    }

    let syncedAny = false;
    try {
      const ops = await listPendingOps(userId, parcelId);
      for (const op of ops) {
        if (op.kind === "create") {
          let res;
          try {
            res = await apiClient.POST("/api/v1/parcels/{parcel_id}/field-events", {
              params: { path: { parcel_id: op.parcel_id } },
              body: op.payload,
            });
          } catch (networkErr) {
            await updatePendingOp({
              ...op,
              retry_count: op.retry_count + 1,
              last_error: extractErrorMessage(networkErr, "Network unreachable."),
            });
            break;
          }

          if (!res.data) {
            const status = res.response.status;
            const errMsg = extractErrorMessage(res.error, "Failed to sync observation.");
            await updatePendingOp({
              ...op,
              retry_count: op.retry_count + 1,
              last_error: errMsg,
            });
            if (isNetworkOrTransientError(status)) {
              break;
            }
            if (status === 409) {
              await removePendingOp(op.op_id);
              continue;
            }
            if (mountedRef.current) setError(errMsg);
            continue;
          }

          const serverEvent = res.data.data.event;
          const queuedPhotos = await listPendingAttachmentsForEvent(userId, op.client_event_id);
          let photoUploadBlockedByNetwork = false;

          for (const photo of queuedPhotos) {
            try {
              const presignRes = await apiClient.POST(
                "/api/v1/field-events/{event_id}/attachments/presign",
                {
                  params: { path: { event_id: serverEvent.id } },
                  body: {
                    original_filename: photo.filename,
                    declared_mime_type: photo.mime_type,
                    declared_byte_size: photo.byte_size,
                    client_attachment_id: photo.client_attachment_id,
                  },
                },
              );
              if (!presignRes.data) {
                const status = presignRes.response.status;
                if (isNetworkOrTransientError(status)) {
                  photoUploadBlockedByNetwork = true;
                  break;
                }
                if (status === 409) {
                  await removePendingAttachment(photo.attachment_op_id);
                  continue;
                }
                if (mountedRef.current) {
                  setError(extractErrorMessage(presignRes.error, "Photo upload presign failed."));
                }
                photoUploadBlockedByNetwork = true;
                break;
              }

              const putResp = await globalThis.fetch(presignRes.data.upload_url, {
                method: "PUT",
                headers: presignRes.data.required_headers,
                body: photo.blob,
              });
              if (!putResp.ok) {
                photoUploadBlockedByNetwork = true;
                break;
              }

              const finalizeRes = await apiClient.POST(
                "/api/v1/attachments/{attachment_id}/finalize",
                {
                  params: { path: { attachment_id: presignRes.data.attachment_id } },
                },
              );
              if (!finalizeRes.data) {
                const finStatus = finalizeRes.response.status;
                if (isNetworkOrTransientError(finStatus)) {
                  photoUploadBlockedByNetwork = true;
                  break;
                }
                if (finStatus === 422) {
                  // Magic-byte rejection on server: drop corrupt local blob and surface error.
                  await removePendingAttachment(photo.attachment_op_id);
                  if (mountedRef.current) {
                    setError(
                      extractErrorMessage(finalizeRes.error, "Attachment failed image verification."),
                    );
                  }
                  continue;
                }
                photoUploadBlockedByNetwork = true;
                break;
              }

              await removePendingAttachment(photo.attachment_op_id);
            } catch {
              photoUploadBlockedByNetwork = true;
              break;
            }
          }

          if (photoUploadBlockedByNetwork) {
            await updatePendingOp({
              ...op,
              retry_count: op.retry_count + 1,
              last_error: "Photo upload paused while offline.",
            });
            break;
          }

          await removePendingOp(op.op_id);
          syncedAny = true;
        } else {
          let res;
          try {
            res = await apiClient.PATCH("/api/v1/field-events/{event_id}", {
              params: { path: { event_id: op.event_id } },
              body: {
                expected_version: op.expected_version,
                ...op.patch,
              },
            });
          } catch (networkErr) {
            await updatePendingOp({
              ...op,
              retry_count: op.retry_count + 1,
              last_error: extractErrorMessage(networkErr, "Network unreachable."),
            });
            break;
          }

          if (res.data) {
            await removePendingOp(op.op_id);
            syncedAny = true;
            continue;
          }

          const status = res.response.status;
          if (status === 409) {
            const errObj = res.error as Partial<ErrorEnvelope> | undefined;
            const errCode = extractErrorCode(res.error);
            const details = (errObj?.error?.details ?? {}) as Record<string, unknown>;
            const serverRecord = details.server_record as FieldEventItem | undefined;
            if ((errCode === "sync_conflict" || details.code === "sync_conflict") && serverRecord) {
              await putSyncConflict({
                conflict_id: `conflict:${op.op_id}`,
                op_id: op.op_id,
                user_id: userId,
                farm_id: op.farm_id,
                parcel_id: op.parcel_id,
                event_id: op.event_id,
                local_patch: op.patch,
                server_record: serverRecord,
                detected_at: new Date().toISOString(),
              });
              await removePendingOp(op.op_id);
              continue;
            }
          }

          const errMsg = extractErrorMessage(res.error, "Failed to sync observation edit.");
          await updatePendingOp({
            ...op,
            retry_count: op.retry_count + 1,
            last_error: errMsg,
          });
          if (isNetworkOrTransientError(status)) {
            break;
          }
          if (mountedRef.current) setError(errMsg);
        }
      }

      await refreshLocalStores();
      await fetchServerEvents();
      if (mountedRef.current) {
        setLastSyncedAt(new Date().toISOString());
      }
      if (syncedAny) {
        onEventsChangedRef.current?.();
      }
    } finally {
      syncInFlightRef.current = false;
      if (mountedRef.current) {
        setIsSyncing(false);
      }
    }
  }, [userId, parcelId, isOnline, refreshLocalStores, fetchServerEvents]);

  React.useEffect(() => {
    function handleOnline() {
      setIsOnline(true);
      void syncNow();
    }
    function handleOffline() {
      setIsOnline(false);
    }
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, [syncNow]);

  React.useEffect(() => {
    if (!userId || !parcelId) return;
    let cancelled = false;
    void (async () => {
      await refreshLocalStores();
      await fetchServerEvents();
      if (!cancelled && (typeof navigator === "undefined" || navigator.onLine)) {
        await syncNow();
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [userId, parcelId, refreshLocalStores, fetchServerEvents, syncNow]);

  const hasPendingAttachmentProcessing = React.useMemo(
    () =>
      syncedEvents.some((ev) =>
        (ev.attachments ?? []).some(
          (att) => att.status === "processing_exif" || att.status === "pending_upload",
        ),
      ),
    [syncedEvents],
  );

  React.useEffect(() => {
    if (!userId || !parcelId || !isOnline || !hasPendingAttachmentProcessing) {
      return undefined;
    }
    let ticks = 0;
    const maxTicks = 24;
    const intervalId = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState !== "visible") {
        return;
      }
      ticks += 1;
      if (ticks > maxTicks) {
        window.clearInterval(intervalId);
        return;
      }
      void fetchServerEvents();
    }, 2500);

    return () => {
      window.clearInterval(intervalId);
    };
  }, [userId, parcelId, isOnline, hasPendingAttachmentProcessing, fetchServerEvents]);

  const createEventOfflineFirst = React.useCallback(
    async (input: CreateScoutingEventInput, photoFiles: File[]): Promise<string | null> => {
      if (!userId) return null;
      const clientEventId = makeUuid();
      const nowIso = new Date().toISOString();

      const payload: CreateFieldEventPayload = {
        client_event_id: clientEventId,
        category: input.category,
        severity: input.severity,
        title: input.title.trim(),
        notes: input.notes && input.notes.trim() ? input.notes.trim() : null,
        tags: input.tags ?? [],
        longitude: input.longitude,
        latitude: input.latitude,
        gps_accuracy_m: input.gps_accuracy_m ?? null,
        location_source: input.location_source,
        observed_at: input.observed_at,
        season_id: input.season_id ?? null,
      };

      const op: PendingCreateOp = {
        op_id: `op:${clientEventId}`,
        kind: "create",
        user_id: userId,
        farm_id: input.farmId,
        parcel_id: input.parcelId,
        client_event_id: clientEventId,
        payload,
        created_at: nowIso,
        retry_count: 0,
        last_error: null,
      };

      await enqueuePendingOp(op);

      for (const file of photoFiles) {
        const clientAttachmentId = makeUuid();
        await enqueuePendingAttachment({
          attachment_op_id: `att:${clientAttachmentId}`,
          user_id: userId,
          farm_id: input.farmId,
          parcel_id: input.parcelId,
          client_event_id: clientEventId,
          client_attachment_id: clientAttachmentId,
          filename: file.name || "photo.jpg",
          mime_type: file.type || "image/jpeg",
          byte_size: file.size,
          blob: file,
          created_at: new Date().toISOString(),
        });
      }

      await refreshLocalStores();

      const onlineNow = typeof navigator === "undefined" ? isOnline : navigator.onLine;
      if (onlineNow) {
        await syncNow();
      }
      return clientEventId;
    },
    [userId, isOnline, refreshLocalStores, syncNow],
  );

  const updateEventOfflineFirst = React.useCallback(
    async (
      eventId: string,
      expectedVersion: number,
      patch: UpdateFieldEventPayload,
    ): Promise<void> => {
      if (!userId || !farmId) return;
      const op: PendingEditOp = {
        op_id: `edit:${eventId}:${makeUuid()}`,
        kind: "edit",
        user_id: userId,
        farm_id: farmId,
        parcel_id: parcelId,
        event_id: eventId,
        expected_version: expectedVersion,
        patch,
        created_at: new Date().toISOString(),
        retry_count: 0,
        last_error: null,
      };
      await enqueuePendingOp(op);
      await refreshLocalStores();

      const onlineNow = typeof navigator === "undefined" ? isOnline : navigator.onLine;
      if (onlineNow) {
        await syncNow();
      }
    },
    [userId, farmId, parcelId, isOnline, refreshLocalStores, syncNow],
  );

  const resolveConflict = React.useCallback(
    async (conflictId: string, choice: "keep_mine" | "keep_server"): Promise<void> => {
      const target = conflicts.find((c) => c.conflict_id === conflictId);
      if (!target || !userId) return;

      if (choice === "keep_server") {
        await removeSyncConflict(conflictId);
        await refreshLocalStores();
        await fetchServerEvents();
        return;
      }

      const onlineNow = typeof navigator === "undefined" ? isOnline : navigator.onLine;
      if (!onlineNow) {
        await enqueuePendingOp({
          op_id: `edit:${target.event_id}:${makeUuid()}`,
          kind: "edit",
          user_id: userId,
          farm_id: target.farm_id,
          parcel_id: target.parcel_id,
          event_id: target.event_id,
          expected_version: target.server_record.version,
          patch: target.local_patch,
          created_at: new Date().toISOString(),
          retry_count: 0,
          last_error: null,
        });
        await removeSyncConflict(conflictId);
        await refreshLocalStores();
        return;
      }

      const res = await apiClient.PATCH("/api/v1/field-events/{event_id}", {
        params: { path: { event_id: target.event_id } },
        body: {
          expected_version: target.server_record.version,
          ...target.local_patch,
        },
      });
      if (res.data) {
        await removeSyncConflict(conflictId);
        await refreshLocalStores();
        await fetchServerEvents();
        onEventsChangedRef.current?.();
      } else {
        setError(extractErrorMessage(res.error, "Unable to apply resolved edit."));
      }
    },
    [conflicts, userId, isOnline, refreshLocalStores, fetchServerEvents],
  );

  const deleteSyncedEvent = React.useCallback(
    async (eventId: string): Promise<boolean> => {
      const res = await apiClient.DELETE("/api/v1/field-events/{event_id}", {
        params: { path: { event_id: eventId } },
      });
      if (res.data) {
        await fetchServerEvents();
        onEventsChangedRef.current?.();
        return true;
      }
      setError(extractErrorMessage(res.error, "Unable to archive scouting observation."));
      return false;
    },
    [fetchServerEvents],
  );

  const deletePendingCreate = React.useCallback(
    async (op: PendingCreateOp): Promise<void> => {
      if (!userId) return;
      const atts = await listPendingAttachmentsForEvent(userId, op.client_event_id);
      for (const att of atts) {
        await removePendingAttachment(att.attachment_op_id);
      }
      await removePendingOp(op.op_id);
      await refreshLocalStores();
    },
    [userId, refreshLocalStores],
  );

  const getCleanAttachmentUrl = React.useCallback(
    async (attachmentId: string): Promise<string | null> => {
      const res = await apiClient.GET("/api/v1/attachments/{attachment_id}/download", {
        params: {
          path: { attachment_id: attachmentId },
          query: { variant: "clean" },
        },
      });
      if (res.data) {
        return res.data.download_url;
      }
      setError(extractErrorMessage(res.error, "Unable to load attachment image."));
      return null;
    },
    [],
  );

  const mergedEvents = React.useMemo<MergedTimelineItem[]>(() => {
    const pendingEditsByEventId = new Map<string, PendingEditOp>();
    const pendingCreates: MergedTimelineItem[] = [];

    for (const op of pendingOps) {
      if (op.kind === "create") {
        pendingCreates.push({
          kind: "pending_create",
          key: op.op_id,
          op,
          attachments: pendingAttachments[op.client_event_id] ?? [],
          observed_at: op.payload.observed_at,
        });
      } else {
        pendingEditsByEventId.set(op.event_id, op);
      }
    }

    const syncedItems: MergedTimelineItem[] = syncedEvents.map((ev) => ({
      kind: "synced",
      key: ev.id,
      event: ev,
      pendingEdit: pendingEditsByEventId.get(ev.id) ?? null,
      observed_at: ev.observed_at,
    }));

    return [...pendingCreates, ...syncedItems].sort((a, b) =>
      b.observed_at.localeCompare(a.observed_at),
    );
  }, [pendingOps, pendingAttachments, syncedEvents]);

  return {
    isOnline,
    isLoading,
    isSyncing,
    lastSyncedAt,
    error,
    syncedEvents,
    mergedEvents,
    provenance,
    pendingOps,
    pendingCount: pendingOps.length,
    conflicts,
    conflictCount: conflicts.length,
    createEventOfflineFirst,
    updateEventOfflineFirst,
    resolveConflict,
    deleteSyncedEvent,
    deletePendingCreate,
    getCleanAttachmentUrl,
    syncNow,
    refresh: fetchServerEvents,
  };
}
