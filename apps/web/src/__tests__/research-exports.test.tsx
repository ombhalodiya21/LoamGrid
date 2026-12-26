// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, renderHook, act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import {
  apiClient,
  type ParcelSummary,
  type ResearchExportResponse,
} from "@/lib/api/client";
import {
  FARM_EXPORTS_POLL_INTERVAL_MS,
  useFarmExports,
} from "@/lib/exports/use-farm-exports";
import { getFarmPermissions } from "@/lib/workspace/permissions";
import { AppLeftRail } from "@/components/workspace/AppLeftRail";
import { AuthProvider } from "@/lib/auth/auth-context";
import { FarmProvider } from "@/lib/workspace/farm-context";
import { MethodologyProvider } from "@/components/methodology/MethodologyDrawer";
import { ExportBuilderCard } from "@/components/research/ExportBuilderCard";
import { ExportHistoryTable } from "@/components/research/ExportHistoryTable";
import { ProvenanceManifestPreview } from "@/components/research/ProvenanceManifestPreview";

const FARM_ID = "11111111-1111-4111-8111-111111111111";
const PARCEL_ID = "22222222-2222-4222-8222-222222222222";
const USER_ID = "33333333-3333-4333-8333-333333333333";

const SAMPLE_PARCEL: ParcelSummary = {
  id: PARCEL_ID,
  farm_id: FARM_ID,
  parcel_code: "P-001",
  name: "North Benchmark Plot",
  boundary: {
    type: "Polygon",
    coordinates: [
      [
        [70.8, 22.3],
        [70.81, 22.3],
        [70.81, 22.31],
        [70.8, 22.31],
        [70.8, 22.3],
      ],
    ],
  },
  area_ha: 10.5,
  perimeter_m: 1320,
  perimeter_crs_epsg: 32642,
  centroid: { lon: 70.805, lat: 22.305 },
  bbox: [70.8, 22.3, 70.81, 22.31],
  label_point: { longitude: 70.805, latitude: 22.305 },
  status: "active",
  notes: null,
  active_season: null,
  previous_season: null,
  created_at: "2026-12-20T00:00:00Z",
  updated_at: "2026-12-20T00:00:00Z",
};

function makeExportItem(overrides: Partial<ResearchExportResponse> = {}): ResearchExportResponse {
  return {
    id: "44444444-4444-4444-8444-444444444444",
    farm_id: FARM_ID,
    requested_by_user_id: USER_ID,
    job_id: "55555555-5555-4555-8555-555555555555",
    job_status: "succeeded",
    job_progress_pct: 100,
    job_stage_label: "ready",
    format: "csv",
    status: "succeeded",
    title: "Winter Wheat Benchmark",
    domains: ["parcels", "soil_estimates", "soil_lab"],
    filters: {
      parcel_ids: [PARCEL_ID],
      start_date: null,
      end_date: null,
      include_farm_features: true,
      include_simulated_telemetry: false,
    },
    filename: "loamgrid-research-44444444.zip",
    mime_type: "application/zip",
    byte_size: 4096,
    sha256_checksum: "abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890",
    row_counts: { parcels: 1, soil_estimates: 48, soil_lab: 2 },
    provenance_summary: { schema_version: "1.0", method_version: "research-export-v1.0" },
    error_code: null,
    error_message: null,
    expires_at: "2027-01-01T00:00:00Z",
    completed_at: "2026-12-25T14:00:00Z",
    created_at: "2026-12-25T13:59:00Z",
    updated_at: "2026-12-25T14:00:00Z",
    ...overrides,
  };
}

function renderIntl(ui: React.ReactNode) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      <MethodologyProvider>{ui}</MethodologyProvider>
    </NextIntlClientProvider>,
  );
}

