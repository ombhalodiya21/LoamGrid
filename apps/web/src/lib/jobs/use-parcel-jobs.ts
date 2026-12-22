// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import {
  apiClient,
  extractErrorCode,
  extractErrorMessage,
  type EnrichmentProvider,
  type JobResponse,
} from "@/lib/api/client";

export const PARCEL_JOBS_POLL_INTERVAL_MS = 3000;

export interface UseParcelJobsOptions {
  loadErrorFallback?: string;
  refreshErrorFallback?: string;
  retryErrorFallback?: string;
}

export interface UseParcelJobsResult {
  jobs: JobResponse[];
  latestByType: Record<string, JobResponse>;
  isLoading: boolean;
  error: string | null;
  refreshError: string | null;
  quotaWarning: boolean;
  isRefreshing: boolean;
  retryingJobId: string | null;
  hasActiveJobs: boolean;
  triggerRefresh: (
    providers?: EnrichmentProvider[],
    forceRefresh?: boolean,
  ) => Promise<void>;
  retryJob: (jobId: string) => Promise<void>;
  reload: () => Promise<void>;
}

interface ParcelJobsSnapshot {
  parcelId: string | null;
  jobs: JobResponse[];
  latestByType: Record<string, JobResponse>;
  error: string | null;
}

function isJobActive(job: JobResponse): boolean {
  return job.status === "queued" || job.status === "running";
}

async function fetchParcelJobsSnapshot(
  parcelId: string,
  loadErrorFallback: string,
  signal?: AbortSignal,
): Promise<ParcelJobsSnapshot | null> {
  try {
    const res = await apiClient.GET("/api/v1/parcels/{parcel_id}/jobs", {
      params: {
        path: { parcel_id: parcelId },
        query: { limit: 20, offset: 0 },
      },
      signal,
    });
    if (signal?.aborted) return null;

    if (res.data && Array.isArray(res.data.items)) {
      return {
        parcelId,
        jobs: res.data.items,
        latestByType: res.data.latest_by_type ?? {},
        error: null,
      };
    }
    return {
      parcelId,
      jobs: [],
      latestByType: {},
      error: res.error ? extractErrorMessage(res.error, loadErrorFallback) : null,
    };
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") return null;
    if (signal?.aborted) return null;
    return {
      parcelId,
      jobs: [],
      latestByType: {},
      error: extractErrorMessage(err, loadErrorFallback),
    };
  }
}

