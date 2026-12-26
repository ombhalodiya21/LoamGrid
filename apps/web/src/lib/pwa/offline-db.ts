// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import type {
  FieldEventCategory,
  FieldEventItem,
  FieldEventSeverity,
  LocationSource,
} from "@/lib/api/client";

const DB_NAME = "loamgrid-offline-v1";
const DB_VERSION = 1;

const STORE_PENDING_OPS = "pending_ops";
const STORE_PENDING_ATTACHMENTS = "pending_attachments";
const STORE_CACHED_EVENTS = "cached_events";
const STORE_SYNC_CONFLICTS = "sync_conflicts";

export const MAX_PENDING_ATTACHMENT_TOTAL_BYTES = 50 * 1024 * 1024;

export type PendingOpStatus = "queued" | "needs_attention";

export class OfflineAttachmentQuotaError extends Error {
  readonly totalBytes: number;
  readonly limitBytes: number;

  constructor(totalBytes: number, limitBytes: number = MAX_PENDING_ATTACHMENT_TOTAL_BYTES) {
    super(
      `Queued offline photos (${(totalBytes / (1024 * 1024)).toFixed(1)} MB) exceed the ${(limitBytes / (1024 * 1024)).toFixed(0)} MB device queue cap.`,
    );
    this.name = "OfflineAttachmentQuotaError";
    this.totalBytes = totalBytes;
    this.limitBytes = limitBytes;
  }
}

export class OfflineStorageUnavailableError extends Error {
  constructor() {
    super("Device offline storage (IndexedDB) is unavailable in this browser session.");
    this.name = "OfflineStorageUnavailableError";
  }
}

export interface CreateFieldEventPayload {
  client_event_id: string;
  category: FieldEventCategory;
  severity: FieldEventSeverity;
  title: string;
  notes: string | null;
  tags: string[];
  longitude: number;
  latitude: number;
  gps_accuracy_m: number | null;
  location_source: LocationSource;
  observed_at: string;
  season_id: string | null;
}

export interface UpdateFieldEventPayload {
  category?: FieldEventCategory;
  severity?: FieldEventSeverity;
  title?: string;
  notes?: string | null;
  tags?: string[];
  longitude?: number;
  latitude?: number;
  gps_accuracy_m?: number | null;
  location_source?: LocationSource;
  observed_at?: string;
  season_id?: string | null;
}

export interface PendingCreateOp {
  op_id: string;
  kind: "create";
  user_id: string;
  farm_id: string;
  parcel_id: string;
  client_event_id: string;
  payload: CreateFieldEventPayload;
  created_at: string;
  status?: PendingOpStatus;
  retry_count: number;
  last_error: string | null;
}

export interface PendingEditOp {
  op_id: string;
  kind: "edit";
  user_id: string;
  farm_id: string;
  parcel_id: string;
  event_id: string;
  expected_version: number;
  patch: UpdateFieldEventPayload;
  created_at: string;
  status?: PendingOpStatus;
  retry_count: number;
  last_error: string | null;
}

export type PendingOp = PendingCreateOp | PendingEditOp;

interface StoredPendingAttachmentRow {
  attachment_op_id: string;
  user_id: string;
  farm_id: string;
  parcel_id: string;
  client_event_id: string;
  client_attachment_id: string;
  filename: string;
  mime_type: string;
  byte_size: number;
  bytes: ArrayBuffer;
  created_at: string;
}

export interface PendingAttachmentRecord {
  attachment_op_id: string;
  user_id: string;
  farm_id: string;
  parcel_id: string;
  client_event_id: string;
  client_attachment_id: string;
  filename: string;
  mime_type: string;
  byte_size: number;
  blob: Blob;
  created_at: string;
}

export interface CachedEventsRecord {
  cache_key: string;
  user_id: string;
  parcel_id: string;
  items: FieldEventItem[];
  updated_at: string;
}

export interface SyncConflictRecord {
  conflict_id: string;
  op_id: string;
  user_id: string;
  farm_id: string;
  parcel_id: string;
  event_id: string;
  local_patch: UpdateFieldEventPayload;
  server_record: FieldEventItem;
  detected_at: string;
}

