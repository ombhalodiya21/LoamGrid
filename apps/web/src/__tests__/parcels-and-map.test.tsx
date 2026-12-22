// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import {
  apiClient,
  type CropPresetSummary,
  type FarmSummary,
  type ParcelDetailResponse,
  type ParcelSummary,
} from "@/lib/api/client";
import { AuthProvider } from "@/lib/auth/auth-context";
import { setInMemoryAccessToken } from "@/lib/auth/token-store";
import { FarmProvider } from "@/lib/workspace/farm-context";
import { formatArea, formatLength } from "@/lib/map/units";
import { MapErrorBoundary } from "@/components/map/MapErrorBoundary";
import { GeoJsonImportDialog } from "@/components/parcels/GeoJsonImportDialog";
import {
  buildParcelGeoJsonFeature,
  ParcelInspectorDrawer,
} from "@/components/parcels/ParcelInspectorDrawer";
import { SeasonFormDialog } from "@/components/parcels/SeasonFormDialog";
import { LivingMapWorkspace } from "@/components/parcels/LivingMapWorkspace";
import { QuotaUsageCard } from "@/components/workspace/QuotaUsageCard";

const mockPush = vi.fn();
const mockReplace = vi.fn();
const mockPathname = "/app/farms/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush, replace: mockReplace }),
  usePathname: () => mockPathname,
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/components/map/FarmLivingMapDynamic", () => ({
  FarmLivingMapDynamic: ({
    drawMode,
    onStartDrawParcel,
    onOpenImport,
  }: {
    drawMode: string;
    onStartDrawParcel: () => void;
    onOpenImport: () => void;
  }) => (
    <div data-testid="mock-living-map" data-draw-mode={drawMode}>
      <button type="button" onClick={onStartDrawParcel}>
        MockDrawTrigger
      </button>
      <button type="button" onClick={onOpenImport}>
        MockImportTrigger
      </button>
    </div>
  ),
}));

const FARM_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const PARCEL_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";
const USER_ID = "11111111-1111-4111-8111-111111111111";

const SAMPLE_PRESET: CropPresetSummary = {
  id: "10000000-0000-4000-8000-000000000001",
  slug: "winter_wheat",
  name: "Winter Wheat",
  color_key: "wheat",
  base_temp_c: 4.0,
  upper_temp_c: 30.0,
  kc_ini: 0.4,
  kc_mid: 1.15,
  kc_end: 0.25,
  stage_days_json: { ini: 30, dev: 140, mid: 40, late: 30 },
  source_citation:
    "FAO Irrigation and Drainage Paper No. 56 (Allen et al., 1998), Table 12; uncalibrated global baseline",
  version: "fao56-t12-v1.0.0",
  region: "global",
};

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
  notes: "Loam bench",
  active_season: {
    id: "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
    season_year: 2026,
    crop_name: "Winter Wheat",
    variety: "HD-2967",
    crop_preset_id: SAMPLE_PRESET.id,
    color_key: "wheat",
    sowing_date: "2025-10-15",
    expected_harvest_date: "2026-06-20",
    irrigation_method: "rainfed",
    status: "active",
  },
  previous_season: {
    id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
    season_year: 2025,
    crop_name: "Soybean",
    variety: null,
    crop_preset_id: null,
    color_key: "soy",
    sowing_date: "2025-05-10",
    expected_harvest_date: "2025-09-25",
    irrigation_method: "rainfed",
    status: "harvested",
  },
  created_at: "2026-12-20T04:00:00Z",
  updated_at: "2026-12-20T04:00:00Z",
};

const SAMPLE_DETAIL: ParcelDetailResponse = {
  parcel: SAMPLE_PARCEL,
  seasons: [
    {
      ...SAMPLE_PARCEL.active_season!,
      parcel_id: PARCEL_ID,
      farm_id: FARM_ID,
      crop_preset_slug: "winter_wheat",
      notes: null,
      created_at: "2026-12-20T04:00:00Z",
      updated_at: "2026-12-20T04:00:00Z",
    },
  ],
  geometry_provenance: {
    area_method: "PostGIS GEOGRAPHY geodesic",
    perimeter_crs: "EPSG:32615",
    centroid_srid: 4326,
  },
};

