// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import {
  apiClient,
  type ParcelSummary,
  type ZoneMapDetailResponse,
  type ZoneMapListResponse,
} from "@/lib/api/client";
import { MAP_LAYER_ORDER } from "@/lib/map/cartography";
import { FALLBACK_METHODOLOGY_DATA } from "@/components/methodology/MethodologyPublicPage";
import { ParcelZonesTab } from "@/components/zones/ParcelZonesTab";
import { ZoneOverlayControls } from "@/components/zones/ZoneOverlayControls";

const FARM_ID = "11111111-1111-4111-8111-111111111111";
const PARCEL_ID = "22222222-2222-4222-8222-222222222222";
const ZM_ID = "33333333-3333-4333-8333-333333333333";
const Z1_ID = "44444444-4444-4444-8444-444444444441";
const Z2_ID = "44444444-4444-4444-8444-444444444442";
const Z3_ID = "44444444-4444-4444-8444-444444444443";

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

function makeProvenance(badge: "ESTIMATED" | "INSUFFICIENT_INPUTS") {
  return {
    data_kind: "satellite_derived" as const,
    epistemic_badge: badge,
    source_name: "Copernicus Sentinel-2 L2A Multi-Date Composite",
    source_identifier: `zone_map:${ZM_ID}`,
    source_citation: "Contains modified Copernicus Sentinel data [2026].",
    retrieved_at: "2026-12-28T10:00:00Z",
    observed_at: { start: "2026-11-01T00:00:00Z", end: "2026-12-20T23:59:59Z" },
    method_name: "Multi-Date Quantile-Seeded K-Means",
    method_version: "management-zones-kmeans-v1.0",
    spatial_resolution_m: 20,
    resampling_method: "bilinear",
    uncertainty: {
      metric: "valid_composite_pixel_fraction",
      value: badge === "ESTIMATED" ? 0.95 : null,
      unit: "fraction",
      valid_pixel_fraction: badge === "ESTIMATED" ? 0.95 : null,
      missing_days: null,
      notes: "20 m native SWIR/red-edge",
    },
    assumptions: ["Contains modified Copernicus Sentinel data [2026]."],
    missing_inputs: badge === "INSUFFICIENT_INPUTS" ? ["sentinel2.ready_scenes>=3"] : [],
    advisory_boundary_note:
      "Management zones are planning indicators, NOT field measurements or prescriptions.",
  };
}

