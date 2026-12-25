// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import {
  apiClient,
  extractErrorCode,
  extractErrorMessage,
  type CreateResearchExportRequest,
  type ErrorEnvelope,
  type ResearchExportDownloadResponse,
  type ResearchExportResponse,
} from "@/lib/api/client";

export const FARM_EXPORTS_POLL_INTERVAL_MS = 3000;

export interface UseFarmExportsOptions {
  loadErrorFallback?: string;
  createErrorFallback?: string;
  downloadErrorFallback?: string;
  downloadExpiredFallback?: string;
  deleteErrorFallback?: string;
  onSettledChange?: () => void;
}

export interface UseFarmExportsResult {
  exports: ResearchExportResponse[];
  total: number;
  isLoading: boolean;
  error: string | null;
  requestId: string | null;
  actionError: string | null;
  createActionError: string | null;
  historyActionError: string | null;
  historyActionVariant: "warning" | "error";
  isCreating: boolean;
  downloadingId: string | null;
  deletingId: string | null;
  hasActiveExports: boolean;
  createExport: (payload: CreateResearchExportRequest) => Promise<ResearchExportResponse | null>;
  requestDownload: (exportId: string) => Promise<ResearchExportDownloadResponse | null>;
  deleteExport: (exportId: string) => Promise<boolean>;
  reload: () => Promise<void>;
  clearActionError: () => void;
}

interface FarmExportsSnapshot {
  farmId: string | null;
  items: ResearchExportResponse[];
  total: number;
  error: string | null;
  requestId: string | null;
}

type FetchOutcome =
  | {
      ok: true;
      farmId: string;
      items: ResearchExportResponse[];
      total: number;
    }
  | {
      ok: false;
      farmId: string;
      error: string;
      requestId: string | null;
    };

function isExportActive(item: ResearchExportResponse): boolean {
  return item.status === "queued" || item.status === "running";
}

async function fetchFarmExportsOutcome(
  farmId: string,
  loadErrorFallback: string,
  signal?: AbortSignal,
): Promise<FetchOutcome | null> {
  try {
    const res = await apiClient.GET("/api/v1/farms/{farm_id}/exports", {
      params: {
        path: { farm_id: farmId },
        query: { limit: 50, offset: 0 },
      },
      signal,
    });
    if (signal?.aborted) return null;

    if (res.data && Array.isArray(res.data.items)) {
      return {
        ok: true,
        farmId,
        items: res.data.items,
        total: res.data.total ?? res.data.items.length,
      };
    }
    const errObj = res.error as Partial<ErrorEnvelope> | undefined;
    return {
      ok: false,
      farmId,
      error: extractErrorMessage(res.error, loadErrorFallback),
      requestId: errObj?.error?.request_id ?? null,
    };
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") return null;
    if (signal?.aborted) return null;
    return {
      ok: false,
      farmId,
      error: extractErrorMessage(err, loadErrorFallback),
      requestId: null,
    };
  }
}

