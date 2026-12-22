// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import { apiClient, type JobResponse, type ParcelSummary } from "@/lib/api/client";
import {
  PARCEL_JOBS_BACKOFF_SCHEDULE_MS,
  PARCEL_JOBS_POLL_INTERVAL_MS,
  useParcelJobs,
} from "@/lib/jobs/use-parcel-jobs";
import { PlatformDiagnostics } from "@/components/PlatformDiagnostics";
import { MethodologyProvider } from "@/components/methodology/MethodologyDrawer";
import { FarmProviderStatusStrip } from "@/components/parcels/FarmProviderStatusStrip";
import { ParcelEnrichmentPanel } from "@/components/parcels/ParcelEnrichmentPanel";

const FARM_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const PARCEL_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";

const SAMPLE_PARCEL: ParcelSummary = {
  id: PARCEL_ID,
  farm_id: FARM_ID,
  parcel_code: "P-001",
  name: "North Block",
  boundary: {
    type: "Polygon",
    coordinates: [
      [
        [-93.626, 41.586],
        [-93.624, 41.586],
        [-93.624, 41.588],
        [-93.626, 41.588],
        [-93.626, 41.586],
      ],
    ],
  },
  area_ha: 10.0,
  perimeter_m: 1200.0,
  perimeter_crs_epsg: 32615,
  centroid: { lon: -93.625, lat: 41.587 },
  bbox: [-93.626, 41.586, -93.624, 41.588],
  label_point: { longitude: -93.625, latitude: 41.587 },
  status: "active",
  notes: null,
  active_season: null,
  previous_season: null,
  created_at: "2026-12-22T10:00:00Z",
  updated_at: "2026-12-22T10:00:00Z",
};

function makeJob(overrides: Partial<JobResponse>): JobResponse {
  return {
    id: "11111111-1111-4111-8111-111111111111",
    job_type: "enrichment.weather_sync",
    provider: "open_meteo",
    farm_id: FARM_ID,
    resource_type: "parcel",
    resource_id: PARCEL_ID,
    dedupe_key: `parcel:${PARCEL_ID}:weather_sync`,
    triggered_by_user_id: null,
    status: "queued",
    progress_pct: 0,
    stage_label: "queued",
    attempts: 0,
    max_attempts: 3,
    error_code: null,
    error_message: null,
    result: null,
    created_at: "2026-12-22T10:00:00Z",
    started_at: null,
    finished_at: null,
    available_at: "2026-12-22T10:00:00Z",
    ...overrides,
  };
}

function renderIntl(ui: React.ReactNode) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      {ui}
    </NextIntlClientProvider>,
  );
}