function makeReadyDetail(zoneCount: 2 | 3 = 3): ZoneMapDetailResponse {
  const summary = {
    id: ZM_ID,
    farm_id: FARM_ID,
    parcel_id: PARCEL_ID,
    season_id: null,
    job_id: null,
    title: "NDMI Canopy Water 3-Zone",
    status: "ready" as const,
    clustering_method: "kmeans_quantile_seeded" as const,
    method_version: "management-zones-kmeans-v1.0",
    target_zone_count: 3,
    actual_zone_count: zoneCount,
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
    is_user_edited: zoneCount === 2,
    status_reason: null,
    assumptions: ["Contains modified Copernicus Sentinel data [2026]."],
    job_status: "succeeded" as const,
    completed_at: "2026-12-28T10:00:00Z",
    created_at: "2026-12-28T09:58:00Z",
    updated_at: "2026-12-28T10:00:00Z",
  };

  const zones = [
    {
      id: Z1_ID,
      zone_map_id: ZM_ID,
      parcel_id: PARCEL_ID,
      farm_id: FARM_ID,
      zone_rank: 1,
      zone_code: "Z1",
      label: zoneCount === 2 ? "Combined Low-Mod" : "Zone 1 — Low NDMI",
      color_hex: "#C96D4B",
      area_ha: zoneCount === 2 ? 7.0 : 3.0,
      area_pct: zoneCount === 2 ? 70.0 : 30.0,
      pixel_count: zoneCount === 2 ? 700 : 300,
      primary_index_mean: 0.12,
      primary_index_std: 0.03,
      primary_index_p10: zoneCount === 2 ? null : 0.08,
      primary_index_p90: zoneCount === 2 ? null : 0.16,
      index_stats: {
        ndmi: {
          mean: 0.12,
          std: 0.03,
          p10: zoneCount === 2 ? null : 0.08,
          p90: zoneCount === 2 ? null : 0.16,
        },
      },
      is_user_edited: zoneCount === 2,
      merged_from_codes: zoneCount === 2 ? ["Z1", "Z2"] : [],
      notes: null,
      geometry: {
        type: "MultiPolygon" as const,
        coordinates: [[[[70.8, 22.3], [70.805, 22.3], [70.805, 22.31], [70.8, 22.31], [70.8, 22.3]]]],
      },
      created_at: "2026-12-28T10:00:00Z",
      updated_at: "2026-12-28T10:00:00Z",
    },
    ...(zoneCount === 3
      ? [
          {
            id: Z2_ID,
            zone_map_id: ZM_ID,
            parcel_id: PARCEL_ID,
            farm_id: FARM_ID,
            zone_rank: 2,
            zone_code: "Z2",
            label: "Zone 2 — Moderate NDMI",
            color_hex: "#D9A441",
            area_ha: 4.0,
            area_pct: 40.0,
            pixel_count: 400,
            primary_index_mean: 0.24,
            primary_index_std: 0.04,
            primary_index_p10: 0.19,
            primary_index_p90: 0.29,
            index_stats: { ndmi: { mean: 0.24, std: 0.04, p10: 0.19, p90: 0.29 } },
            is_user_edited: false,
            merged_from_codes: [],
            notes: null,
            geometry: {
              type: "MultiPolygon" as const,
              coordinates: [[[[70.805, 22.3], [70.808, 22.3], [70.808, 22.31], [70.805, 22.31], [70.805, 22.3]]]],
            },
            created_at: "2026-12-28T10:00:00Z",
            updated_at: "2026-12-28T10:00:00Z",
          },
        ]
      : []),
    {
      id: Z3_ID,
      zone_map_id: ZM_ID,
      parcel_id: PARCEL_ID,
      farm_id: FARM_ID,
      zone_rank: zoneCount,
      zone_code: `Z${zoneCount}`,
      label: "Zone 3 — High NDMI",
      color_hex: "#155734",
      area_ha: 3.0,
      area_pct: 30.0,
      pixel_count: 300,
      primary_index_mean: 0.38,
      primary_index_std: 0.02,
      primary_index_p10: 0.35,
      primary_index_p90: 0.41,
      index_stats: { ndmi: { mean: 0.38, std: 0.02, p10: 0.35, p90: 0.41 } },
      is_user_edited: false,
      merged_from_codes: [],
      notes: null,
      geometry: {
        type: "MultiPolygon" as const,
        coordinates: [[[[70.808, 22.3], [70.81, 22.3], [70.81, 22.31], [70.808, 22.31], [70.808, 22.3]]]],
      },
      created_at: "2026-12-28T10:00:00Z",
      updated_at: "2026-12-28T10:00:00Z",
    },
  ];

  return {
    data: {
      zone_map: summary,
      zones,
      feature_collection: {
        type: "FeatureCollection",
        features: zones.map((z) => ({
          type: "Feature" as const,
          id: z.id,
          properties: {
            id: z.id,
            zone_id: z.id,
            zone_map_id: ZM_ID,
            zone_rank: z.zone_rank,
            zone_code: z.zone_code,
            label: z.label,
            color_hex: z.color_hex,
            area_ha: z.area_ha,
            area_pct: z.area_pct,
            primary_index_mean: z.primary_index_mean,
            is_user_edited: z.is_user_edited,
          },
          geometry: z.geometry,
        })),
      },
    },
    provenance: makeProvenance("ESTIMATED"),
  };
}