export function useParcelJobs(
  parcelId: string | null,
  options: UseParcelJobsOptions = {},
): UseParcelJobsResult {
  const {
    loadErrorFallback = "Unable to load parcel enrichment jobs.",
    refreshErrorFallback = "Unable to refresh parcel enrichment jobs.",
    retryErrorFallback = "Unable to retry job.",
  } = options;

  const [snapshot, setSnapshot] = React.useState<ParcelJobsSnapshot>({
    parcelId: null,
    jobs: [],
    latestByType: {},
    error: null,
  });
  const [mutationParcelId, setMutationParcelId] = React.useState<string | null>(null);
  const [refreshError, setRefreshError] = React.useState<string | null>(null);
  const [quotaWarning, setQuotaWarning] = React.useState<boolean>(false);
  const [isRefreshing, setIsRefreshing] = React.useState<boolean>(false);
  const [retryingJobId, setRetryingJobId] = React.useState<string | null>(null);

  const mountedRef = React.useRef(true);
  const activeParcelRef = React.useRef<string | null>(parcelId);

  React.useEffect(() => {
    mountedRef.current = true;
    activeParcelRef.current = parcelId;
    return () => {
      mountedRef.current = false;
    };
  }, [parcelId]);

  const applySnapshot = React.useCallback((next: ParcelJobsSnapshot | null) => {
    if (!next || !mountedRef.current || activeParcelRef.current !== next.parcelId) {
      return;
    }
    setSnapshot(next);
  }, []);

  React.useEffect(() => {
    if (!parcelId) return;
    const controller = new AbortController();
    void fetchParcelJobsSnapshot(parcelId, loadErrorFallback, controller.signal).then(
      applySnapshot,
    );
    return () => {
      controller.abort();
    };
  }, [parcelId, loadErrorFallback, applySnapshot]);

  const isCurrent = parcelId !== null && snapshot.parcelId === parcelId;
  const jobs = React.useMemo(
    () => (isCurrent ? snapshot.jobs : []),
    [isCurrent, snapshot.jobs],
  );
  const latestByType = React.useMemo(
    () => (isCurrent ? snapshot.latestByType : {}),
    [isCurrent, snapshot.latestByType],
  );
  const isLoading = parcelId !== null && !isCurrent;
  const error = isCurrent ? snapshot.error : null;
  const effectiveRefreshError = mutationParcelId === parcelId ? refreshError : null;
  const effectiveQuotaWarning = mutationParcelId === parcelId ? quotaWarning : false;

  const hasActiveJobs = React.useMemo(() => {
    const allJobs = [...Object.values(latestByType), ...jobs];
    return allJobs.some(isJobActive);
  }, [latestByType, jobs]);

  React.useEffect(() => {
    if (!parcelId || !hasActiveJobs) return;

    let timerId: ReturnType<typeof setInterval> | null = null;
    const controller = new AbortController();

    const startTimer = () => {
      if (timerId !== null) return;
      if (typeof document !== "undefined" && document.visibilityState !== "visible") {
        return;
      }
      timerId = setInterval(() => {
        if (typeof document !== "undefined" && document.visibilityState !== "visible") {
          return;
        }
        void fetchParcelJobsSnapshot(parcelId, loadErrorFallback, controller.signal).then(
          applySnapshot,
        );
      }, PARCEL_JOBS_POLL_INTERVAL_MS);
    };

    const stopTimer = () => {
      if (timerId !== null) {
        clearInterval(timerId);
        timerId = null;
      }
    };

    const onVisibilityChange = () => {
      if (typeof document === "undefined") return;
      if (document.visibilityState === "visible") {
        void fetchParcelJobsSnapshot(parcelId, loadErrorFallback, controller.signal).then(
          applySnapshot,
        );
        startTimer();
      } else {
        stopTimer();
      }
    };

    startTimer();
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", onVisibilityChange);
    }

    return () => {
      stopTimer();
      controller.abort();
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", onVisibilityChange);
      }
    };
  }, [parcelId, hasActiveJobs, loadErrorFallback, applySnapshot]);

  const reload = React.useCallback(async () => {
    if (!parcelId) return;
    const next = await fetchParcelJobsSnapshot(parcelId, loadErrorFallback);
    applySnapshot(next);
  }, [parcelId, loadErrorFallback, applySnapshot]);

  const triggerRefresh = React.useCallback(
    async (providers?: EnrichmentProvider[], forceRefresh = false) => {
      if (!parcelId) return;
      setIsRefreshing(true);
      setMutationParcelId(parcelId);
      setRefreshError(null);
      try {
        const res = await apiClient.POST("/api/v1/parcels/{parcel_id}/enrichment/refresh", {
          params: { path: { parcel_id: parcelId } },
          body: {
            providers: providers ?? null,
            force_refresh: forceRefresh,
          },
        });
        if (!mountedRef.current || activeParcelRef.current !== parcelId) return;

        if (res.data) {
          const hitQuota = res.data.enrichment_summary.some(
            (item) => item.status === "quota_exceeded",
          );
          setQuotaWarning(hitQuota);
          await reload();
          return;
        }

        const code = extractErrorCode(res.error);
        if (res.response.status === 429 || code === "rate_limited" || code === "quota_exceeded") {
          setQuotaWarning(true);
        } else {
          setRefreshError(extractErrorMessage(res.error, refreshErrorFallback));
        }
      } catch (err) {
        if (!mountedRef.current || activeParcelRef.current !== parcelId) return;
        setRefreshError(extractErrorMessage(err, refreshErrorFallback));
      } finally {
        if (mountedRef.current && activeParcelRef.current === parcelId) {
          setIsRefreshing(false);
        }
      }
    },
    [parcelId, reload, refreshErrorFallback],
  );

  const retryJob = React.useCallback(
    async (jobId: string) => {
      if (!parcelId) return;
      setRetryingJobId(jobId);
      setMutationParcelId(parcelId);
      setRefreshError(null);
      try {
        const res = await apiClient.POST("/api/v1/jobs/{job_id}/retry", {
          params: { path: { job_id: jobId } },
        });
        if (!mountedRef.current || activeParcelRef.current !== parcelId) return;

        if (res.data) {
          await reload();
          return;
        }
        const code = extractErrorCode(res.error);
        if (res.response.status === 429 || code === "rate_limited" || code === "quota_exceeded") {
          setQuotaWarning(true);
        } else {
          setRefreshError(extractErrorMessage(res.error, retryErrorFallback));
        }
      } catch (err) {
        if (!mountedRef.current || activeParcelRef.current !== parcelId) return;
        setRefreshError(extractErrorMessage(err, retryErrorFallback));
      } finally {
        if (mountedRef.current && activeParcelRef.current === parcelId) {
          setRetryingJobId(null);
        }
      }
    },
    [parcelId, reload, retryErrorFallback],
  );

  return {
    jobs,
    latestByType,
    isLoading,
    error,
    refreshError: effectiveRefreshError,
    quotaWarning: effectiveQuotaWarning,
    isRefreshing,
    retryingJobId,
    hasActiveJobs,
    triggerRefresh,
    retryJob,
    reload,
  };
}