export function useFarmExports(
  farmId: string | null,
  options: UseFarmExportsOptions = {},
): UseFarmExportsResult {
  const {
    loadErrorFallback = "Unable to load farm research exports.",
    createErrorFallback = "Unable to queue research export.",
    downloadErrorFallback = "Unable to generate presigned download link.",
    downloadExpiredFallback = "This research export has expired and is no longer available for download.",
    deleteErrorFallback = "Unable to delete research export.",
    onSettledChange,
  } = options;

  const [snapshot, setSnapshot] = React.useState<FarmExportsSnapshot>({
    farmId: null,
    items: [],
    total: 0,
    error: null,
    requestId: null,
  });
  const [pollEpoch, setPollEpoch] = React.useState<number>(0);
  const [actionError, setActionError] = React.useState<string | null>(null);
  const [createActionError, setCreateActionError] = React.useState<string | null>(null);
  const [historyActionError, setHistoryActionError] = React.useState<string | null>(null);
  const [historyActionVariant, setHistoryActionVariant] = React.useState<"warning" | "error">(
    "error",
  );
  const [isCreating, setIsCreating] = React.useState<boolean>(false);
  const [downloadingId, setDownloadingId] = React.useState<string | null>(null);
  const [deletingId, setDeletingId] = React.useState<string | null>(null);

  const mountedRef = React.useRef(true);
  const activeFarmRef = React.useRef<string | null>(farmId);
  const reloadControllerRef = React.useRef<AbortController | null>(null);
  const requestSeqRef = React.useRef<number>(0);
  const prevActiveCountRef = React.useRef<number>(0);
  const onSettledRef = React.useRef(onSettledChange);

  React.useEffect(() => {
    onSettledRef.current = onSettledChange;
  }, [onSettledChange]);

  React.useEffect(() => {
    mountedRef.current = true;
    activeFarmRef.current = farmId;
    prevActiveCountRef.current = 0;
    return () => {
      mountedRef.current = false;
      reloadControllerRef.current?.abort();
      reloadControllerRef.current = null;
    };
  }, [farmId]);

  const applyOutcome = React.useCallback((outcome: FetchOutcome | null, seq: number) => {
    if (!outcome || !mountedRef.current || activeFarmRef.current !== outcome.farmId) {
      return;
    }
    if (seq < requestSeqRef.current) {
      return;
    }

    if (outcome.ok) {
      const nextActiveCount = outcome.items.filter(isExportActive).length;
      if (prevActiveCountRef.current > 0 && nextActiveCount < prevActiveCountRef.current) {
        onSettledRef.current?.();
      }
      prevActiveCountRef.current = nextActiveCount;
      setSnapshot({
        farmId: outcome.farmId,
        items: outcome.items,
        total: outcome.total,
        error: null,
        requestId: null,
      });
    } else {
      setSnapshot((prev) => ({
        farmId: outcome.farmId,
        items: prev.farmId === outcome.farmId ? prev.items : [],
        total: prev.farmId === outcome.farmId ? prev.total : 0,
        error: outcome.error,
        requestId: outcome.requestId,
      }));
    }
    setPollEpoch((prev) => prev + 1);
  }, []);

  React.useEffect(() => {
    if (!farmId) return;
    const controller = new AbortController();
    const seq = ++requestSeqRef.current;
    void fetchFarmExportsOutcome(farmId, loadErrorFallback, controller.signal).then((outcome) =>
      applyOutcome(outcome, seq),
    );
    return () => {
      controller.abort();
    };
  }, [farmId, loadErrorFallback, applyOutcome]);

  const isCurrent = farmId !== null && snapshot.farmId === farmId;
  const exportsList = React.useMemo(
    () => (isCurrent ? snapshot.items : []),
    [isCurrent, snapshot.items],
  );
  const total = isCurrent ? snapshot.total : 0;
  const isLoading = farmId !== null && !isCurrent;
  const error = isCurrent ? snapshot.error : null;
  const requestId = isCurrent ? snapshot.requestId : null;

  const hasActiveExports = React.useMemo(
    () => exportsList.some(isExportActive),
    [exportsList],
  );

  React.useEffect(() => {
    if (!farmId || !hasActiveExports) return;

    let timerId: ReturnType<typeof setTimeout> | null = null;
    let pollController: AbortController | null = null;
    let cancelled = false;

    const clearScheduled = () => {
      if (timerId !== null) {
        clearTimeout(timerId);
        timerId = null;
      }
    };

    const runPoll = () => {
      if (cancelled) return;
      if (typeof document !== "undefined" && document.visibilityState !== "visible") {
        return;
      }
      pollController?.abort();
      const controller = new AbortController();
      pollController = controller;
      const seq = ++requestSeqRef.current;
      void fetchFarmExportsOutcome(farmId, loadErrorFallback, controller.signal).then((outcome) =>
        applyOutcome(outcome, seq),
      );
    };

    const scheduleNext = () => {
      clearScheduled();
      if (cancelled) return;
      if (typeof document !== "undefined" && document.visibilityState !== "visible") {
        return;
      }
      timerId = setTimeout(runPoll, FARM_EXPORTS_POLL_INTERVAL_MS);
    };

    const onVisibilityChange = () => {
      if (typeof document === "undefined") return;
      if (document.visibilityState === "visible") {
        clearScheduled();
        runPoll();
      } else {
        clearScheduled();
        pollController?.abort();
      }
    };

    scheduleNext();
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", onVisibilityChange);
    }

    return () => {
      cancelled = true;
      clearScheduled();
      pollController?.abort();
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", onVisibilityChange);
      }
    };
  }, [farmId, hasActiveExports, pollEpoch, loadErrorFallback, applyOutcome]);

  const reload = React.useCallback(async () => {
    if (!farmId) return;
    reloadControllerRef.current?.abort();
    const controller = new AbortController();
    reloadControllerRef.current = controller;
    const seq = ++requestSeqRef.current;
    const outcome = await fetchFarmExportsOutcome(farmId, loadErrorFallback, controller.signal);
    applyOutcome(outcome, seq);
  }, [farmId, loadErrorFallback, applyOutcome]);

  const createExport = React.useCallback(
    async (payload: CreateResearchExportRequest): Promise<ResearchExportResponse | null> => {
      if (!farmId) return null;
      setIsCreating(true);
      setActionError(null);
      setCreateActionError(null);
      try {
        const res = await apiClient.POST("/api/v1/exports", {
          body: payload,
        });
        if (!mountedRef.current || activeFarmRef.current !== farmId) return null;
        if (res.data) {
          await reload();
          return res.data;
        }
        const msg = extractErrorMessage(res.error, createErrorFallback);
        setCreateActionError(msg);
        setActionError(msg);
        return null;
      } catch (err) {
        if (!mountedRef.current || activeFarmRef.current !== farmId) return null;
        const msg = extractErrorMessage(err, createErrorFallback);
        setCreateActionError(msg);
        setActionError(msg);
        return null;
      } finally {
        if (mountedRef.current && activeFarmRef.current === farmId) {
          setIsCreating(false);
        }
      }
    },
    [farmId, createErrorFallback, reload],
  );

  const requestDownload = React.useCallback(
    async (exportId: string): Promise<ResearchExportDownloadResponse | null> => {
      if (!farmId) return null;
      setDownloadingId(exportId);
      setActionError(null);
      setHistoryActionError(null);
      try {
        const res = await apiClient.GET("/api/v1/exports/{export_id}/download", {
          params: { path: { export_id: exportId } },
        });
        if (!mountedRef.current || activeFarmRef.current !== farmId) return null;
        if (res.data) {
          return res.data;
        }
        const isExpired =
          res.response?.status === 410 || extractErrorCode(res.error) === "export_expired";
        const msg = extractErrorMessage(
          res.error,
          isExpired ? downloadExpiredFallback : downloadErrorFallback,
        );
        setHistoryActionVariant(isExpired ? "warning" : "error");
        setHistoryActionError(msg);
        setActionError(msg);
        if (isExpired) {
          void reload();
        }
        return null;
      } catch (err) {
        if (!mountedRef.current || activeFarmRef.current !== farmId) return null;
        const msg = extractErrorMessage(err, downloadErrorFallback);
        setHistoryActionVariant("error");
        setHistoryActionError(msg);
        setActionError(msg);
        return null;
      } finally {
        if (mountedRef.current && activeFarmRef.current === farmId) {
          setDownloadingId(null);
        }
      }
    },
    [farmId, downloadErrorFallback, downloadExpiredFallback, reload],
  );

  const deleteExport = React.useCallback(
    async (exportId: string): Promise<boolean> => {
      if (!farmId) return false;
      setDeletingId(exportId);
      setActionError(null);
      setHistoryActionError(null);
      try {
        const res = await apiClient.DELETE("/api/v1/exports/{export_id}", {
          params: { path: { export_id: exportId } },
        });
        if (!mountedRef.current || activeFarmRef.current !== farmId) return false;
        if (res.data) {
          await reload();
          onSettledRef.current?.();
          return true;
        }
        const msg = extractErrorMessage(res.error, deleteErrorFallback);
        setHistoryActionVariant("error");
        setHistoryActionError(msg);
        setActionError(msg);
        return false;
      } catch (err) {
        if (!mountedRef.current || activeFarmRef.current !== farmId) return false;
        const msg = extractErrorMessage(err, deleteErrorFallback);
        setHistoryActionVariant("error");
        setHistoryActionError(msg);
        setActionError(msg);
        return false;
      } finally {
        if (mountedRef.current && activeFarmRef.current === farmId) {
          setDeletingId(null);
        }
      }
    },
    [farmId, deleteErrorFallback, reload],
  );

  const clearActionError = React.useCallback(() => {
    setActionError(null);
    setCreateActionError(null);
    setHistoryActionError(null);
  }, []);

  return {
    exports: exportsList,
    total,
    isLoading,
    error,
    requestId,
    actionError,
    createActionError,
    historyActionError,
    historyActionVariant,
    isCreating,
    downloadingId,
    deletingId,
    hasActiveExports,
    createExport,
    requestDownload,
    deleteExport,
    reload,
    clearActionError,
  };
}