function makeInsufficientListAndDetail(): {
  list: ZoneMapListResponse;
  detail: ZoneMapDetailResponse;
} {
  const summary = {
    id: ZM_ID,
    farm_id: FARM_ID,
    parcel_id: PARCEL_ID,
    season_id: null,
    job_id: null,
    title: "NDVI 3-Zone Map",
    status: "insufficient_inputs" as const,
    clustering_method: "kmeans_quantile_seeded" as const,
    method_version: "management-zones-kmeans-v1.0",
    target_zone_count: 3,
    actual_zone_count: 0,
    index_codes: ["ndvi"],
    start_date: "2026-11-01",
    end_date: "2026-12-20",
    min_scenes_required: 3,
    min_valid_pixel_fraction: 0.5,
    despeckle_passes: 2,
    min_zone_pixels: 9,
    source_scene_count: 2,
    source_scenes: [],
    effective_native_resolution_m: 10,
    output_resolution_m: 10,
    resampling_method: "native_10m",
    valid_composite_pixel_fraction: null,
    is_user_edited: false,
    status_reason:
      "Found 2 cloud-free Sentinel-2 passes with >= 50% valid pixels; at least 3 passes are required.",
    assumptions: [],
    job_status: "succeeded" as const,
    completed_at: "2026-12-28T10:00:00Z",
    created_at: "2026-12-28T09:58:00Z",
    updated_at: "2026-12-28T10:00:00Z",
  };
  return {
    list: {
      data: { parcel_id: PARCEL_ID, items: [summary], total: 1, limit: 20, offset: 0 },
      provenance: makeProvenance("INSUFFICIENT_INPUTS"),
    },
    detail: {
      data: {
        zone_map: summary,
        zones: [],
        feature_collection: { type: "FeatureCollection", features: [] },
      },
      provenance: makeProvenance("INSUFFICIENT_INPUTS"),
    },
  };
}

function renderWithIntl(ui: React.ReactElement) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      {ui}
    </NextIntlClientProvider>,
  );
}