describe("Phase 7 Visibility-Aware Polling & Enrichment UI", () => {
  beforeEach(() => {
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "visible",
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("polls while jobs are active, pauses when hidden, and stops at terminal states", async () => {
    vi.useFakeTimers();
    let callCount = 0;

    vi.spyOn(apiClient, "GET").mockImplementation(async () => {
      callCount += 1;
      const status = callCount < 3 ? "running" : "succeeded";
      const job = makeJob({ status });
      return {
        data: {
          parcel_id: PARCEL_ID,
          latest_by_type: { "enrichment.weather_sync": job },
          items: [job],
          total: 1,
          limit: 20,
          offset: 0,
        },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    const { result } = renderHook(() => useParcelJobs(PARCEL_ID));

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callCount).toBe(1);
    expect(result.current.hasActiveJobs).toBe(true);

    // Advance one interval while visible -> polls once
    await act(async () => {
      vi.advanceTimersByTime(PARCEL_JOBS_POLL_INTERVAL_MS);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callCount).toBe(2);

    // Hide tab -> polling pauses completely
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      vi.advanceTimersByTime(PARCEL_JOBS_POLL_INTERVAL_MS * 3);
      await Promise.resolve();
    });
    expect(callCount).toBe(2);

    // Show tab -> resumes immediately and reaches terminal succeeded state
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "visible",
    });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callCount).toBe(3);
    expect(result.current.hasActiveJobs).toBe(false);

    // Terminal state stops polling
    await act(async () => {
      vi.advanceTimersByTime(PARCEL_JOBS_POLL_INTERVAL_MS * 3);
      await Promise.resolve();
    });
    expect(callCount).toBe(3);
  });

  it("renders provider_unavailable calmly with working Retry button and respects permissions", async () => {
    const user = userEvent.setup();
    const soilJob = makeJob({
      id: "22222222-2222-4222-8222-222222222222",
      job_type: "enrichment.soil_baseline",
      provider: "soilgrids",
      status: "dead_letter",
      error_code: "provider_unavailable",
      error_message: "Circuit open",
    });

    const getSpy = vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: {
        parcel_id: PARCEL_ID,
        latest_by_type: { "enrichment.soil_baseline": soilJob },
        items: [soilJob],
        total: 1,
        limit: 20,
        offset: 0,
      },
      response: new Response(null, { status: 200 }),
    } as never);

    const postSpy = vi.spyOn(apiClient, "POST").mockResolvedValue({
      data: { ...soilJob, status: "queued", error_code: null },
      response: new Response(null, { status: 200 }),
    } as never);

    const { rerender } = renderIntl(
      <ParcelEnrichmentPanel
        parcel={SAMPLE_PARCEL}
        activeYearSeason={null}
        canTriggerAnalysis
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(/Upstream provider temporarily unavailable/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /Refresh data/i })).toBeEnabled();

    const retryBtn = screen.getByRole("button", { name: /Retry/i });
    await user.click(retryBtn);

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/jobs/{job_id}/retry",
        expect.objectContaining({
          params: { path: { job_id: soilJob.id } },
        }),
      );
    });
    expect(getSpy).toHaveBeenCalled();

    // When canTriggerAnalysis is false, Refresh data is disabled and Retry is hidden
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <ParcelEnrichmentPanel
          parcel={SAMPLE_PARCEL}
          activeYearSeason={null}
          canTriggerAnalysis={false}
        />
      </NextIntlClientProvider>,
    );
    expect(screen.getByRole("button", { name: /Refresh data/i })).toBeDisabled();
    expect(screen.queryByRole("button", { name: /Retry/i })).not.toBeInTheDocument();
  });

  it("renders FarmProviderStatusStrip only when an external provider circuit is open", async () => {
    vi.spyOn(apiClient, "GET").mockResolvedValueOnce({
      data: {
        items: [
          {
            provider: "soilgrids",
            state: "open",
            consecutive_failures: 4,
            failure_threshold: 4,
            cooldown_until: "2026-12-22T10:15:00Z",
            last_success_at: null,
            last_failure_at: "2026-12-22T10:10:00Z",
            last_error_code: "http_503",
          },
        ],
        open_count: 1,
        checked_at_utc: "2026-12-22T10:10:00Z",
      },
      response: new Response(null, { status: 200 }),
    } as never);

    renderIntl(<FarmProviderStatusStrip />);

    await waitFor(() => {
      expect(screen.getByText(/External enrichment provider in cooldown/i)).toBeInTheDocument();
      expect(screen.getByText(/ISRIC SoilGrids v2\.0/i)).toBeInTheDocument();
    });
  });

  it("aborts stale parcel fetches on rapid parcel switching without overwriting newer state", async () => {
    const PARCEL_A = "aaaaaaaa-0000-4000-8000-00000000000a";
    const PARCEL_B = "bbbbbbbb-0000-4000-8000-00000000000b";
    let resolveParcelA: ((val: unknown) => void) | null = null;
    const abortedSignals: boolean[] = [];

    vi.spyOn(apiClient, "GET").mockImplementation(async (_path, init) => {
      const reqInit = init as { params?: { path?: { parcel_id?: string } }; signal?: AbortSignal };
      const pid = reqInit?.params?.path?.parcel_id;
      const sig = reqInit?.signal;
      if (sig) {
        sig.addEventListener("abort", () => abortedSignals.push(true), { once: true });
      }
      if (pid === PARCEL_A) {
        return await new Promise<unknown>((resolve) => {
          resolveParcelA = resolve;
        }) as never;
      }
      const jobB = makeJob({
        id: "bbbbbbbb-1111-4111-8111-11111111111b",
        resource_id: PARCEL_B,
        status: "succeeded",
      });
      return {
        data: {
          parcel_id: PARCEL_B,
          latest_by_type: { "enrichment.weather_sync": jobB },
          items: [jobB],
          total: 1,
          limit: 20,
          offset: 0,
        },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    const { result, rerender } = renderHook(
      ({ parcelId }: { parcelId: string }) => useParcelJobs(parcelId),
      { initialProps: { parcelId: PARCEL_A } },
    );

    // Switch rapidly to Parcel B before Parcel A resolves
    rerender({ parcelId: PARCEL_B });
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(abortedSignals.length).toBeGreaterThanOrEqual(1);
    expect(result.current.jobs[0]?.resource_id).toBe(PARCEL_B);

    // Even if Parcel A promise settles late, it MUST NOT overwrite Parcel B
    await act(async () => {
      const jobA = makeJob({
        id: "aaaaaaaa-1111-4111-8111-11111111111a",
        resource_id: PARCEL_A,
        status: "queued",
      });
      resolveParcelA?.({
        data: {
          parcel_id: PARCEL_A,
          latest_by_type: { "enrichment.weather_sync": jobA },
          items: [jobA],
          total: 1,
          limit: 20,
          offset: 0,
        },
        response: new Response(null, { status: 200 }),
      });
      await Promise.resolve();
    });

    expect(result.current.jobs[0]?.resource_id).toBe(PARCEL_B);
    expect(result.current.jobs[0]?.status).toBe("succeeded");
  });

  it("applies bounded exponential backoff (3s -> 6s -> 12s -> 30s) on network errors and resets on recovery", async () => {
    vi.useFakeTimers();
    let callCount = 0;

    vi.spyOn(apiClient, "GET").mockImplementation(async () => {
      callCount += 1;
      if (callCount === 1) {
        const job = makeJob({ status: "running" });
        return {
          data: {
            parcel_id: PARCEL_ID,
            latest_by_type: { "enrichment.weather_sync": job },
            items: [job],
            total: 1,
            limit: 20,
            offset: 0,
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (callCount <= 5) {
        throw new Error("Network offline");
      }
      const doneJob = makeJob({ status: "succeeded" });
      return {
        data: {
          parcel_id: PARCEL_ID,
          latest_by_type: { "enrichment.weather_sync": doneJob },
          items: [doneJob],
          total: 1,
          limit: 20,
          offset: 0,
        },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    const { result } = renderHook(() => useParcelJobs(PARCEL_ID));

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callCount).toBe(1);
    expect(result.current.hasActiveJobs).toBe(true);

    // 1st poll at 3000ms -> fails (#2), preserves existing active jobs, next delay = 6000ms
    await act(async () => {
      vi.advanceTimersByTime(PARCEL_JOBS_BACKOFF_SCHEDULE_MS[0]);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callCount).toBe(2);
    expect(result.current.jobs).toHaveLength(1);
    expect(result.current.error).toContain("Network offline");

    // 3000ms is NOT enough now (backoff is 6000ms)
    await act(async () => {
      vi.advanceTimersByTime(3000);
      await Promise.resolve();
    });
    expect(callCount).toBe(2);

    // Remaining 3000ms triggers call #3 -> fails, next delay = 12000ms
    await act(async () => {
      vi.advanceTimersByTime(3000);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callCount).toBe(3);

    // 12000ms triggers call #4 -> fails, next delay = 30000ms
    await act(async () => {
      vi.advanceTimersByTime(PARCEL_JOBS_BACKOFF_SCHEDULE_MS[2]);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callCount).toBe(4);

    // 30000ms triggers call #5 -> fails, capped at 30000ms
    await act(async () => {
      vi.advanceTimersByTime(PARCEL_JOBS_BACKOFF_SCHEDULE_MS[3]);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callCount).toBe(5);

    // Next 30000ms triggers call #6 -> recovers to succeeded and stops polling
    await act(async () => {
      vi.advanceTimersByTime(PARCEL_JOBS_BACKOFF_SCHEDULE_MS[3]);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callCount).toBe(6);
    expect(result.current.error).toBeNull();
    expect(result.current.hasActiveJobs).toBe(false);
  });

  it("does not request /api/v1/providers/status when unauthenticated on /status", async () => {
    const requestedUrls: string[] = [];
    vi.spyOn(apiClient, "GET").mockImplementation(async (url) => {
      requestedUrls.push(String(url));
      if (String(url) === "/api/v1/health") {
        return {
          data: {
            status: "healthy",
            version: "0.2.0",
            environment: "test",
            request_id: "req-1",
            timestamp_utc: "2026-12-22T10:00:00Z",
            database: { healthy: true, detail: "ok", postgis_version: "3.5", alembic_revision: "0005" },
            storage: { healthy: true, detail: "ok", bucket: "b", internal_endpoint: "h", public_endpoint: "p" },
            worker_queue: { queued: 0, running: 0, dead_letter: 0, detail: "ok" },
            adapters: { storage: "s3", jobs: "pg", raster: "webp", email: "smtp" },
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return {
        data: {
          version: "0.2.0",
          request_id: "req-2",
          timestamp_utc: "2026-12-22T10:00:00Z",
          formulas: [],
          attributions: [],
          advisory_boundary: "Decision support only.",
        },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    renderIntl(
      <MethodologyProvider>
        <PlatformDiagnostics />
      </MethodologyProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Sign in required for live circuit telemetry/i)).toBeInTheDocument();
    });
    expect(requestedUrls).not.toContain("/api/v1/providers/status");
  });
});
