// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import "fake-indexeddb/auto";
import * as React from "react";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import {
  apiClient,
  type FieldEventItem,
  type ParcelSummary,
} from "@/lib/api/client";
import {
  clearUserOfflineData,
  listPendingOps,
  listSyncConflicts,
} from "@/lib/pwa/offline-db";
import { useOfflineScouting } from "@/lib/pwa/use-offline-scouting";
import { GpsAccuracyBadge } from "@/components/scouting/GpsAccuracyBadge";
import { QuickScoutingForm } from "@/components/scouting/QuickScoutingForm";
import { SyncConflictDialog } from "@/components/scouting/SyncConflictDialog";

const USER_A = "11111111-1111-4111-8111-111111111111";
const USER_B = "22222222-2222-4222-8222-222222222222";
const FARM_ID = "33333333-3333-4333-8333-333333333333";
const PARCEL_ID = "44444444-4444-4444-8444-444444444444";

const SAMPLE_PARCEL: ParcelSummary = {
  id: PARCEL_ID,
  farm_id: FARM_ID,
  parcel_code: "P-001",
  name: "South Benchmark Block",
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
  area_ha: 12.4,
  perimeter_m: 1410,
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

function makeServerEvent(overrides: Partial<FieldEventItem> = {}): FieldEventItem {
  return {
    id: "55555555-5555-4555-8555-555555555555",
    farm_id: FARM_ID,
    parcel_id: PARCEL_ID,
    season_id: null,
    client_event_id: "66666666-6666-4666-8666-666666666666",
    version: 1,
    category: "scouting",
    severity: "moderate",
    title: "Rust spots on south edge",
    notes: "Needs follow-up check",
    tags: ["rust"],
    longitude: 70.805,
    latitude: 22.305,
    within_parcel_boundary: true,
    gps_accuracy_m: 7,
    location_source: "gps_live",
    observed_at: "2026-12-25T10:00:00Z",
    synced_at: "2026-12-25T10:00:01Z",
    created_by_user_id: USER_A,
    updated_by_user_id: USER_A,
    attachments: [],
    created_at: "2026-12-25T10:00:01Z",
    updated_at: "2026-12-25T10:00:01Z",
    ...overrides,
  };
}

function setNavigatorOnline(value: boolean) {
  Object.defineProperty(window.navigator, "onLine", {
    configurable: true,
    get: () => value,
  });
}

function renderIntl(ui: React.ReactNode) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      {ui}
    </NextIntlClientProvider>,
  );
}