describe("Phase 15A Research Workspace & Provenance Exports", () => {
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

  it("permits researcher role via canExport, defaults synthetic opt-in unchecked, and validates date range", async () => {
    const researcherPerms = getFarmPermissions("researcher");
    expect(researcherPerms.canExport).toBe(true);

    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const user = userEvent.setup();

    renderIntl(
      <ExportBuilderCard
        farmId={FARM_ID}
        parcels={[SAMPLE_PARCEL]}
        canExport={researcherPerms.canExport}
        isSubmitting={false}
        onSubmit={onSubmit}
      />,
    );

    const syntheticToggle = screen.getByLabelText(/Include Virtual Simulator Telemetry/i);
    expect(syntheticToggle).not.toBeChecked();

    // Enter invalid date range (end < start) -> inline error blocks submission
    const startInput = screen.getByLabelText(/Start date/i);
    const endInput = screen.getByLabelText(/End date/i);
    await user.type(startInput, "2026-12-20");
    await user.type(endInput, "2026-12-10");
    expect(screen.getByText(/End date must be on or after start date/i)).toBeInTheDocument();

    const submitBtn = screen.getByRole("button", { name: /Generate provenance export/i });
    expect(submitBtn).toBeDisabled();

    // Fix date range and submit without synthetic telemetry
    await user.clear(endInput);
    await user.type(endInput, "2026-12-25");
    expect(submitBtn).toBeEnabled();
    await user.click(submitBtn);

    expect(onSubmit).toHaveBeenCalledTimes(1);
    const firstCall = onSubmit.mock.calls[0]![0];
    expect(firstCall.include_simulated_telemetry).toBe(false);
    expect(firstCall.domains).not.toContain("telemetry_simulated");

    // Opt in to synthetic telemetry and re-submit
    await user.click(syntheticToggle);
    expect(syntheticToggle).toBeChecked();
    await user.click(submitBtn);

    expect(onSubmit).toHaveBeenCalledTimes(2);
    const secondCall = onSubmit.mock.calls[1]![0];
    expect(secondCall.include_simulated_telemetry).toBe(true);
    expect(secondCall.domains).toContain("telemetry_simulated");
  });

  it("polls exports while active, pauses when tab is hidden, and stops at terminal state", async () => {
    vi.useFakeTimers();
    let callCount = 0;

    vi.spyOn(apiClient, "GET").mockImplementation(async () => {
      callCount += 1;
      const status = callCount < 3 ? "running" : "succeeded";
      const item = makeExportItem({ status, job_status: status });
      return {
        data: {
          items: [item],
          total: 1,
          limit: 50,
          offset: 0,
        },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    const { result } = renderHook(() => useFarmExports(FARM_ID));

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callCount).toBe(1);
    expect(result.current.hasActiveExports).toBe(true);

    // Advance one interval while visible -> polls once
    await act(async () => {
      vi.advanceTimersByTime(FARM_EXPORTS_POLL_INTERVAL_MS);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callCount).toBe(2);

    // Tab hidden -> polling pauses
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      vi.advanceTimersByTime(FARM_EXPORTS_POLL_INTERVAL_MS * 3);
      await Promise.resolve();
    });
    expect(callCount).toBe(2);

    // Tab visible -> resumes immediately and reaches terminal succeeded state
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
    expect(result.current.hasActiveExports).toBe(false);

    // Further timer advances do not poll once settled
    await act(async () => {
      vi.advanceTimersByTime(FARM_EXPORTS_POLL_INTERVAL_MS * 3);
      await Promise.resolve();
    });
    expect(callCount).toBe(3);
  });

  it("handles download and confirm-guarded delete in ExportHistoryTable plus ProvenanceManifestPreview", async () => {
    const item = makeExportItem();
    const onDownload = vi.fn().mockResolvedValue({
      export_id: item.id,
      filename: item.filename!,
      mime_type: item.mime_type!,
      byte_size: item.byte_size!,
      sha256_checksum: item.sha256_checksum!,
      download_url: "http://localhost:8333/loamgrid-local/export.zip?sig=1",
      expires_in_seconds: 300,
    });
    const onDelete = vi.fn().mockResolvedValue(true);
    const user = userEvent.setup();

    renderIntl(
      <div className="space-y-4">
        <ProvenanceManifestPreview />
        <ExportHistoryTable
          exports={[item]}
          isLoading={false}
          error={null}
          requestId={null}
          currentUserId={USER_ID}
          canManageFarm={false}
          canExport={true}
          downloadingId={null}
          deletingId={null}
          onRefresh={vi.fn()}
          onDownload={onDownload}
          onDelete={onDelete}
        />
      </div>,
    );

    expect(screen.getByText("Provenance Manifest Contract")).toBeInTheDocument();
    expect(screen.getByText("Winter Wheat Benchmark")).toBeInTheDocument();
    expect(screen.getByText("51")).toBeInTheDocument();
    expect(screen.getByText("abcdef123456")).toBeInTheDocument();

    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});

    await user.click(screen.getByRole("button", { name: "Download" }));
    await waitFor(() => {
      expect(onDownload).toHaveBeenCalledWith(item.id);
    });
    expect(clickSpy).toHaveBeenCalledTimes(1);
    clickSpy.mockRestore();

    await user.click(screen.getByRole("button", { name: "Delete export" }));
    expect(screen.getByText("Delete research export?")).toBeInTheDocument();

    const confirmBtn = screen.getByRole("button", { name: "Delete export" });
    await user.click(confirmBtn);
    await waitFor(() => {
      expect(onDelete).toHaveBeenCalledWith(item.id);
    });
  });

  it("surfaces a calm InlineAlert on 410 export_expired in ExportHistoryTable", async () => {
    vi.spyOn(apiClient, "GET").mockImplementation(async (path) => {
      if (path === "/api/v1/farms/{farm_id}/exports") {
        return {
          data: {
            items: [makeExportItem()],
            total: 1,
            limit: 50,
            offset: 0,
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/exports/{export_id}/download") {
        return {
          data: undefined,
          error: {
            error: {
              code: "export_expired",
              message: "This research export has expired and is no longer available for download.",
              request_id: "req-exp-410",
              details: {},
            },
          },
          response: new Response(null, { status: 410 }),
        } as never;
      }
      return { data: undefined, response: new Response(null, { status: 404 }) } as never;
    });

    const { result } = renderHook(() =>
      useFarmExports(FARM_ID, {
        downloadExpiredFallback: enMessages.exports.downloadExpiredFallback,
      }),
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    let downloadResult: unknown;
    await act(async () => {
      downloadResult = await result.current.requestDownload(
        "44444444-4444-4444-8444-444444444444",
      );
    });

    expect(downloadResult).toBeNull();
    expect(result.current.historyActionVariant).toBe("warning");
    expect(result.current.historyActionError).toContain("expired");
    expect(result.current.historyActionError).toContain("req-exp-410");

    renderIntl(
      <ExportHistoryTable
        exports={result.current.exports}
        isLoading={false}
        error={null}
        requestId={null}
        actionError={result.current.historyActionError}
        actionErrorVariant={result.current.historyActionVariant}
        currentUserId={USER_ID}
        canManageFarm={false}
        canExport={true}
        downloadingId={null}
        deletingId={null}
        onRefresh={vi.fn()}
        onDownload={vi.fn()}
        onDelete={vi.fn()}
      />,
    );

    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent(/expired/i);
    expect(alert).toHaveTextContent(/req-exp-410/);
  });

  it("renders exactly 5 concise mobile bottom-bar items with >= 44px touch target class in AppLeftRail", async () => {
    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: { items: [], total: 0, limit: 100, offset: 0 },
      response: new Response(null, { status: 200 }),
    } as never);

    renderIntl(
      <AuthProvider>
        <FarmProvider>
          <AppLeftRail />
        </FarmProvider>
      </AuthProvider>,
    );

    const mobileNav = screen.getByTestId("mobile-bottom-nav");
    const mobileLinks = within(mobileNav).getAllByRole("link");
    expect(mobileLinks).toHaveLength(5);
    expect(within(mobileNav).queryByRole("button")).toBeNull();
    expect(mobileLinks.map((el) => el.textContent?.trim())).toEqual([
      "Overview",
      "Map",
      "Operations",
      "Research",
      "Settings",
    ]);
    for (const link of mobileLinks) {
      expect(link.className).toContain("min-h-11");
    }
  });
});
