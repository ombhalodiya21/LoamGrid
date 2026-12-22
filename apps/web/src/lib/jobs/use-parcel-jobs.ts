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
export const PARCEL_JOBS_BACKOFF_SCHEDULE_MS = [3000, 6000, 12000, 30000] as const;

export function getNextPollDelayMs(consecutiveErrors: number): number {
  if (consecutiveErrors <= 0) return PARCEL_JOBS_BACKOFF_SCHEDULE_MS[0];
  const idx = Math.min(consecutiveErrors, PARCEL_JOBS_BACKOFF_SCHEDULE_MS.length - 1);
  return PARCEL_JOBS_BACKOFF_SCHEDULE_MS[idx] ?? 30000;
}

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

type FetchOutcome =
  | {
      ok: true;
      parcelId: string;
      jobs: JobResponse[];
      latestByType: Record<string, JobResponse>;
    }
  | {
      ok: false;
      parcelId: string;
      error: string | null;
    };

function isJobActive(job: JobResponse): boolean {
  return job.status === "queued" || job.status === "running";
}

async function fetchParcelJobsOutcome(
  parcelId: string,
  loadErrorFallback: string,
  signal?: AbortSignal,
): Promise<FetchOutcome | null> {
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
        ok: true,
        parcelId,
        jobs: res.data.items,
        latestByType: res.data.latest_by_type ?? {},
      };
    }
    return {
      ok: false,
      parcelId,
      error: res.error ? extractErrorMessage(res.error, loadErrorFallback) : loadErrorFallback,
    };
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") return null;
    if (signal?.aborted) return null;
    return {
      ok: false,
      parcelId,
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
  const [errorState, setErrorState] = React.useState<{ parcelId: string | null; count: number }>({
    parcelId: null,
    count: 0,
  });
  const consecutiveErrors = errorState.parcelId === parcelId ? errorState.count : 0;
  const [pollEpoch, setPollEpoch] = React.useState<number>(0);
  const [mutationParcelId, setMutationParcelId] = React.useState<string | null>(null);
  const [refreshError, setRefreshError] = React.useState<string | null>(null);
  const [quotaWarning, setQuotaWarning] = React.useState<boolean>(false);
  const [isRefreshing, setIsRefreshing] = React.useState<boolean>(false);
  const [retryingJobId, setRetryingJobId] = React.useState<string | null>(null);

  const mountedRef = React.useRef(true);
  const activeParcelRef = React.useRef<string | null>(parcelId);
  const reloadControllerRef = React.useRef<AbortController | null>(null);
  const requestSeqRef = React.useRef<number>(0);

  React.useEffect(() => {
    mountedRef.current = true;
    activeParcelRef.current = parcelId;
    return () => {
      mountedRef.current = false;
      reloadControllerRef.current?.abort();
      reloadControllerRef.current = null;
    };
  }, [parcelId]);

  const applyOutcome = React.useCallback(
    (outcome: FetchOutcome | null, seq: number) => {
      if (!outcome || !mountedRef.current || activeParcelRef.current !== outcome.parcelId) {
        return;
      }
      if (seq < requestSeqRef.current) {
        return;
      }

      if (outcome.ok) {
        setErrorState({ parcelId: outcome.parcelId, count: 0 });
        setSnapshot({
          parcelId: outcome.parcelId,
          jobs: outcome.jobs,
          latestByType: outcome.latestByType,
          error: null,
        });
      } else {
        setErrorState((prev) => ({
          parcelId: outcome.parcelId,
          count: prev.parcelId === outcome.parcelId ? prev.count + 1 : 1,
        }));
        setSnapshot((prev) => {
          if (prev.parcelId === outcome.parcelId) {
            return {
              ...prev,
              error: outcome.error,
            };
          }
          return {
            parcelId: outcome.parcelId,
            jobs: [],
            latestByType: {},
            error: outcome.error,
          };
        });
      }
      setPollEpoch((prev) => prev + 1);
    },
    [],
  );

  React.useEffect(() => {
    if (!parcelId) return;
    const controller = new AbortController();
    const seq = ++requestSeqRef.current;
    void fetchParcelJobsOutcome(parcelId, loadErrorFallback, controller.signal).then(
      (outcome) => applyOutcome(outcome, seq),
    );
    return () => {
      controller.abort();
    };
  }, [parcelId, loadErrorFallback, applyOutcome]);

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
      void fetchParcelJobsOutcome(parcelId, loadErrorFallback, controller.signal).then(
        (outcome) => applyOutcome(outcome, seq),
      );
    };

    const scheduleNext = () => {
      clearScheduled();
      if (cancelled) return;
      if (typeof document !== "undefined" && document.visibilityState !== "visible") {
        return;
      }
      const delayMs = getNextPollDelayMs(consecutiveErrors);
      timerId = setTimeout(runPoll, delayMs);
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
  }, [parcelId, hasActiveJobs, consecutiveErrors, pollEpoch, loadErrorFallback, applyOutcome]);

  const reload = React.useCallback(async () => {
    if (!parcelId) return;
    reloadControllerRef.current?.abort();
    const controller = new AbortController();
    reloadControllerRef.current = controller;
    setErrorState({ parcelId, count: 0 });
    const seq = ++requestSeqRef.current;
    const outcome = await fetchParcelJobsOutcome(parcelId, loadErrorFallback, controller.signal);
    applyOutcome(outcome, seq);
  }, [parcelId, loadErrorFallback, applyOutcome]);

  const triggerRefresh = React.useCallback(
    async (providers?: EnrichmentProvider[], forceRefresh = false) => {
      if (!parcelId) return;
      setIsRefreshing(true);
      setMutationParcelId(parcelId);
      setRefreshError(null);
      setErrorState({ parcelId, count: 0 });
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
      setErrorState({ parcelId, count: 0 });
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
