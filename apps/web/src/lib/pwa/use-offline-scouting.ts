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
  MAX_PENDING_ATTACHMENT_TOTAL_BYTES,
  OfflineAttachmentQuotaError,
  enqueuePendingAttachment,
  enqueuePendingOp,
  getCachedEvents,
  getPendingAttachmentTotalBytes,
  isOfflineStorageAvailable,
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
  const [pendingAttachmentBytes, setPendingAttachmentBytes] = React.useState<number>(0);
  const [offlineStorageAvailable, setOfflineStorageAvailable] = React.useState<boolean>(true);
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
    const idbOk = await isOfflineStorageAvailable();
    if (!userId || !parcelId) {
      if (mountedRef.current) {
        setOfflineStorageAvailable(idbOk);
        setPendingOps([]);
        setPendingAttachments({});
        setPendingAttachmentBytes(0);
        setConflicts([]);
      }
      return;
    }

    const [ops, conflictRows, totalAttBytes] = await Promise.all([
      listPendingOps(userId, parcelId),
      listSyncConflicts(userId, parcelId),
      getPendingAttachmentTotalBytes(userId),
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
      setOfflineStorageAvailable(idbOk);
      setPendingOps(ops);
      setPendingAttachments(attMap);
      setPendingAttachmentBytes(totalAttBytes);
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
        if ((op.status ?? "queued") === "needs_attention") {
          continue;
        }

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
              status: "queued",
              retry_count: op.retry_count + 1,
              last_error: extractErrorMessage(networkErr, "Network unreachable."),
            });
            break;
          }

          if (!res.data) {
            const status = res.response.status;
            const errMsg = extractErrorMessage(res.error, "Failed to sync observation.");
            if (isNetworkOrTransientError(status)) {
              await updatePendingOp({
                ...op,
                status: "queued",
                retry_count: op.retry_count + 1,
                last_error: errMsg,
              });
              break;
            }
            if (status === 409) {
              await removePendingOp(op.op_id);
              continue;
            }
            // Permanent 4xx (400, 403, 404, 422): park ONLY this op in needs_attention and continue draining FIFO.
            await updatePendingOp({
              ...op,
              status: "needs_attention",
              retry_count: op.retry_count + 1,
              last_error: errMsg,
            });
            continue;
          }

          const serverEvent = res.data.data.event;
          const queuedPhotos = await listPendingAttachmentsForEvent(userId, op.client_event_id);
          let photoTransientError = false;
          let photoPermanentError: string | null = null;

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
                  photoTransientError = true;
                  break;
                }
                if (status === 409) {
                  await removePendingAttachment(photo.attachment_op_id);
                  continue;
                }
                photoPermanentError = extractErrorMessage(
                  presignRes.error,
                  "Photo upload presign failed.",
                );
                break;
              }

              const putResp = await globalThis.fetch(presignRes.data.upload_url, {
                method: "PUT",
                headers: presignRes.data.required_headers,
                body: photo.blob,
              });
              if (!putResp.ok) {
                if (isNetworkOrTransientError(putResp.status)) {
                  photoTransientError = true;
                  break;
                }
                photoPermanentError = `Storage upload rejected (HTTP ${putResp.status}).`;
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
                  photoTransientError = true;
                  break;
                }
                const finErrMsg = extractErrorMessage(
                  finalizeRes.error,
                  "Attachment failed image verification.",
                );
                if (finStatus === 422) {
                  const finCode = extractErrorCode(finalizeRes.error);
                  if (finCode === "quota_exceeded") {
                    photoPermanentError = finErrMsg;
                    break;
                  }
                  await removePendingAttachment(photo.attachment_op_id);
                  photoPermanentError = finErrMsg;
                  continue;
                }
                photoPermanentError = finErrMsg;
                break;
              }

              await removePendingAttachment(photo.attachment_op_id);
            } catch {
              photoTransientError = true;
              break;
            }
          }

          if (photoTransientError) {
            await updatePendingOp({
              ...op,
              status: "queued",
              retry_count: op.retry_count + 1,
              last_error: "Photo upload paused while offline.",
            });
            break;
          }

          if (photoPermanentError) {
            await updatePendingOp({
              ...op,
              status: "needs_attention",
              retry_count: op.retry_count + 1,
              last_error: photoPermanentError,
            });
            continue;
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
              status: "queued",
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
          if (isNetworkOrTransientError(status)) {
            await updatePendingOp({
              ...op,
              status: "queued",
              retry_count: op.retry_count + 1,
              last_error: errMsg,
            });
            break;
          }
          await updatePendingOp({
            ...op,
            status: "needs_attention",
            retry_count: op.retry_count + 1,
            last_error: errMsg,
          });
          continue;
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
    const maxTicks = 48;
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

      const incomingBytes = photoFiles.reduce((sum, f) => sum + f.size, 0);
      const currentPendingBytes = await getPendingAttachmentTotalBytes(userId);
      if (currentPendingBytes + incomingBytes > MAX_PENDING_ATTACHMENT_TOTAL_BYTES) {
        const msg = `Queued offline photos would exceed the ${(MAX_PENDING_ATTACHMENT_TOTAL_BYTES / (1024 * 1024)).toFixed(0)} MB device queue cap. Sync or discard pending photos first.`;
        if (mountedRef.current) setError(msg);
        throw new OfflineAttachmentQuotaError(
          currentPendingBytes + incomingBytes,
          MAX_PENDING_ATTACHMENT_TOTAL_BYTES,
        );
      }

      const op: PendingCreateOp = {
        op_id: `op:${clientEventId}`,
        kind: "create",
        user_id: userId,
        farm_id: input.farmId,
        parcel_id: input.parcelId,
        client_event_id: clientEventId,
        payload,
        created_at: nowIso,
        status: "queued",
        retry_count: 0,
        last_error: null,
      };

      const queuedOk = await enqueuePendingOp(op);
      if (!queuedOk) {
        // Private browsing or IndexedDB blocked: fall back to direct network submit when online.
        const onlineNow = typeof navigator === "undefined" ? isOnline : navigator.onLine;
        if (!onlineNow) {
          const msg =
            "Offline storage is unavailable in this private browsing session. Reconnect to save.";
          if (mountedRef.current) setError(msg);
          return null;
        }
        const postRes = await apiClient.POST("/api/v1/parcels/{parcel_id}/field-events", {
          params: { path: { parcel_id: input.parcelId } },
          body: payload,
        });
        if (!postRes.data) {
          if (mountedRef.current) {
            setError(extractErrorMessage(postRes.error, "Unable to save field observation."));
          }
          return null;
        }
        await fetchServerEvents();
        onEventsChangedRef.current?.();
        return clientEventId;
      }

      try {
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
      } catch (err) {
        await removePendingOp(op.op_id);
        await refreshLocalStores();
        if (err instanceof OfflineAttachmentQuotaError && mountedRef.current) {
          setError(err.message);
        }
        throw err;
      }

      await refreshLocalStores();

      const onlineNow = typeof navigator === "undefined" ? isOnline : navigator.onLine;
      if (onlineNow) {
        await syncNow();
      }
      return clientEventId;
    },
    [userId, isOnline, refreshLocalStores, syncNow, fetchServerEvents],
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
        status: "queued",
        retry_count: 0,
        last_error: null,
      };
      const queuedOk = await enqueuePendingOp(op);
      if (!queuedOk) {
        const onlineNow = typeof navigator === "undefined" ? isOnline : navigator.onLine;
        if (!onlineNow) {
          if (mountedRef.current) {
            setError(
              "Offline storage is unavailable in this private browsing session. Reconnect to edit.",
            );
          }
          return;
        }
        const patchRes = await apiClient.PATCH("/api/v1/field-events/{event_id}", {
          params: { path: { event_id: eventId } },
          body: { expected_version: expectedVersion, ...patch },
        });
        if (patchRes.data) {
          await fetchServerEvents();
          onEventsChangedRef.current?.();
        } else if (mountedRef.current) {
          setError(extractErrorMessage(patchRes.error, "Unable to update field observation."));
        }
        return;
      }
      await refreshLocalStores();

      const onlineNow = typeof navigator === "undefined" ? isOnline : navigator.onLine;
      if (onlineNow) {
        await syncNow();
      }
    },
    [userId, farmId, parcelId, isOnline, refreshLocalStores, syncNow, fetchServerEvents],
  );

  const retryPendingCreate = React.useCallback(
    async (
      op: PendingCreateOp,
      updates: Partial<
        Pick<
          CreateFieldEventPayload,
          "title" | "category" | "severity" | "notes" | "longitude" | "latitude" | "location_source"
        >
      >,
    ): Promise<void> => {
      if (!userId) return;
      const updatedOp: PendingCreateOp = {
        ...op,
        status: "queued",
        last_error: null,
        payload: {
          ...op.payload,
          ...updates,
        },
      };
      await updatePendingOp(updatedOp);
      await refreshLocalStores();
      const onlineNow = typeof navigator === "undefined" ? isOnline : navigator.onLine;
      if (onlineNow) {
        await syncNow();
      }
    },
    [userId, isOnline, refreshLocalStores, syncNow],
  );

  const retryPendingEdit = React.useCallback(
    async (op: PendingEditOp, patchUpdates: UpdateFieldEventPayload): Promise<void> => {
      if (!userId) return;
      const updatedOp: PendingEditOp = {
        ...op,
        status: "queued",
        last_error: null,
        patch: {
          ...op.patch,
          ...patchUpdates,
        },
      };
      await updatePendingOp(updatedOp);
      await refreshLocalStores();
      const onlineNow = typeof navigator === "undefined" ? isOnline : navigator.onLine;
      if (onlineNow) {
        await syncNow();
      }
    },
    [userId, isOnline, refreshLocalStores, syncNow],
  );

  const discardPendingEdit = React.useCallback(
    async (op: PendingEditOp): Promise<void> => {
      await removePendingOp(op.op_id);
      await refreshLocalStores();
    },
    [refreshLocalStores],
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

  const needsAttentionCount = React.useMemo(
    () => pendingOps.filter((op) => (op.status ?? "queued") === "needs_attention").length,
    [pendingOps],
  );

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
    needsAttentionCount,
    pendingAttachmentBytes,
    maxPendingAttachmentBytes: MAX_PENDING_ATTACHMENT_TOTAL_BYTES,
    offlineStorageAvailable,
    conflicts,
    conflictCount: conflicts.length,
    createEventOfflineFirst,
    updateEventOfflineFirst,
    retryPendingCreate,
    retryPendingEdit,
    discardPendingEdit,
    resolveConflict,
    deleteSyncedEvent,
    deletePendingCreate,
    getCleanAttachmentUrl,
    syncNow,
    refresh: fetchServerEvents,
  };
}