function getIndexedDbFactory(): IDBFactory | null {
  try {
    if (typeof globalThis === "undefined" || !("indexedDB" in globalThis) || !globalThis.indexedDB) {
      return null;
    }
    return globalThis.indexedDB;
  } catch {
    return null;
  }
}

async function openOfflineDb(): Promise<IDBDatabase | null> {
  const idb = getIndexedDbFactory();
  if (!idb) return null;

  return await new Promise<IDBDatabase | null>((resolve) => {
    try {
      const req = idb.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE_PENDING_OPS)) {
          const store = db.createObjectStore(STORE_PENDING_OPS, { keyPath: "op_id" });
          store.createIndex("by_user", "user_id", { unique: false });
          store.createIndex("by_user_parcel", ["user_id", "parcel_id"], { unique: false });
        }
        if (!db.objectStoreNames.contains(STORE_PENDING_ATTACHMENTS)) {
          const store = db.createObjectStore(STORE_PENDING_ATTACHMENTS, {
            keyPath: "attachment_op_id",
          });
          store.createIndex("by_user", "user_id", { unique: false });
          store.createIndex("by_client_event", ["user_id", "client_event_id"], { unique: false });
        }
        if (!db.objectStoreNames.contains(STORE_CACHED_EVENTS)) {
          const store = db.createObjectStore(STORE_CACHED_EVENTS, { keyPath: "cache_key" });
          store.createIndex("by_user", "user_id", { unique: false });
        }
        if (!db.objectStoreNames.contains(STORE_SYNC_CONFLICTS)) {
          const store = db.createObjectStore(STORE_SYNC_CONFLICTS, { keyPath: "conflict_id" });
          store.createIndex("by_user", "user_id", { unique: false });
          store.createIndex("by_user_parcel", ["user_id", "parcel_id"], { unique: false });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
      req.onblocked = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

export async function isOfflineStorageAvailable(): Promise<boolean> {
  const db = await openOfflineDb();
  if (!db) return false;
  db.close();
  return true;
}

function idbReq<T>(req: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error ?? new Error("IndexedDB request failed."));
  });
}

function idbTxDone(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error ?? new Error("IndexedDB transaction failed."));
    tx.onabort = () => reject(tx.error ?? new Error("IndexedDB transaction aborted."));
  });
}

async function blobToArrayBuffer(blob: Blob): Promise<ArrayBuffer> {
  if (typeof blob.arrayBuffer === "function") {
    return await blob.arrayBuffer();
  }
  return await new Promise<ArrayBuffer>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as ArrayBuffer);
    reader.onerror = () => reject(reader.error ?? new Error("Failed reading attachment blob."));
    reader.readAsArrayBuffer(blob);
  });
}

export async function enqueuePendingOp(op: PendingOp): Promise<boolean> {
  const db = await openOfflineDb();
  if (!db) return false;
  try {
    const tx = db.transaction(STORE_PENDING_OPS, "readwrite");
    tx.objectStore(STORE_PENDING_OPS).put({
      ...op,
      status: op.status ?? "queued",
    });
    await idbTxDone(tx);
    return true;
  } finally {
    db.close();
  }
}

export async function updatePendingOp(op: PendingOp): Promise<boolean> {
  return enqueuePendingOp(op);
}

export async function removePendingOp(opId: string): Promise<void> {
  const db = await openOfflineDb();
  if (!db) return;
  try {
    const tx = db.transaction([STORE_PENDING_OPS, STORE_PENDING_ATTACHMENTS], "readwrite");
    const opsStore = tx.objectStore(STORE_PENDING_OPS);
    const attStore = tx.objectStore(STORE_PENDING_ATTACHMENTS);
    const existing = (await idbReq(opsStore.get(opId))) as PendingOp | undefined;
    if (existing && existing.kind === "create") {
      const attKeys = await idbReq(
        attStore.index("by_client_event").getAllKeys([
          existing.user_id,
          existing.client_event_id,
        ]),
      );
      for (const attKey of attKeys) {
        attStore.delete(attKey);
      }
    }
    opsStore.delete(opId);
    await idbTxDone(tx);
  } finally {
    db.close();
  }
}