const SAMPLE_FARM: FarmSummary = {
  id: FARM_ID,
  name: "Valley View Coop",
  country_code: "US",
  timezone: "America/Chicago",
  default_location: { lon: -93.625, lat: 41.587 },
  owner_user_id: USER_ID,
  my_role: "admin",
  member_count: 1,
  quotas: {
    max_parcels: 25,
    max_parcel_area_ha: 2500,
    max_total_area_ha: 10000,
    max_daily_stac_jobs: 20,
    max_storage_mb: 250,
  },
  created_at: "2026-12-20T04:00:00Z",
  updated_at: "2026-12-20T04:00:00Z",
};

function renderIntl(ui: React.ReactNode) {
  return render(<NextIntlClientProvider locale="en" messages={enMessages}>{ui}</NextIntlClientProvider>);
}

describe("Phase 6 Living-Map, GeoJSON Import, Units, Permissions & Shortcuts", () => {
  beforeEach(() => {
    setInMemoryAccessToken(null);
    window.sessionStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders per-feature invalid_geometry errors cleanly in GeoJsonImportDialog", async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, "POST").mockResolvedValue({
      data: {
        created_parcel_ids: [],
        imported_count: 0,
        rejected_count: 2,
        errors: [
          {
            feature_index: 1,
            feature_name: "Bowtie Block",
            code: "invalid_geometry",
            message: "Polygon geometry is invalid: Self-intersection[0.010000 0.010000]",
          },
        ],
      },
      response: new Response(null, { status: 200 }),
    } as never);

    renderIntl(
      <GeoJsonImportDialog
        open
        onOpenChange={vi.fn()}
        farmId={FARM_ID}
        seasonYear={2026}
        onImported={vi.fn()}
      />,
    );

    const textarea = screen.getByLabelText(/Or paste GeoJSON JSON/i);
    await user.click(textarea);
    await user.paste('{"type":"FeatureCollection","features":[]}');
    await user.click(screen.getByRole("button", { name: /Validate & import/i }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Bowtie Block");
      expect(screen.getByRole("alert")).toHaveTextContent("Self-intersection");
    });
  });

  it("converts Metric ha/m to Imperial ac/ft and hides mutation buttons for researcher role", () => {
    const { rerender } = renderIntl(
      <ParcelInspectorDrawer
        parcel={SAMPLE_PARCEL}
        detail={SAMPLE_DETAIL}
        cropPresets={[SAMPLE_PRESET]}
        seasonYear={2026}
        preferredUnits="metric"
        canWriteParcels
        userRole="farmer"
        onClose={vi.fn()}
        onStartEditBoundary={vi.fn()}
        onRequestArchiveParcel={vi.fn()}
        onOpenAddSeason={vi.fn()}
        onOpenEditSeason={vi.fn()}
        onRequestArchiveSeason={vi.fn()}
      />,
    );

    expect(screen.getByText("10.00 ha")).toBeInTheDocument();
    expect(screen.getByText("1,200 m")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Edit boundary/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Archive parcel/i })).toBeInTheDocument();

    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <ParcelInspectorDrawer
          parcel={SAMPLE_PARCEL}
          detail={SAMPLE_DETAIL}
          cropPresets={[SAMPLE_PRESET]}
          seasonYear={2026}
          preferredUnits="imperial"
          canWriteParcels={false}
          userRole="researcher"
          onClose={vi.fn()}
          onStartEditBoundary={vi.fn()}
          onRequestArchiveParcel={vi.fn()}
          onOpenAddSeason={vi.fn()}
          onOpenEditSeason={vi.fn()}
          onRequestArchiveSeason={vi.fn()}
        />
      </NextIntlClientProvider>,
    );

    expect(screen.getByText("24.71 ac")).toBeInTheDocument();
    expect(screen.getByText("3,937 ft")).toBeInTheDocument();
    expect(screen.getByText(/Read-only role \(researcher\)/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Edit boundary/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Archive parcel/i })).not.toBeInTheDocument();
  });

  it("displays FAO-56 citation and Kc parameters in SeasonFormDialog", async () => {
    const user = userEvent.setup();
    renderIntl(
      <SeasonFormDialog
        open
        onOpenChange={vi.fn()}
        parcelId={PARCEL_ID}
        defaultSeasonYear={2026}
        editingSeason={null}
        cropPresets={[SAMPLE_PRESET]}
        onSaved={vi.fn()}
      />,
    );

    const presetSelect = screen.getByLabelText(/FAO-56 crop preset/i);
    await user.selectOptions(presetSelect, SAMPLE_PRESET.id);

    expect(screen.getByText(/FAO-56 Baseline Parameters/i)).toBeInTheDocument();
    expect(
      screen.getByText(/FAO Irrigation and Drainage Paper No\. 56 \(Allen et al\., 1998\)/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Kc: 0\.40 \/ 1\.15 \/ 0\.25/i)).toBeInTheDocument();
  });

  it("respects input focus guards for D/F shortcuts and triggers draw mode outside inputs", async () => {
    const user = userEvent.setup();
    document.cookie = "loamgrid_session_hint=1; Path=/";
    vi.spyOn(apiClient, "POST").mockResolvedValue({
      data: {
        access_token: "test-token",
        token_type: "bearer",
        expires_in: 900,
        user: {
          id: USER_ID,
          email: "owner@example.org",
          display_name: "Owner",
          email_verified_at: "2026-12-20T04:00:00Z",
          preferred_units: "metric",
          currency_code: "USD",
          locale: "en",
          created_at: "2026-12-20T04:00:00Z",
        },
      },
      response: new Response(null, { status: 200 }),
    } as never);

    vi.spyOn(apiClient, "GET").mockImplementation((path: string) => {
      if (path === "/api/v1/farms") {
        return Promise.resolve({
          data: { items: [SAMPLE_FARM], total: 1, limit: 100, offset: 0 },
          response: new Response(null, { status: 200 }),
        }) as never;
      }
      if (path === "/api/v1/farms/{farm_id}") {
        return Promise.resolve({
          data: SAMPLE_FARM,
          response: new Response(null, { status: 200 }),
        }) as never;
      }
      if (path === "/api/v1/farms/{farm_id}/quotas") {
        return Promise.resolve({
          data: {
            farm_id: FARM_ID,
            limits: SAMPLE_FARM.quotas,
            parcels_used: 1,
            total_area_ha_used: 10,
            daily_stac_jobs_used: 0,
            storage_mb_used: 0,
          },
          response: new Response(null, { status: 200 }),
        }) as never;
      }
      if (path === "/api/v1/farms/{farm_id}/parcels") {
        return Promise.resolve({
          data: { items: [SAMPLE_PARCEL], total: 1, limit: 100, offset: 0, season_year: 2026 },
          response: new Response(null, { status: 200 }),
        }) as never;
      }
      if (path === "/api/v1/farms/{farm_id}/features") {
        return Promise.resolve({
          data: { items: [], total: 0, limit: 100, offset: 0 },
          response: new Response(null, { status: 200 }),
        }) as never;
      }
      if (path === "/api/v1/crop-presets") {
        return Promise.resolve({
          data: { items: [SAMPLE_PRESET], total: 1 },
          response: new Response(null, { status: 200 }),
        }) as never;
      }
      return Promise.resolve({
        data: SAMPLE_DETAIL,
        response: new Response(null, { status: 200 }),
      }) as never;
    });

    render(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <AuthProvider>
          <FarmProvider>
            <LivingMapWorkspace farmId={FARM_ID} />
          </FarmProvider>
        </AuthProvider>
      </NextIntlClientProvider>,
    );

    const searchInputs = await screen.findAllByLabelText(/Search parcels/i);
    await user.click(searchInputs[0]!);
    await user.keyboard("d");
    expect(screen.getByTestId("mock-living-map")).toHaveAttribute("data-draw-mode", "idle");

    await user.keyboard("{Escape}");
    await user.keyboard("d");
    expect(screen.getByTestId("mock-living-map")).toHaveAttribute("data-draw-mode", "draw_parcel");

    await user.keyboard("{Escape}");
    expect(screen.getByTestId("mock-living-map")).toHaveAttribute("data-draw-mode", "idle");

    // Open GeoJsonImportDialog and verify D / F shortcuts are blocked while modal dialog is open
    await user.click(screen.getByRole("button", { name: "MockImportTrigger" }));
    await expect(screen.getByRole("dialog")).toBeVisible();
    await user.keyboard("d");
    expect(screen.getByTestId("mock-living-map")).toHaveAttribute("data-draw-mode", "idle");
  });

  it("formats Metric and Imperial area/length units consistently across utilities and QuotaUsageCard", () => {
    expect(formatArea(10, "metric")).toBe("10.00 ha");
    expect(formatArea(10, "imperial")).toBe("24.71 ac");
    expect(formatLength(1000, "metric")).toBe("1,000 m");
    expect(formatLength(1000, "imperial")).toBe("3,281 ft");

    renderIntl(
      <QuotaUsageCard
        preferredUnits="imperial"
        quotas={{
          farm_id: FARM_ID,
          limits: {
            max_parcels: 25,
            max_parcel_area_ha: 100,
            max_total_area_ha: 1000,
            max_daily_stac_jobs: 20,
            max_storage_mb: 250,
          },
          parcels_used: 2,
          total_area_ha_used: 10,
          daily_stac_jobs_used: 0,
          storage_mb_used: 0,
        }}
      />,
    );

    expect(screen.getByText("24.7 / 2471.1 ac")).toBeInTheDocument();
    expect(screen.getByText("247.1 ac")).toBeInTheDocument();
  });

  it("renders MapErrorBoundary daylight fallback and recovers on Reload map", async () => {
    const user = userEvent.setup();
    const consoleSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    let shouldThrow = true;

    function FlakyMap(): React.ReactNode {
      if (shouldThrow) {
        throw new Error("Simulated WebGL failure");
      }
      return <div data-testid="recovered-map">Recovered</div>;
    }

    const onReset = vi.fn(() => {
      shouldThrow = false;
    });

    renderIntl(
      <MapErrorBoundary onReset={onReset}>
        <FlakyMap />
      </MapErrorBoundary>,
    );

    expect(screen.getByTestId("map-error-boundary-fallback")).toBeInTheDocument();
    expect(screen.getByText(/Map renderer encountered an error/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Reload map/i }));
    expect(onReset).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("recovered-map")).toBeInTheDocument();
    consoleSpy.mockRestore();
  });

  it("builds valid RFC 7946 single-parcel GeoJSON Feature and triggers download", async () => {
    const user = userEvent.setup();
    const feature = buildParcelGeoJsonFeature(SAMPLE_PARCEL, 2026);
    expect(feature.type).toBe("Feature");
    expect(feature.id).toBe(PARCEL_ID);
    expect(feature.bbox).toEqual([-93.626, 41.586, -93.624, 41.588]);
    expect(feature.properties).toMatchObject({
      id: PARCEL_ID,
      parcel_code: "P-001",
      name: "North Block",
      area_ha: 10.0,
      perimeter_m: 1200.0,
      perimeter_crs_epsg: 32615,
      active_crop: "Winter Wheat",
      season_year: 2026,
    });
    expect(feature.geometry.type).toBe("Polygon");

    const createObjectUrlSpy = vi
      .spyOn(URL, "createObjectURL")
      .mockReturnValue("blob:loamgrid-test");
    const revokeObjectUrlSpy = vi
      .spyOn(URL, "revokeObjectURL")
      .mockImplementation(() => {});
    const anchorClickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});

    renderIntl(
      <ParcelInspectorDrawer
        parcel={SAMPLE_PARCEL}
        detail={SAMPLE_DETAIL}
        cropPresets={[SAMPLE_PRESET]}
        seasonYear={2026}
        preferredUnits="metric"
        canWriteParcels={false}
        userRole="researcher"
        onClose={vi.fn()}
        onStartEditBoundary={vi.fn()}
        onRequestArchiveParcel={vi.fn()}
        onOpenAddSeason={vi.fn()}
        onOpenEditSeason={vi.fn()}
        onRequestArchiveSeason={vi.fn()}
      />,
    );

    const exportBtn = screen.getByRole("button", { name: /Export GeoJSON/i });
    await user.click(exportBtn);

    expect(createObjectUrlSpy).toHaveBeenCalledTimes(1);
    const blobArg = createObjectUrlSpy.mock.calls[0]?.[0];
    expect(blobArg).toBeInstanceOf(Blob);
    expect(anchorClickSpy).toHaveBeenCalledTimes(1);
    revokeObjectUrlSpy.mockRestore();
  });
});