describe("Phase 12 Offline-First Scouting PWA", () => {
  beforeEach(async () => {
    await clearUserOfflineData();
    setNavigatorOnline(true);
  });

  afterEach(async () => {
    vi.restoreAllMocks();
    await clearUserOfflineData();
    setNavigatorOnline(true);
  });

  it("queues event + photo offline in IndexedDB and syncs cleanly on reconnect", async () => {
    setNavigatorOnline(false);

    const getSpy = vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: {
        data: { parcel_id: PARCEL_ID, items: [], total: 0, limit: 100, offset: 0 },
        provenance: {} as never,
      },
      response: new Response(null, { status: 200 }),
    } as never);

    const { result } = renderHook(() =>
      useOfflineScouting({
        userId: USER_A,
        farmId: FARM_ID,
        parcelId: PARCEL_ID,
      }),
    );

    await waitFor(() => expect(result.current.isOnline).toBe(false));

    const photoBytes = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10]);
    const photoFile = new File([photoBytes], "field_leaf.jpg", { type: "image/jpeg" });

    let createdClientId: string | null = null;
    await act(async () => {
      createdClientId = await result.current.createEventOfflineFirst(
        {
          parcelId: PARCEL_ID,
          farmId: FARM_ID,
          category: "pest_disease",
          severity: "high",
          title: "Offline rust observation",
          notes: "Captured in airplane mode",
          tags: ["rust"],
          longitude: 70.805,
          latitude: 22.305,
          gps_accuracy_m: 8,
          location_source: "gps_live",
          observed_at: "2026-12-25T11:00:00Z",
        },
        [photoFile],
      );
    });

    expect(createdClientId).toBeTruthy();
    expect(result.current.pendingCount).toBe(1);
    expect(result.current.mergedEvents[0]?.kind).toBe("pending_create");
    expect((await listPendingOps(USER_A, PARCEL_ID)).length).toBe(1);

    const serverEvent = makeServerEvent({
      client_event_id: createdClientId!,
      title: "Offline rust observation",
    });

    const postSpy = vi.spyOn(apiClient, "POST").mockImplementation(async (path: string) => {
      if (path.includes("/field-events") && !path.includes("/attachments/")) {
        return {
          data: {
            data: { event: serverEvent, idempotent_replay: false },
            provenance: {} as never,
          },
          response: new Response(null, { status: 201 }),
        } as never;
      }
      if (path.includes("/attachments/presign")) {
        return {
          data: {
            attachment_id: "77777777-7777-4777-8777-777777777777",
            field_event_id: serverEvent.id,
            status: "pending_upload",
            upload_url: "http://localhost:8333/loamgrid/staging/photo.jpg",
            upload_method: "PUT",
            required_headers: { "Content-Type": "image/jpeg" },
            expires_in_seconds: 300,
            idempotent_replay: false,
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return {
        data: {
          id: "77777777-7777-4777-8777-777777777777",
          field_event_id: serverEvent.id,
          status: "processing_exif",
          original_filename: "field_leaf.jpg",
          declared_mime_type: "image/jpeg",
          byte_size: photoFile.size,
          exif_stripped: false,
          created_at: "2026-12-25T11:01:00Z",
          updated_at: "2026-12-25T11:01:00Z",
        },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(null, { status: 200 }));

    getSpy.mockResolvedValue({
      data: {
        data: { parcel_id: PARCEL_ID, items: [serverEvent], total: 1, limit: 100, offset: 0 },
        provenance: {} as never,
      },
      response: new Response(null, { status: 200 }),
    } as never);

    setNavigatorOnline(true);
    await act(async () => {
      window.dispatchEvent(new Event("online"));
    });

    await waitFor(() => expect(result.current.pendingCount).toBe(0));
    expect(postSpy).toHaveBeenCalledTimes(3);
    expect(fetchSpy).toHaveBeenCalledWith(
      "http://localhost:8333/loamgrid/staging/photo.jpg",
      expect.objectContaining({ method: "PUT" }),
    );
    expect(await listPendingOps(USER_A, PARCEL_ID)).toHaveLength(0);
    expect(result.current.mergedEvents[0]?.kind).toBe("synced");
  });

  it("handles 409 sync_conflict cleanly and resolves via both Keep my edit and Keep server version", async () => {
    const serverV2 = makeServerEvent({
      version: 2,
      title: "Server agronomist update",
      severity: "high",
    });

    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: {
        data: { parcel_id: PARCEL_ID, items: [serverV2], total: 1, limit: 100, offset: 0 },
        provenance: {} as never,
      },
      response: new Response(null, { status: 200 }),
    } as never);

    const patchSpy = vi.spyOn(apiClient, "PATCH").mockResolvedValueOnce({
      error: {
        error: {
          code: "sync_conflict",
          message: "Version mismatch",
          request_id: "req-conflict-1",
          details: {
            code: "sync_conflict",
            server_version: 2,
            server_record: serverV2,
          },
        },
      },
      response: new Response(null, { status: 409 }),
    } as never);

    const { result } = renderHook(() =>
      useOfflineScouting({
        userId: USER_A,
        farmId: FARM_ID,
        parcelId: PARCEL_ID,
      }),
    );

    await waitFor(() => expect(result.current.isLoading).toBe(false));

    await act(async () => {
      await result.current.updateEventOfflineFirst(serverV2.id, 1, {
        title: "My offline edit",
      });
    });

    await waitFor(() => expect(result.current.conflictCount).toBe(1));
    expect(result.current.pendingCount).toBe(0);
    const conflict = result.current.conflicts[0]!;

    // Render SyncConflictDialog and resolve with "Keep my edit"
    const onResolveMock = vi.fn(async (id: string, choice: "keep_mine" | "keep_server") => {
      await result.current.resolveConflict(id, choice);
    });
    patchSpy.mockResolvedValueOnce({
      data: {
        data: { ...serverV2, version: 3, title: "My offline edit" },
        provenance: {} as never,
      },
      response: new Response(null, { status: 200 }),
    } as never);

    const { rerender } = renderIntl(
      <SyncConflictDialog
        open
        onOpenChange={() => {}}
        conflict={conflict}
        onResolve={onResolveMock}
      />,
    );

    expect(screen.getByText("Sync Conflict Detected")).toBeInTheDocument();
    expect(screen.getByText("My offline edit")).toBeInTheDocument();
    expect(screen.getByText("Server agronomist update")).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Keep my edit" }));
    await waitFor(() => expect(result.current.conflictCount).toBe(0));
    expect(patchSpy).toHaveBeenLastCalledWith(
      "/api/v1/field-events/{event_id}",
      expect.objectContaining({
        body: expect.objectContaining({ expected_version: 2, title: "My offline edit" }),
      }),
    );

    // Also verify "Keep server version" discards local patch cleanly
    patchSpy.mockResolvedValueOnce({
      error: {
        error: {
          code: "sync_conflict",
          message: "Version mismatch",
          request_id: "req-conflict-2",
          details: {
            code: "sync_conflict",
            server_version: 3,
            server_record: { ...serverV2, version: 3 },
          },
        },
      },
      response: new Response(null, { status: 409 }),
    } as never);

    await act(async () => {
      await result.current.updateEventOfflineFirst(serverV2.id, 2, {
        title: "Another stale edit",
      });
    });
    await waitFor(() => expect(result.current.conflictCount).toBe(1));
    const conflict2 = result.current.conflicts[0]!;
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <SyncConflictDialog
          open
          onOpenChange={() => {}}
          conflict={conflict2}
          onResolve={onResolveMock}
        />
      </NextIntlClientProvider>,
    );
    await user.click(screen.getByRole("button", { name: "Keep server version" }));
    await waitFor(() => expect(result.current.conflictCount).toBe(0));
    expect(await listSyncConflicts(USER_A, PARCEL_ID)).toHaveLength(0);
  });

  it("partitions IndexedDB by userId and wipes queued observations on clearUserOfflineData", async () => {
    setNavigatorOnline(false);

    const { result: hookA } = renderHook(() =>
      useOfflineScouting({ userId: USER_A, farmId: FARM_ID, parcelId: PARCEL_ID }),
    );
    await act(async () => {
      await hookA.current.createEventOfflineFirst(
        {
          parcelId: PARCEL_ID,
          farmId: FARM_ID,
          category: "scouting",
          severity: "info",
          title: "User A private field note",
          longitude: 70.805,
          latitude: 22.305,
          location_source: "gps_live",
          observed_at: "2026-12-25T12:00:00Z",
        },
        [],
      );
    });

    expect((await listPendingOps(USER_A)).length).toBe(1);
    expect((await listPendingOps(USER_B)).length).toBe(0);

    await clearUserOfflineData(USER_A);
    expect((await listPendingOps(USER_A)).length).toBe(0);
  });

  it("renders all 4 GpsAccuracyBadge tiers and gates researcher role to read-only", () => {
    renderIntl(
      <div>
        <GpsAccuracyBadge accuracyM={7} locationSource="gps_live" />
        <GpsAccuracyBadge accuracyM={21} locationSource="gps_live" />
        <GpsAccuracyBadge accuracyM={52} locationSource="gps_live" />
        <GpsAccuracyBadge accuracyM={null} locationSource="map_pin" />
        <QuickScoutingForm
          parcel={SAMPLE_PARCEL}
          canWriteOperations={false}
          userRole="researcher"
          onSubmit={async () => {}}
        />
      </div>,
    );

    expect(screen.getByText("±7 m · High GPS")).toBeInTheDocument();
    expect(screen.getByText("±21 m · Moderate GPS")).toBeInTheDocument();
    expect(screen.getByText("±52 m · Low GPS — verify pin")).toBeInTheDocument();
    expect(screen.getByText("Manual pin")).toBeInTheDocument();
    expect(
      screen.getByText(/Read-only role \(researcher\)/i),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save field note" })).not.toBeInTheDocument();
  });
});