export async function listPendingOps(
  userId: string,
  parcelId?: string,
): Promise<PendingOp[]> {
  const db = await openOfflineDb();
  if (!db) return [];
  try {
    const tx = db.transaction(STORE_PENDING_OPS, "readonly");
    const store = tx.objectStore(STORE_PENDING_OPS);
    const items = parcelId
      ? ((await idbReq(store.index("by_user_parcel").getAll([userId, parcelId]))) as PendingOp[])
      : ((await idbReq(store.index("by_user").getAll(userId))) as PendingOp[]);
    return items.sort((a, b) => a.created_at.localeCompare(b.created_at));
  } finally {
    db.close();
  }
}

export async function getPendingAttachmentTotalBytes(userId: string): Promise<number> {
  const db = await openOfflineDb();
  if (!db) return 0;
  try {
    const tx = db.transaction(STORE_PENDING_ATTACHMENTS, "readonly");
    const rows = (await idbReq(
      tx.objectStore(STORE_PENDING_ATTACHMENTS).index("by_user").getAll(userId),
    )) as StoredPendingAttachmentRow[];
    return rows.reduce((sum, row) => sum + Number(row.byte_size || 0), 0);
  } finally {
    db.close();
  }
}

export async function enqueuePendingAttachment(input: {
  attachment_op_id: string;
  user_id: string;
  farm_id: string;
  parcel_id: string;
  client_event_id: string;
  client_attachment_id: string;
  filename: string;
  mime_type: string;
  byte_size: number;
  blob: Blob;
  created_at: string;
}): Promise<boolean> {
  const db = await openOfflineDb();
  if (!db) return false;
  try {
    const checkTx = db.transaction(STORE_PENDING_ATTACHMENTS, "readonly");
    const existingRows = (await idbReq(
      checkTx.objectStore(STORE_PENDING_ATTACHMENTS).index("by_user").getAll(input.user_id),
    )) as StoredPendingAttachmentRow[];
    await idbTxDone(checkTx);

    const otherBytes = existingRows
      .filter((row) => row.attachment_op_id !== input.attachment_op_id)
      .reduce((sum, row) => sum + Number(row.byte_size || 0), 0);
    const projectedBytes = otherBytes + input.byte_size;
    if (projectedBytes > MAX_PENDING_ATTACHMENT_TOTAL_BYTES) {
      throw new OfflineAttachmentQuotaError(projectedBytes, MAX_PENDING_ATTACHMENT_TOTAL_BYTES);
    }

    const bytes = await blobToArrayBuffer(input.blob);
    const row: StoredPendingAttachmentRow = {
      attachment_op_id: input.attachment_op_id,
      user_id: input.user_id,
      farm_id: input.farm_id,
      parcel_id: input.parcel_id,
      client_event_id: input.client_event_id,
      client_attachment_id: input.client_attachment_id,
      filename: input.filename,
      mime_type: input.mime_type,
      byte_size: input.byte_size,
      bytes,
      created_at: input.created_at,
    };
    const tx = db.transaction(STORE_PENDING_ATTACHMENTS, "readwrite");
    tx.objectStore(STORE_PENDING_ATTACHMENTS).put(row);
    await idbTxDone(tx);
    return true;
  } finally {
    db.close();
  }
}

export async function listPendingAttachmentsForEvent(
  userId: string,
  clientEventId: string,
): Promise<PendingAttachmentRecord[]> {
  const db = await openOfflineDb();
  if (!db) return [];
  try {
    const tx = db.transaction(STORE_PENDING_ATTACHMENTS, "readonly");
    const rows = (await idbReq(
      tx.objectStore(STORE_PENDING_ATTACHMENTS).index("by_client_event").getAll([
        userId,
        clientEventId,
      ]),
    )) as StoredPendingAttachmentRow[];
    return rows
      .sort((a, b) => a.created_at.localeCompare(b.created_at))
      .map((row) => ({
        attachment_op_id: row.attachment_op_id,
        user_id: row.user_id,
        farm_id: row.farm_id,
        parcel_id: row.parcel_id,
        client_event_id: row.client_event_id,
        client_attachment_id: row.client_attachment_id,
        filename: row.filename,
        mime_type: row.mime_type,
        byte_size: row.byte_size,
        blob: new Blob([row.bytes], { type: row.mime_type }),
        created_at: row.created_at,
      }));
  } finally {
    db.close();
  }
}

