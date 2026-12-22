// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import { apiClient, type JobResponse, type ParcelSummary } from "@/lib/api/client";
import { PARCEL_JOBS_POLL_INTERVAL_MS, useParcelJobs } from "@/lib/jobs/use-parcel-jobs";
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
});