describe("Phase 16 Management Zones UI & Contracts", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders INSUFFICIENT_INPUTS (<3 scenes) state with 1-click Satellite tab link", async () => {
    const { list, detail } = makeInsufficientListAndDetail();
    const jumpSpy = vi.fn();

    vi.spyOn(apiClient, "GET").mockImplementation(async (path) => {
      if (path === "/api/v1/parcels/{parcel_id}/zone-maps") {
        return { data: list, response: new Response(null, { status: 200 }) } as never;
      }
      if (path === "/api/v1/zone-maps/{zone_map_id}") {
        return { data: detail, response: new Response(null, { status: 200 }) } as never;
      }
      throw new Error(`Unexpected GET ${path}`);
    });

    renderWithIntl(
      <ParcelZonesTab
        parcel={makeParcel()}
        preferredUnits="metric"
        canWriteOperations
        onJumpToSatellite={jumpSpy}
      />,
    );

    const card = await screen.findByTestId("zones-insufficient-card");
    expect(card).toBeInTheDocument();
    expect(screen.getByText(/Found 2 cloud-free Sentinel-2 passes/i)).toBeInTheDocument();

    const satBtn = screen.getByRole("button", { name: /Open Satellite tab to sync passes/i });
    await userEvent.click(satBtn);
    expect(jumpSpy).toHaveBeenCalledTimes(1);
  });

  it("renders 20m native pill on NDMI zone maps and supports inline edit + 2-zone merge", async () => {
    let currentDetail = makeReadyDetail(3);
    const getSpy = vi.spyOn(apiClient, "GET").mockImplementation(async (path) => {
      if (path === "/api/v1/parcels/{parcel_id}/zone-maps") {
        return {
          data: {
            data: {
              parcel_id: PARCEL_ID,
              items: [currentDetail.data.zone_map],
              total: 1,
              limit: 20,
              offset: 0,
            },
            provenance: currentDetail.provenance,
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/zone-maps/{zone_map_id}") {
        return { data: currentDetail, response: new Response(null, { status: 200 }) } as never;
      }
      throw new Error(`Unexpected GET ${path}`);
    });

    const patchSpy = vi.spyOn(apiClient, "PATCH").mockImplementation(async () => {
      currentDetail = {
        ...currentDetail,
        data: {
          ...currentDetail.data,
          zone_map: { ...currentDetail.data.zone_map, is_user_edited: true },
          zones: currentDetail.data.zones.map((z) =>
            z.id === Z1_ID ? { ...z, label: "Sandy Ridge Low", is_user_edited: true } : z,
          ),
        },
      };
      return { data: currentDetail, response: new Response(null, { status: 200 }) } as never;
    });

    const postSpy = vi.spyOn(apiClient, "POST").mockImplementation(async () => {
      currentDetail = makeReadyDetail(2);
      return { data: currentDetail, response: new Response(null, { status: 200 }) } as never;
    });

    renderWithIntl(
      <ParcelZonesTab
        parcel={makeParcel()}
        preferredUnits="metric"
        canWriteOperations
      />,
    );

    expect(await screen.findByTestId("zone-tab-resolution-pill")).toHaveTextContent("20m native");
    expect(screen.getByTestId("zone-row-Z1")).toBeInTheDocument();
    expect(screen.getByTestId("zone-row-Z2")).toBeInTheDocument();
    expect(screen.getByTestId("zone-row-Z3")).toBeInTheDocument();

    // Also verify ZoneOverlayControls displays 20m native pill
    renderWithIntl(
      <ZoneOverlayControls
        zoneMap={currentDetail.data.zone_map}
        zones={currentDetail.data.zones}
        visible
        onToggleVisible={vi.fn()}
        opacity={0.58}
        onChangeOpacity={vi.fn()}
        highlightedZoneId={null}
        onHoverZone={vi.fn()}
        onSelectZone={vi.fn()}
      />,
    );
    expect(screen.getByTestId("zone-overlay-20m-pill")).toHaveTextContent("20m native");

    // Inline rename Z1
    await userEvent.click(screen.getByRole("button", { name: "Edit Z1" }));
    const labelInput = await screen.findByLabelText(/Zone label/i);
    await userEvent.clear(labelInput);
    await userEvent.type(labelInput, "Sandy Ridge Low");
    await userEvent.click(screen.getByRole("button", { name: "Save zone" }));

    await waitFor(() => expect(patchSpy).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("Sandy Ridge Low")).toBeInTheDocument();

    // Merge 2 zones (Z1 + Z2 -> 2 zones)
    await userEvent.click(screen.getByRole("button", { name: /Merge two zones/i }));
    await userEvent.click(await screen.findByRole("button", { name: "Merge zones" }));

    await waitFor(() => expect(postSpy).toHaveBeenCalledTimes(1));
    await waitFor(() => {
      expect(screen.queryByTestId("zone-row-Z3")).not.toBeInTheDocument();
    });
    // Merged zone omits P10-P90 honestly without NaN/null and surfaces Merged badge
    const z1Row = screen.getByTestId("zone-row-Z1");
    expect(z1Row).toHaveTextContent("Merged: Z1 + Z2");
    expect(z1Row).not.toHaveTextContent(/P10/i);
    expect(z1Row).not.toHaveTextContent(/NaN|null/i);
    expect(getSpy).toHaveBeenCalled();
  });

  it("clears map zone overlay cleanly on archive and parcel switch, and passes anti-slop HTML check", async () => {
    const readyDetail = makeReadyDetail(3);
    const parcelA = makeParcel();
    const parcelB = { ...makeParcel(), id: "22222222-2222-4222-8222-222222222299", name: "South Block" };

    vi.spyOn(apiClient, "GET").mockImplementation(async (path, opts) => {
      const pId = (opts as { params?: { path?: { parcel_id?: string } } })?.params?.path?.parcel_id;
      if (path === "/api/v1/parcels/{parcel_id}/zone-maps") {
        if (pId === parcelB.id) {
          return {
            data: {
              data: { parcel_id: parcelB.id, items: [], total: 0, limit: 20, offset: 0 },
              provenance: makeProvenance("INSUFFICIENT_INPUTS"),
            },
            response: new Response(null, { status: 200 }),
          } as never;
        }
        return {
          data: {
            data: {
              parcel_id: parcelA.id,
              items: [readyDetail.data.zone_map],
              total: 1,
              limit: 20,
              offset: 0,
            },
            provenance: readyDetail.provenance,
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return { data: readyDetail, response: new Response(null, { status: 200 }) } as never;
    });

    vi.spyOn(apiClient, "DELETE").mockResolvedValue({
      data: { archived: true, zone_map_id: ZM_ID },
      response: new Response(null, { status: 200 }),
    } as never);

    const toggleSpy = vi.fn();
    const activeLoadedSpy = vi.fn();

    const { container, rerender } = renderWithIntl(
      <ParcelZonesTab
        parcel={parcelA}
        preferredUnits="metric"
        canWriteOperations
        zoneOverlayVisible
        onToggleZoneOverlayVisible={toggleSpy}
        onActiveZoneDetailLoaded={activeLoadedSpy}
      />,
    );

    expect(await screen.findByTestId("zone-row-Z1")).toBeInTheDocument();
    const html = container.innerHTML;
    expect(html).not.toMatch(/\bdark:/);
    expect(html).not.toContain("[var(--lg-");

    // Archive clears overlay visibility and active detail immediately
    await userEvent.click(screen.getByRole("button", { name: "Archive map" }));
    await userEvent.click(await screen.findByRole("button", { name: "Archive zone map" }));
    await waitFor(() => expect(toggleSpy).toHaveBeenCalledWith(false));
    expect(activeLoadedSpy).toHaveBeenCalledWith(null);

    // Switching parcel resets to empty state cleanly
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <ParcelZonesTab
          parcel={parcelB}
          preferredUnits="metric"
          canWriteOperations
          zoneOverlayVisible={false}
          onToggleZoneOverlayVisible={toggleSpy}
          onActiveZoneDetailLoaded={activeLoadedSpy}
        />
      </NextIntlClientProvider>,
    );
    expect(await screen.findByText(/No management zone maps generated yet/i)).toBeInTheDocument();
  });

  it("enforces researcher read-only gating (no Generate, Edit, Merge, or Archive buttons)", async () => {
    const readyDetail = makeReadyDetail(3);
    vi.spyOn(apiClient, "GET").mockImplementation(async (path) => {
      if (path === "/api/v1/parcels/{parcel_id}/zone-maps") {
        return {
          data: {
            data: {
              parcel_id: PARCEL_ID,
              items: [readyDetail.data.zone_map],
              total: 1,
              limit: 20,
              offset: 0,
            },
            provenance: readyDetail.provenance,
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return { data: readyDetail, response: new Response(null, { status: 200 }) } as never;
    });

    renderWithIntl(
      <ParcelZonesTab
        parcel={makeParcel()}
        preferredUnits="metric"
        canWriteOperations={false}
      />,
    );

    expect(await screen.findByTestId("zone-row-Z1")).toBeInTheDocument();
    expect(screen.getByText(/Read-only role/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Generate zone map/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Merge two zones/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Edit Z1/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Archive map/i })).not.toBeInTheDocument();
  });

  it("keeps /methodology static fallback and MapLibre layer z-order synced with Phase 16", () => {
    const formulaIds = new Set(FALLBACK_METHODOLOGY_DATA.formulas.map((f) => f.id));
    expect(formulaIds.has("management_zones_kmeans")).toBe(true);
    const mzFormula = FALLBACK_METHODOLOGY_DATA.formulas.find(
      (f) => f.id === "management_zones_kmeans",
    );
    expect(mzFormula?.method_version).toBe("management-zones-kmeans-v1.0");

    expect(MAP_LAYER_ORDER.indexOf("management-zones-slot")).toBeGreaterThan(
      MAP_LAYER_ORDER.indexOf("basemap"),
    );
    expect(MAP_LAYER_ORDER.indexOf("management-zones-slot")).toBeLessThan(
      MAP_LAYER_ORDER.indexOf("parcel-outlines"),
    );
    expect(MAP_LAYER_ORDER.indexOf("management-zones-slot")).toBeLessThan(
      MAP_LAYER_ORDER.indexOf("farm-features"),
    );
    expect(MAP_LAYER_ORDER.indexOf("management-zones-slot")).toBeLessThan(
      MAP_LAYER_ORDER.indexOf("soil-sample-pins"),
    );
    expect(MAP_LAYER_ORDER.indexOf("management-zones-slot")).toBeLessThan(
      MAP_LAYER_ORDER.indexOf("parcel-labels"),
    );
  });
});