export async function removePendingAttachment(attachmentOpId: string): Promise<void> {
  const db = await openOfflineDb();
  if (!db) return;
  try {
    const tx = db.transaction(STORE_PENDING_ATTACHMENTS, "readwrite");
    tx.objectStore(STORE_PENDING_ATTACHMENTS).delete(attachmentOpId);
    await idbTxDone(tx);
  } finally {
    db.close();
  }
}

export async function putCachedEvents(
  userId: string,
  parcelId: string,
  items: FieldEventItem[],
): Promise<void> {
  const db = await openOfflineDb();
  if (!db) return;
  try {
    const record: CachedEventsRecord = {
      cache_key: `${userId}::${parcelId}`,
      user_id: userId,
      parcel_id: parcelId,
      items,
      updated_at: new Date().toISOString(),
    };
    const tx = db.transaction(STORE_CACHED_EVENTS, "readwrite");
    tx.objectStore(STORE_CACHED_EVENTS).put(record);
    await idbTxDone(tx);
  } finally {
    db.close();
  }
}

export async function getCachedEvents(
  userId: string,
  parcelId: string,
): Promise<FieldEventItem[]> {
  const db = await openOfflineDb();
  if (!db) return [];
  try {
    const tx = db.transaction(STORE_CACHED_EVENTS, "readonly");
    const rec = (await idbReq(
      tx.objectStore(STORE_CACHED_EVENTS).get(`${userId}::${parcelId}`),
    )) as CachedEventsRecord | undefined;
    return rec?.items ?? [];
  } finally {
    db.close();
  }
}

export async function putSyncConflict(conflict: SyncConflictRecord): Promise<void> {
  const db = await openOfflineDb();
  if (!db) return;
  try {
    const tx = db.transaction(STORE_SYNC_CONFLICTS, "readwrite");
    tx.objectStore(STORE_SYNC_CONFLICTS).put(conflict);
    await idbTxDone(tx);
  } finally {
    db.close();
  }
}

export async function listSyncConflicts(
  userId: string,
  parcelId?: string,
): Promise<SyncConflictRecord[]> {
  const db = await openOfflineDb();
  if (!db) return [];
  try {
    const tx = db.transaction(STORE_SYNC_CONFLICTS, "readonly");
    const store = tx.objectStore(STORE_SYNC_CONFLICTS);
    const items = parcelId
      ? ((await idbReq(
          store.index("by_user_parcel").getAll([userId, parcelId]),
        )) as SyncConflictRecord[])
      : ((await idbReq(store.index("by_user").getAll(userId))) as SyncConflictRecord[]);
    return items.sort((a, b) => a.detected_at.localeCompare(b.detected_at));
  } finally {
    db.close();
  }
}

export async function removeSyncConflict(conflictId: string): Promise<void> {
  const db = await openOfflineDb();
  if (!db) return;
  try {
    const tx = db.transaction(STORE_SYNC_CONFLICTS, "readwrite");
    tx.objectStore(STORE_SYNC_CONFLICTS).delete(conflictId);
    await idbTxDone(tx);
  } finally {
    db.close();
  }
}

async function deleteStoreKeysForUser(
  store: IDBObjectStore,
  userId: string,
): Promise<void> {
  const keys = await idbReq(store.index("by_user").getAllKeys(userId));
  for (const key of keys) {
    store.delete(key);
  }
}

/**
 * Wipe offline scouting ops, queued photos, cached events, and conflicts on logout or user switch
 * so shared field tablets never leak one user's observations to another account.
 */
export async function clearUserOfflineData(userId?: string | null): Promise<void> {
  const db = await openOfflineDb();
  if (!db) return;
  try {
    const storeNames = [
      STORE_PENDING_OPS,
      STORE_PENDING_ATTACHMENTS,
      STORE_CACHED_EVENTS,
      STORE_SYNC_CONFLICTS,
    ];
    const tx = db.transaction(storeNames, "readwrite");
    if (!userId) {
      for (const name of storeNames) {
        tx.objectStore(name).clear();
      }
    } else {
      await Promise.all(
        storeNames.map((name) => deleteStoreKeysForUser(tx.objectStore(name), userId)),
      );
    }
    await idbTxDone(tx);
  } catch {
    // Best-effort offline cleanup should never block logout.
  } finally {
    db.close();
  }
}
