// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import {
  apiClient,
  type ParcelSummary,
  type VraInventorySanityItem,
  type VraPrescriptionDetailResponse,
  type VraPrescriptionListResponse,
  type ZoneMapDetailResponse,
  type ZoneMapSummaryItem,
} from "@/lib/api/client";
import { FALLBACK_METHODOLOGY_DATA } from "@/components/methodology/MethodologyPublicPage";
import { VraInventorySanityCard } from "@/components/zones/VraInventorySanityCard";
import { VraPrescriptionDialog } from "@/components/zones/VraPrescriptionDialog";
import { VraPrescriptionsPanel } from "@/components/zones/VraPrescriptionsPanel";

const FARM_ID = "11111111-1111-4111-8111-111111111111";
const PARCEL_ID = "22222222-2222-4222-8222-222222222222";
const ZM_ID = "33333333-3333-4333-8333-333333333333";
const RX_ID = "55555555-5555-4555-8555-555555555555";
const Z1_ID = "44444444-4444-4444-8444-444444444441";
const Z2_ID = "44444444-4444-4444-8444-444444444442";
const ZR1_ID = "66666666-6666-4666-8666-666666666661";
const ZR2_ID = "66666666-6666-4666-8666-666666666662";

function makeParcel(): ParcelSummary {
  return {
    id: PARCEL_ID,
    farm_id: FARM_ID,
    parcel_code: "P-001",
    name: "North Block",
    boundary: {
      type: "Polygon",
      coordinates: [[[70.8, 22.3], [70.81, 22.3], [70.81, 22.31], [70.8, 22.31], [70.8, 22.3]]],
    },
    area_ha: 10.0,
    perimeter_m: 1400,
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
}

function makeReadyZoneMap(): ZoneMapSummaryItem {
  return {
    id: ZM_ID,
    farm_id: FARM_ID,
    parcel_id: PARCEL_ID,
    season_id: null,
    job_id: null,
    title: "NDMI Canopy Water Zones",
    status: "ready",
    clustering_method: "kmeans_quantile_seeded",
    method_version: "management-zones-kmeans-v1.0",
    target_zone_count: 2,
    actual_zone_count: 2,
    index_codes: ["ndmi"],
    start_date: "2026-11-01",
    end_date: "2026-12-20",
    min_scenes_required: 3,
    min_valid_pixel_fraction: 0.5,
    despeckle_passes: 2,
    min_zone_pixels: 9,
    source_scene_count: 4,
    source_scenes: [],
    effective_native_resolution_m: 20,
    output_resolution_m: 10,
    resampling_method: "bilinear",
    valid_composite_pixel_fraction: 0.95,
    is_user_edited: false,
    status_reason: null,
    assumptions: ["Contains modified Copernicus Sentinel data [2026]."],
    job_status: "succeeded",
    completed_at: "2026-12-28T10:00:00Z",
    created_at: "2026-12-28T09:58:00Z",
    updated_at: "2026-12-28T10:00:00Z",
  };
}

function makeZoneDetail(): ZoneMapDetailResponse {
  const zm = makeReadyZoneMap();
  const zones = [
    {
      id: Z1_ID,
      zone_map_id: ZM_ID,
      parcel_id: PARCEL_ID,
      farm_id: FARM_ID,
      zone_rank: 1,
      zone_code: "Z1",
      label: "Zone 1 — Low NDMI",
      color_hex: "#C96D4B",
      area_ha: 6.0,
      area_pct: 60.0,
      pixel_count: 600,
      primary_index_mean: 0.14,
      primary_index_std: 0.02,
      primary_index_p10: 0.11,
      primary_index_p90: 0.17,
      index_stats: { ndmi: { mean: 0.14, std: 0.02, p10: 0.11, p90: 0.17 } },
      is_user_edited: false,
      merged_from_codes: [],
      notes: null,
      geometry: {
        type: "MultiPolygon" as const,
        coordinates: [[[[70.8, 22.3], [70.806, 22.3], [70.806, 22.31], [70.8, 22.31], [70.8, 22.3]]]],
      },
      created_at: "2026-12-28T10:00:00Z",
      updated_at: "2026-12-28T10:00:00Z",
    },
    {
      id: Z2_ID,
      zone_map_id: ZM_ID,
      parcel_id: PARCEL_ID,
      farm_id: FARM_ID,
      zone_rank: 2,
      zone_code: "Z2",
      label: "Zone 2 — High NDMI",
      color_hex: "#155734",
      area_ha: 4.0,
      area_pct: 40.0,
      pixel_count: 400,
      primary_index_mean: 0.36,
      primary_index_std: 0.02,
      primary_index_p10: 0.33,
      primary_index_p90: 0.39,
      index_stats: { ndmi: { mean: 0.36, std: 0.02, p10: 0.33, p90: 0.39 } },
      is_user_edited: false,
      merged_from_codes: [],
      notes: null,
      geometry: {
        type: "MultiPolygon" as const,
        coordinates: [[[[70.806, 22.3], [70.81, 22.3], [70.81, 22.31], [70.806, 22.31], [70.806, 22.3]]]],
      },
      created_at: "2026-12-28T10:00:00Z",
      updated_at: "2026-12-28T10:00:00Z",
    },
  ];
  return {
    data: {
      zone_map: zm,
      zones,
      feature_collection: { type: "FeatureCollection", features: [] },
    },
    provenance: {
      data_kind: "satellite_derived",
      epistemic_badge: "ESTIMATED",
      source_name: "Copernicus Sentinel-2",
      source_identifier: ZM_ID,
      source_citation: "Contains modified Copernicus Sentinel data [2026].",
      retrieved_at: "2026-12-28T10:00:00Z",
      observed_at: "2026-12-28T10:00:00Z",
      method_name: "K-Means",
      method_version: "management-zones-kmeans-v1.0",
      spatial_resolution_m: 20,
      resampling_method: "bilinear",
      uncertainty: { metric: null, value: null, unit: null, valid_pixel_fraction: 0.95, missing_days: null, notes: null },
      assumptions: [],
      missing_inputs: [],
      advisory_boundary_note: "Planning zones only.",
    },
  };
}

function makePrescriptionDetail(status: "draft" | "ready"): VraPrescriptionDetailResponse {
  const isReady = status === "ready";
  const summary = {
    id: RX_ID,
    farm_id: FARM_ID,
    parcel_id: PARCEL_ID,
    zone_map_id: ZM_ID,
    season_id: null,
    input_item_id: null,
    title: "Urea Topdress 2026",
    product_name: "Urea 46%",
    operation_type: "fertilization" as const,
    rate_unit: "kg_ha" as const,
    rate_unit_label: "kg/ha",
    default_out_of_zone_rate: "0",
    max_allowed_rate: "250",
    total_area_ha: "10.0000",
    total_product_quantity: "1800.0000",
    total_product_unit: "kg",
    weighted_avg_rate: "180.0000",
    effective_native_resolution_m: 20,
    source_scene_count: 4,
    status,
    export_format: "both" as const,
    label_safety_acknowledged: isReady,
    approved_by_user_id: null,
    approved_at: isReady ? "2026-12-30T03:00:00Z" : null,
    job_id: null,
    job_status: isReady ? ("succeeded" as const) : null,
    shapefile_ready: isReady,
    shapefile_filename: isReady ? "urea_shp.zip" : null,
    shapefile_byte_size: isReady ? 2048 : 0,
    shapefile_sha256: isReady ? "a".repeat(64) : null,
    isoxml_ready: isReady,
    isoxml_filename: isReady ? "urea_iso.zip" : null,
    isoxml_byte_size: isReady ? 1024 : 0,
    isoxml_sha256: isReady ? "b".repeat(64) : null,
    expires_at: isReady ? "2027-01-06T03:00:00Z" : null,
    completed_at: isReady ? "2026-12-30T03:00:00Z" : null,
    error_code: null,
    error_message: null,
    notes: null,
    assigned_zone_count: 2,
    total_zone_count: 2,
    created_at: "2026-12-30T02:00:00Z",
    updated_at: "2026-12-30T03:00:00Z",
  };

  const zone_rates = [
    {
      id: ZR1_ID,
      prescription_id: RX_ID,
      management_zone_id: Z1_ID,
      zone_rank: 1,
      zone_code: "Z1",
      zone_label: "Zone 1 — Low NDMI",
      color_hex: "#C96D4B",
      area_ha: "6.0000",
      target_rate_per_ha: "200.0000",
      zone_total_quantity: "1200.0000",
      rationale: null,
      geometry: {
        type: "MultiPolygon" as const,
        coordinates: [[[[70.8, 22.3], [70.806, 22.3], [70.806, 22.31], [70.8, 22.31], [70.8, 22.3]]]],
      },
      created_at: "2026-12-30T02:00:00Z",
      updated_at: "2026-12-30T02:00:00Z",
    },
    {
      id: ZR2_ID,
      prescription_id: RX_ID,
      management_zone_id: Z2_ID,
      zone_rank: 2,
      zone_code: "Z2",
      zone_label: "Zone 2 — High NDMI",
      color_hex: "#155734",
      area_ha: "4.0000",
      target_rate_per_ha: "150.0000",
      zone_total_quantity: "600.0000",
      rationale: null,
      geometry: {
        type: "MultiPolygon" as const,
        coordinates: [[[[70.806, 22.3], [70.81, 22.3], [70.81, 22.31], [70.806, 22.31], [70.806, 22.3]]]],
      },
      created_at: "2026-12-30T02:00:00Z",
      updated_at: "2026-12-30T02:00:00Z",
    },
  ];

  return {
    data: {
      prescription: summary,
      zone_rates,
      feature_collection: {
        type: "FeatureCollection",
        features: zone_rates.map((zr) => ({
          type: "Feature" as const,
          id: zr.id,
          properties: {
            id: zr.id,
            zone_rate_id: zr.id,
            prescription_id: RX_ID,
            zone_rank: zr.zone_rank,
            zone_code: zr.zone_code,
            label: zr.zone_label,
            color_hex: zr.color_hex,
            area_ha: Number(zr.area_ha),
            target_rate_per_ha: Number(zr.target_rate_per_ha),
            rate_unit: "kg/ha",
            display_rate_label: `${zr.zone_code} · ${Number(zr.target_rate_per_ha)} kg/ha`,
          },
          geometry: zr.geometry,
        })),
      },
      inventory_check: {
        status: "sufficient",
        required_quantity: "1800.0000",
        available_quantity: "2200.0000",
        shortfall_quantity: "0.0000",
        unit: "kg",
        catalog_item_unit: "kg",
        active_lot_count: 2,
        expiring_soon_lot_count: 0,
        unpriced_lot_count: 0,
        estimated_costs_by_currency: [
          { currency_code: "USD", estimated_cost: "810.00", covered_quantity: "1800.0000", unit: "kg" },
        ],
        note: "On-hand non-expired stock covers the prescription requirement.",
      },
    },
    provenance: {
      data_kind: "satellite_derived",
      epistemic_badge: "ESTIMATED",
      source_name: "LoamGrid Human-in-the-Loop VRA Builder",
      source_identifier: `vra_prescription:${RX_ID}`,
      source_citation: "Contains modified Copernicus Sentinel data [2026].",
      retrieved_at: "2026-12-30T03:00:00Z",
      observed_at: "2026-12-30T03:00:00Z",
      method_name: "Operator-Assigned VRA Prescription",
      method_version: "vra-export-v1.0",
      spatial_resolution_m: 20,
      resampling_method: "bilinear",
      uncertainty: { metric: "source_scene_count", value: 4, unit: "scenes", valid_pixel_fraction: null, missing_days: null, notes: "20m native" },
      assumptions: ["LoamGrid never auto-prescribes rates."],
      missing_inputs: [],
      advisory_boundary_note: "Verify all rates against physical product labels.",
    },
  };
}

function wrapIntl(ui: React.ReactNode) {
  return (
    <NextIntlClientProvider locale="en" messages={enMessages}>
      {ui}
    </NextIntlClientProvider>
  );
}

describe("Phase 17 VRA Prescriptions UI, Inventory Check & Methodology Parity", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders VraInventorySanityCard shortfall and sufficient states cleanly", () => {
    const deficit: VraInventorySanityItem = {
      status: "deficit",
      required_quantity: "500.0000",
      available_quantity: "360.0000",
      shortfall_quantity: "140.0000",
      unit: "kg",
      catalog_item_unit: "kg",
      active_lot_count: 1,
      expiring_soon_lot_count: 1,
      unpriced_lot_count: 1,
      estimated_costs_by_currency: [],
      note: "Stock shortfall of 140 kg.",
    };

    const { rerender } = render(
      wrapIntl(
        <VraInventorySanityCard
          inventoryCheck={deficit}
          weightedAvgRate="180"
          rateUnitLabel="kg/ha"
        />,
      ),
    );
    expect(screen.getByTestId("vra-inventory-status-pill")).toHaveTextContent("Stock shortfall");
    expect(screen.getByText(/-140 kg/)).toBeInTheDocument();
    expect(screen.getByText(/1 lot\(s\) expiring within 14 days/)).toBeInTheDocument();
    expect(screen.getByTestId("vra-inventory-unpriced-note")).toHaveTextContent(
      /Partial estimate — 1 lot\(s\) have no unit cost recorded/i,
    );

    const sufficient: VraInventorySanityItem = {
      status: "sufficient",
      required_quantity: "500.0000",
      available_quantity: "800.0000",
      shortfall_quantity: "0.0000",
      unit: "kg",
      catalog_item_unit: "kg",
      active_lot_count: 2,
      expiring_soon_lot_count: 0,
      unpriced_lot_count: 0,
      estimated_costs_by_currency: [
        { currency_code: "USD", estimated_cost: "225.00", covered_quantity: "500.0000", unit: "kg" },
      ],
      note: "Covered by on-hand stock.",
    };

    rerender(
      wrapIntl(
        <VraInventorySanityCard
          inventoryCheck={sufficient}
          weightedAvgRate="180"
          rateUnitLabel="kg/ha"
        />,
      ),
    );
    expect(screen.getByTestId("vra-inventory-status-pill")).toHaveTextContent("Sufficient stock");
    expect(screen.getByText("300 kg")).toBeInTheDocument();
    expect(screen.getByText("USD 225.00")).toBeInTheDocument();
  });

  it("keeps every zone rate input strictly blank (never auto-prescribed) in VraPrescriptionDialog", async () => {
    vi.spyOn(apiClient, "GET").mockImplementation(async (path: string) => {
      if (path === "/api/v1/farms/{farm_id}/catalog") {
        return { data: { farm_id: FARM_ID, items: [], total: 0, limit: 200, offset: 0 } } as never;
      }
      if (path === "/api/v1/zone-maps/{zone_map_id}") {
        return { data: makeZoneDetail() } as never;
      }
      throw new Error(`Unexpected GET ${path}`);
    });

    render(
      wrapIntl(
        <VraPrescriptionDialog
          open={true}
          onOpenChange={vi.fn()}
          farmId={FARM_ID}
          parcelId={PARCEL_ID}
          readyZoneMaps={[makeReadyZoneMap()]}
          onCreated={vi.fn()}
        />,
      ),
    );

    const z1Input = (await screen.findByLabelText(/Z1 Per-zone target rates/i)) as HTMLInputElement;
    const z2Input = (await screen.findByLabelText(/Z2 Per-zone target rates/i)) as HTMLInputElement;
    expect(z1Input.value).toBe("");
    expect(z2Input.value).toBe("");
    expect(screen.getByText(/LoamGrid never auto-prescribes application rates/i)).toBeInTheDocument();
  });

  it("requires unchecked label-compliance checkbox before enabling export submit", async () => {
    const user = userEvent.setup();
    const detail = makePrescriptionDetail("draft");
    const listRes: VraPrescriptionListResponse = {
      data: { parcel_id: PARCEL_ID, items: [detail.data.prescription], total: 1, limit: 20, offset: 0 },
      provenance: detail.provenance,
    };

    vi.spyOn(apiClient, "GET").mockImplementation(async (path: string) => {
      if (path === "/api/v1/parcels/{parcel_id}/vra-prescriptions") {
        return { data: listRes } as never;
      }
      if (path === "/api/v1/vra-prescriptions/{prescription_id}") {
        return { data: detail } as never;
      }
      throw new Error(`Unexpected GET ${path}`);
    });

    render(
      wrapIntl(
        <VraPrescriptionsPanel
          parcel={makeParcel()}
          preferredUnits="metric"
          canWriteOperations={true}
          readyZoneMaps={[makeReadyZoneMap()]}
        />,
      ),
    );

    const approveBtn = await screen.findByRole("button", { name: /Approve & Export/i });
    await user.click(approveBtn);

    const checkbox = (await screen.findByRole("checkbox")) as HTMLInputElement;
    expect(checkbox.checked).toBe(false);

    const confirmBtn = screen.getByRole("button", { name: /Approve & generate files/i });
    expect(confirmBtn).toBeDisabled();

    await user.click(checkbox);
    expect(confirmBtn).toBeEnabled();
  });

  it("enforces researcher read-only permissions while allowing downloads on ready exports", async () => {
    const detail = makePrescriptionDetail("ready");
    const listRes: VraPrescriptionListResponse = {
      data: { parcel_id: PARCEL_ID, items: [detail.data.prescription], total: 1, limit: 20, offset: 0 },
      provenance: detail.provenance,
    };

    vi.spyOn(apiClient, "GET").mockImplementation(async (path: string) => {
      if (path === "/api/v1/parcels/{parcel_id}/vra-prescriptions") {
        return { data: listRes } as never;
      }
      if (path === "/api/v1/vra-prescriptions/{prescription_id}") {
        return { data: detail } as never;
      }
      throw new Error(`Unexpected GET ${path}`);
    });

    render(
      wrapIntl(
        <VraPrescriptionsPanel
          parcel={makeParcel()}
          preferredUnits="metric"
          canWriteOperations={false}
          readyZoneMaps={[makeReadyZoneMap()]}
        />,
      ),
    );

    await screen.findByTestId("vra-downloads-card");
    expect(screen.getByText(/Read-only access/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /New prescription/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Save zone rates/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve & Export/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Reopen as draft/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Clone as new draft/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /ESRI Shapefile/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /ISOXML TASKDATA/i })).toBeInTheDocument();
  });

  it("clones a locked ready prescription into a new editable draft via Clone as new draft", async () => {
    const user = userEvent.setup();
    const readyDetail = makePrescriptionDetail("ready");
    const clonedDetail = makePrescriptionDetail("draft");
    const CLONED_ID = "77777777-7777-4777-8777-777777777777";
    clonedDetail.data.prescription.id = CLONED_ID;
    clonedDetail.data.prescription.title = "Urea Topdress 2026 (Copy)";

    const initialList: VraPrescriptionListResponse = {
      data: { parcel_id: PARCEL_ID, items: [readyDetail.data.prescription], total: 1, limit: 20, offset: 0 },
      provenance: readyDetail.provenance,
    };
    const afterCloneList: VraPrescriptionListResponse = {
      data: {
        parcel_id: PARCEL_ID,
        items: [clonedDetail.data.prescription, readyDetail.data.prescription],
        total: 2,
        limit: 20,
        offset: 0,
      },
      provenance: clonedDetail.provenance,
    };

    let clonedCalled = false;
    vi.spyOn(apiClient, "GET").mockImplementation(async (path: string, opts?: unknown) => {
      if (path === "/api/v1/parcels/{parcel_id}/vra-prescriptions") {
        return { data: clonedCalled ? afterCloneList : initialList } as never;
      }
      if (path === "/api/v1/vra-prescriptions/{prescription_id}") {
        const rxId = (opts as { params?: { path?: { prescription_id?: string } } })?.params?.path
          ?.prescription_id;
        return { data: rxId === CLONED_ID ? clonedDetail : readyDetail } as never;
      }
      throw new Error(`Unexpected GET ${path}`);
    });
    const postSpy = vi.spyOn(apiClient, "POST").mockImplementation(async (path: string) => {
      if (path === "/api/v1/vra-prescriptions/{prescription_id}/clone") {
        clonedCalled = true;
        return { data: clonedDetail } as never;
      }
      throw new Error(`Unexpected POST ${path}`);
    });

    render(
      wrapIntl(
        <VraPrescriptionsPanel
          parcel={makeParcel()}
          preferredUnits="metric"
          canWriteOperations={true}
          readyZoneMaps={[makeReadyZoneMap()]}
        />,
      ),
    );

    const cloneBtn = await screen.findByRole("button", { name: /Clone as new draft/i });
    await user.click(cloneBtn);

    expect(postSpy).toHaveBeenCalledWith("/api/v1/vra-prescriptions/{prescription_id}/clone", {
      params: { path: { prescription_id: RX_ID } },
      body: {},
    });
    expect(await screen.findByText(/Cloned into a new editable draft prescription/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Save zone rates/i })).toBeInTheDocument();
  });

  it("keeps /methodology static fallback synced with vra-export-v1.0", () => {
    expect(
      FALLBACK_METHODOLOGY_DATA.formulas.some((f) => f.method_version === "vra-export-v1.0"),
    ).toBe(true);
  });
});
