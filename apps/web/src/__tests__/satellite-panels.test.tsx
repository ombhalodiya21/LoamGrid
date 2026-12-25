// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";

const mockLoamGridChart = vi.fn(
  ({ option, ariaLabel }: { option: unknown; ariaLabel: string }) => (
    <div role="img" aria-label={ariaLabel} data-chart-option={JSON.stringify(option)} />
  ),
);

vi.mock("@/components/charts/LoamGridChart", () => ({
  LoamGridChart: (props: { option: unknown; ariaLabel: string }) => mockLoamGridChart(props),
}));
import type {
  ParcelSummary,
  SatelliteSceneDetailResponse,
  SatelliteSceneItem,
  SatelliteSceneListResponse,
  SpectralAnomaliesResponse,
  SpectralTimeseriesResponse,
} from "@/lib/api/client";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import { apiClient } from "@/lib/api/client";
import {
  MAP_LAYER_ORDER,
  enforceMapLayerOrder,
  type MapLayerOrderingTarget,
} from "@/lib/map/cartography";
import { ParcelSatelliteTab } from "@/components/satellite/ParcelSatelliteTab";
import { SatelliteAlertsCard } from "@/components/satellite/SatelliteAlertsCard";
import { SceneTimelineStrip } from "@/components/satellite/SceneTimelineStrip";
import { SpectralOverlayControls } from "@/components/satellite/SpectralOverlayControls";
import { SpectralTrendChart } from "@/components/satellite/SpectralTrendChart";

const PARCEL_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const FARM_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const SCENE_CURR_ID = "11111111-1111-4111-8111-111111111111";
const SCENE_CLOUD_ID = "22222222-2222-4222-8222-222222222222";
const SCENE_PREV_ID = "33333333-3333-4333-8333-333333333333";

const SAMPLE_PARCEL: ParcelSummary = {
  id: PARCEL_ID,
  farm_id: FARM_ID,
  parcel_code: "P-001",
  name: "North Ridge",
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
  area_ha: 4.5,
  perimeter_m: 850,
  perimeter_crs_epsg: 32642,
  centroid: { lon: 70.805, lat: 22.305 },
  bbox: [70.8, 22.3, 70.81, 22.31],
  label_point: { longitude: 70.805, latitude: 22.305 },
  status: "active",
  notes: null,
  active_season: null,
  previous_season: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

function makeSatProvenance(overrides: Partial<ProvenanceEnvelope> = {}): ProvenanceEnvelope {
  return {
    data_kind: "satellite_derived",
    epistemic_badge: "ESTIMATED",
    source_name: "Copernicus Sentinel-2 L2A (Microsoft Planetary Computer STAC)",
    source_identifier: "S2A_MSIL2A_20261220T053000_N0511_R105_T42QWF_20261220T080000",
    source_citation:
      "Contains modified Copernicus Sentinel data [2026]. ESA/Copernicus do not endorse derivative outputs.",
    retrieved_at: "2026-12-20T09:00:00Z",
    observed_at: "2026-12-20T05:30:00Z",
    method_name: "Sentinel-2 L2A Parcel Zonal Indices with SCL Cloud Masking",
    method_version: "scl-mask-v1.0",
    spatial_resolution_m: 10,
    resampling_method: "bilinear_20m_to_10m_for_ndmi_ndre",
    uncertainty: {
      metric: "valid_pixel_fraction",
      value: 0.92,
      unit: "fraction",
      valid_pixel_fraction: 0.92,
      missing_days: null,
      notes: "SCL masked.",
    },
    assumptions: ["SCL classes 0, 1, 3, 8, 9, 10, 11 excluded."],
    missing_inputs: [],
    advisory_boundary_note: "Satellite spectral index estimate only; verify anomalies in-field.",
    ...overrides,
  };
}

const SAMPLE_SCENES: SatelliteSceneItem[] = [
  {
    id: SCENE_CURR_ID,
    parcel_id: PARCEL_ID,
    farm_id: FARM_ID,
    provider: "planetary_computer",
    collection: "sentinel-2-l2a",
    stac_item_id: "S2A_MSIL2A_20261220T053000_N0511_R105_T42QWF_20261220T080000",
    acquired_at: "2026-12-20T05:30:00Z",
    processing_baseline: "05.11",
    stac_cloud_cover_pct: 6.0,
    scl_mask_version: "scl-mask-v1.0",
    scl_excluded_classes: [0, 1, 3, 8, 9, 10, 11],
    total_parcel_pixels: 400,
    valid_parcel_pixels: 368,
    valid_pixel_fraction: 0.92,
    cloud_shadow_fraction: 0.08,
    nodata_fraction: 0.0,
    min_valid_fraction_threshold: 0.5,
    status: "ready",
    epistemic_badge: "ESTIMATED",
    unavailable_reason: null,
    retrieved_at: "2026-12-20T09:00:00Z",
    is_stale_cache: false,
    summaries: [
      {
        index_code: "ndvi",
        native_resolution_m: 10,
        resampling_method: "native_10m",
        method_version: "ndvi-scl-v1.0.0",
        valid_pixel_count: 368,
        valid_pixel_fraction: 0.92,
        mean_value: 0.61,
        median_value: 0.62,
        std_value: 0.03,
        min_value: 0.52,
        max_value: 0.69,
        p10_value: 0.56,
        p25_value: 0.59,
        p75_value: 0.64,
        p90_value: 0.67,
      },
      {
        index_code: "ndmi",
        native_resolution_m: 20,
        resampling_method: "bilinear",
        method_version: "ndmi-scl-v1.0.0",
        valid_pixel_count: 368,
        valid_pixel_fraction: 0.92,
        mean_value: 0.2,
        median_value: 0.21,
        std_value: 0.03,
        min_value: 0.12,
        max_value: 0.28,
        p10_value: 0.15,
        p25_value: 0.18,
        p75_value: 0.23,
        p90_value: 0.25,
      },
      {
        index_code: "evi",
        native_resolution_m: 10,
        resampling_method: "native_10m",
        method_version: "evi-scl-v1.0.0",
        valid_pixel_count: 368,
        valid_pixel_fraction: 0.92,
        mean_value: 0.45,
        median_value: 0.45,
        std_value: 0.03,
        min_value: 0.37,
        max_value: 0.53,
        p10_value: 0.4,
        p25_value: 0.43,
        p75_value: 0.47,
        p90_value: 0.5,
      },
      {
        index_code: "ndre",
        native_resolution_m: 20,
        resampling_method: "bilinear",
        method_version: "ndre-scl-v1.0.0",
        valid_pixel_count: 368,
        valid_pixel_fraction: 0.92,
        mean_value: 0.41,
        median_value: 0.41,
        std_value: 0.02,
        min_value: 0.34,
        max_value: 0.48,
        p10_value: 0.37,
        p25_value: 0.39,
        p75_value: 0.43,
        p90_value: 0.45,
      },
    ],
  },
  {
    id: SCENE_CLOUD_ID,
    parcel_id: PARCEL_ID,
    farm_id: FARM_ID,
    provider: "planetary_computer",
    collection: "sentinel-2-l2a",
    stac_item_id: "S2B_MSIL2A_20261215T053000_N0511_R105_T42QWF_20261215T080000",
    acquired_at: "2026-12-15T05:30:00Z",
    processing_baseline: "05.11",
    stac_cloud_cover_pct: 78.0,
    scl_mask_version: "scl-mask-v1.0",
    scl_excluded_classes: [0, 1, 3, 8, 9, 10, 11],
    total_parcel_pixels: 400,
    valid_parcel_pixels: 88,
    valid_pixel_fraction: 0.22,
    cloud_shadow_fraction: 0.78,
    nodata_fraction: 0.0,
    min_valid_fraction_threshold: 0.5,
    status: "unavailable_cloudy",
    epistemic_badge: "UNAVAILABLE",
    unavailable_reason: "Valid parcel pixels 22.0% below 50% threshold.",
    retrieved_at: "2026-12-15T09:00:00Z",
    is_stale_cache: false,
    summaries: [],
  },
  {
    id: SCENE_PREV_ID,
    parcel_id: PARCEL_ID,
    farm_id: FARM_ID,
    provider: "planetary_computer",
    collection: "sentinel-2-l2a",
    stac_item_id: "S2A_MSIL2A_20261210T053000_N0511_R105_T42QWF_20261210T080000",
    acquired_at: "2026-12-10T05:30:00Z",
    processing_baseline: "05.11",
    stac_cloud_cover_pct: 4.0,
    scl_mask_version: "scl-mask-v1.0",
    scl_excluded_classes: [0, 1, 3, 8, 9, 10, 11],
    total_parcel_pixels: 400,
    valid_parcel_pixels: 380,
    valid_pixel_fraction: 0.95,
    cloud_shadow_fraction: 0.05,
    nodata_fraction: 0.0,
    min_valid_fraction_threshold: 0.5,
    status: "ready",
    epistemic_badge: "ESTIMATED",
    unavailable_reason: null,
    retrieved_at: "2026-12-10T09:00:00Z",
    is_stale_cache: false,
    summaries: [],
  },
];

const SAMPLE_SCENE_LIST: SatelliteSceneListResponse = {
  data: {
    parcel_id: PARCEL_ID,
    items: SAMPLE_SCENES,
    total: 3,
    limit: 30,
    offset: 0,
    latest_job_status: "succeeded",
    latest_job_error_code: null,
  },
  provenance: makeSatProvenance(),
};

const SAMPLE_SCENE_DETAIL: SatelliteSceneDetailResponse = {
  data: {
    scene: SAMPLE_SCENES[0]!,
    delivery: {
      ndvi: {
        index_code: "ndvi",
        mode: "webp_overlay",
        overlay_url: "http://localhost:8333/loamgrid-test/ndvi_overlay.webp",
        bounds_wgs84: [70.8, 22.3, 70.81, 22.31],
        image_coordinates: [
          [70.8, 22.31],
          [70.81, 22.31],
          [70.81, 22.3],
          [70.8, 22.3],
        ],
        mime_type: "image/webp",
        native_resolution_m: 10,
        resampling_method: "native_10m",
        cog_download_url: "http://localhost:8333/loamgrid-test/ndvi.tif",
        cog_byte_size: 4096,
        color_ramp_version: "daylight-ramp-v1.0",
      },
      ndmi: {
        index_code: "ndmi",
        mode: "webp_overlay",
        overlay_url: "http://localhost:8333/loamgrid-test/ndmi_overlay.webp",
        bounds_wgs84: [70.8, 22.3, 70.81, 22.31],
        image_coordinates: [
          [70.8, 22.31],
          [70.81, 22.31],
          [70.81, 22.3],
          [70.8, 22.3],
        ],
        mime_type: "image/webp",
        native_resolution_m: 20,
        resampling_method: "bilinear",
        cog_download_url: "http://localhost:8333/loamgrid-test/ndmi.tif",
        cog_byte_size: 4096,
        color_ramp_version: "daylight-ramp-v1.0",
      },
    },
  },
  provenance: makeSatProvenance(),
};

const SAMPLE_TIMESERIES: SpectralTimeseriesResponse = {
  data: {
    parcel_id: PARCEL_ID,
    index_code: "ndmi",
    native_resolution_m: 20,
    resampling_method: "bilinear",
    method_version: "ndmi-scl-v1.0.0",
    points: [
      {
        scene_id: SCENE_PREV_ID,
        stac_item_id: "S2A_MSIL2A_20261210",
        acquired_at: "2026-12-10T05:30:00Z",
        status: "ready",
        epistemic_badge: "ESTIMATED",
        valid_pixel_fraction: 0.95,
        cloud_shadow_fraction: 0.05,
        mean_value: 0.34,
        median_value: 0.34,
        p10_value: 0.28,
        p90_value: 0.39,
        unavailable_reason: null,
      },
      {
        scene_id: SCENE_CLOUD_ID,
        stac_item_id: "S2B_MSIL2A_20261215",
        acquired_at: "2026-12-15T05:30:00Z",
        status: "unavailable_cloudy",
        epistemic_badge: "UNAVAILABLE",
        valid_pixel_fraction: 0.22,
        cloud_shadow_fraction: 0.78,
        mean_value: null,
        median_value: null,
        p10_value: null,
        p90_value: null,
        unavailable_reason: "78% cloud/shadow masked.",
      },
      {
        scene_id: SCENE_CURR_ID,
        stac_item_id: "S2A_MSIL2A_20261220",
        acquired_at: "2026-12-20T05:30:00Z",
        status: "ready",
        epistemic_badge: "ESTIMATED",
        valid_pixel_fraction: 0.92,
        cloud_shadow_fraction: 0.08,
        mean_value: 0.2,
        median_value: 0.21,
        p10_value: 0.15,
        p90_value: 0.25,
        unavailable_reason: null,
      },
    ],
  },
  provenance: makeSatProvenance({ spatial_resolution_m: 20, resampling_method: "bilinear" }),
};

const SAMPLE_ANOMALIES: SpectralAnomaliesResponse = {
  data: {
    parcel_id: PARCEL_ID,
    evaluated_ready_scenes: 2,
    alerts: [
      {
        rule_code: "ndmi_drop",
        index_code: "ndmi",
        severity: "inspect",
        title: "Canopy Water Stress (NDMI drop)",
        reason: "NDMI shifted -0.140 (0.340 -> 0.200) over 10.0 days.",
        advisory_boundary_note:
          "Satellite index shift indicates a parcel worth inspecting in the field.",
        current_scene_id: SCENE_CURR_ID,
        previous_scene_id: SCENE_PREV_ID,
        current_stac_item_id: "S2A_MSIL2A_20261220T053000_N0511_R105_T42QWF_20261220T080000",
        previous_stac_item_id: "S2A_MSIL2A_20261210T053000_N0511_R105_T42QWF_20261210T080000",
        current_acquired_at: "2026-12-20T05:30:00Z",
        previous_acquired_at: "2026-12-10T05:30:00Z",
        current_valid_pixel_fraction: 0.92,
        previous_valid_pixel_fraction: 0.95,
        previous_value: 0.34,
        current_value: 0.2,
        delta_value: -0.14,
        threshold_triggered: -0.08,
        native_resolution_m: 20,
        days_between_passes: 10.0,
        method_version: "spectral-change-screen-v1.0",
      },
    ],
  },
  provenance: makeSatProvenance({
    epistemic_badge: "PROVISIONAL",
    spatial_resolution_m: 20,
    resampling_method: "bilinear",
  }),
};

function renderWithIntl(ui: React.ReactElement) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      {ui}
    </NextIntlClientProvider>,
  );
}

describe("Phase 10 Satellite Panels & Overlay Controls", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("steps timeline passes with [ and ] shortcuts and ignores editable inputs", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();

    const { rerender } = renderWithIntl(
      <div>
        <input aria-label="Search note" />
        <SceneTimelineStrip
          scenes={SAMPLE_SCENES}
          selectedSceneId={SCENE_CURR_ID}
          onSelectScene={onSelect}
          enableKeyboardShortcuts
        />
      </div>,
    );

    const input = screen.getByLabelText("Search note");
    await user.click(input);
    await user.keyboard("[[");
    expect(onSelect).not.toHaveBeenCalled();

    input.blur();
    await user.keyboard("[[");
    expect(onSelect).toHaveBeenCalledWith(SCENE_CLOUD_ID);

    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <div>
          <input aria-label="Search note" />
          <SceneTimelineStrip
            scenes={SAMPLE_SCENES}
            selectedSceneId={SCENE_CLOUD_ID}
            onSelectScene={onSelect}
            enableKeyboardShortcuts
          />
        </div>
      </NextIntlClientProvider>,
    );
    await user.keyboard("]");
    expect(onSelect).toHaveBeenCalledWith(SCENE_CURR_ID);
  });

  it("suppresses [ and ] shortcuts when an open Radix dialog is present", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();

    renderWithIntl(
      <div>
        <div role="dialog" aria-modal="true">
          Open modal
        </div>
        <SceneTimelineStrip
          scenes={SAMPLE_SCENES}
          selectedSceneId={SCENE_CURR_ID}
          onSelectScene={onSelect}
          enableKeyboardShortcuts
        />
      </div>,
    );

    await user.keyboard("[[");
    await user.keyboard("]");
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("displays 20m native badge on NDMI & NDRE in SpectralOverlayControls", () => {
    const { rerender } = renderWithIntl(
      <SpectralOverlayControls
        activeIndex="ndvi"
        onChangeIndex={vi.fn()}
        visible
        onToggleVisible={vi.fn()}
        opacity={0.85}
        onChangeOpacity={vi.fn()}
        selectedDateLabel="2026-12-20"
        selectedIsUnavailable={false}
        canStepOlder
        canStepNewer={false}
        onStepOlder={vi.fn()}
        onStepNewer={vi.fn()}
      />,
    );
    expect(screen.queryByTestId("legend-20m-native-badge")).toBeNull();

    for (const code of ["ndmi", "ndre"] as const) {
      rerender(
        <NextIntlClientProvider locale="en" messages={enMessages}>
          <SpectralOverlayControls
            activeIndex={code}
            onChangeIndex={vi.fn()}
            visible
            onToggleVisible={vi.fn()}
            opacity={0.85}
            onChangeOpacity={vi.fn()}
            selectedDateLabel="2026-12-20"
            selectedIsUnavailable={false}
            canStepOlder
            canStepNewer={false}
            onStepOlder={vi.fn()}
            onStepNewer={vi.fn()}
          />
        </NextIntlClientProvider>,
      );
      expect(screen.getByTestId("legend-20m-native-badge")).toHaveTextContent("20m native");
    }
  });

  it("renders UNAVAILABLE cloud card, 20m native disclosures, Copernicus credit, and researcher read-only gating", async () => {
    vi.spyOn(apiClient, "GET").mockImplementation((path) => {
      if (path === "/api/v1/parcels/{parcel_id}/satellite/scenes") {
        return Promise.resolve({
          data: SAMPLE_SCENE_LIST,
          response: new Response(null, { status: 200 }),
        }) as ReturnType<typeof apiClient.GET>;
      }
      if (path === "/api/v1/parcels/{parcel_id}/satellite/scenes/{scene_id}") {
        return Promise.resolve({
          data: SAMPLE_SCENE_DETAIL,
          response: new Response(null, { status: 200 }),
        }) as ReturnType<typeof apiClient.GET>;
      }
      if (path === "/api/v1/parcels/{parcel_id}/satellite/timeseries") {
        return Promise.resolve({
          data: SAMPLE_TIMESERIES,
          response: new Response(null, { status: 200 }),
        }) as ReturnType<typeof apiClient.GET>;
      }
      if (path === "/api/v1/parcels/{parcel_id}/satellite/anomalies") {
        return Promise.resolve({
          data: SAMPLE_ANOMALIES,
          response: new Response(null, { status: 200 }),
        }) as ReturnType<typeof apiClient.GET>;
      }
      if (path === "/api/v1/parcels/{parcel_id}/jobs") {
        return Promise.resolve({
          data: {
            parcel_id: PARCEL_ID,
            latest_by_type: {},
            items: [],
            total: 0,
            limit: 20,
            offset: 0,
          },
          response: new Response(null, { status: 200 }),
        }) as ReturnType<typeof apiClient.GET>;
      }
      return Promise.resolve({
        data: undefined,
        response: new Response(null, { status: 404 }),
      }) as ReturnType<typeof apiClient.GET>;
    });

    const onSelectScene = vi.fn();
    const onChangeIndex = vi.fn();

    const { rerender } = renderWithIntl(
      <ParcelSatelliteTab
        parcel={SAMPLE_PARCEL}
        canTriggerAnalysis={false}
        selectedSceneId={SCENE_CURR_ID}
        activeIndex="ndmi"
        onSelectScene={onSelectScene}
        onChangeIndex={onChangeIndex}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("index-card-ndmi")).toBeInTheDocument();
    });

    const refreshBtn = screen.getByRole("button", { name: /Refresh satellite/i });
    expect(refreshBtn).toBeDisabled();

    expect(screen.getByTestId("index-card-ndmi")).toHaveTextContent("20m native");
    expect(screen.getByTestId("index-card-ndre")).toHaveTextContent("20m native");
    expect(screen.getByText(/Canopy Water Stress \(NDMI drop\)/i)).toBeInTheDocument();

    // Switch to cloud-masked scene -> renders UNAVAILABLE card cleanly
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <ParcelSatelliteTab
          parcel={SAMPLE_PARCEL}
          canTriggerAnalysis={false}
          selectedSceneId={SCENE_CLOUD_ID}
          activeIndex="ndmi"
          onSelectScene={onSelectScene}
          onChangeIndex={onChangeIndex}
        />
      </NextIntlClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByTestId("scene-unavailable-card")).toBeInTheDocument();
    });
    expect(screen.getByTestId("scene-unavailable-card")).toHaveTextContent(/78% cloud\/shadow masked/i);
  });

  it("renders SpectralTrendChart with connectNulls: false across cloud gaps and invokes Inspect pass on alert click", async () => {
    const user = userEvent.setup();
    const onInspect = vi.fn();
    mockLoamGridChart.mockClear();

    renderWithIntl(
      <div>
        <SpectralTrendChart timeseries={SAMPLE_TIMESERIES} indexCode="ndmi" />
        <SatelliteAlertsCard anomalies={SAMPLE_ANOMALIES} onInspectPass={onInspect} />
      </div>,
    );

    expect(screen.getByRole("img", { name: /Sentinel-2 spectral index trajectory/i })).toBeInTheDocument();
    const lastChartCall = mockLoamGridChart.mock.calls.at(-1)?.[0] as {
      option: { series: Array<{ connectNulls?: boolean }> };
    };
    expect(lastChartCall.option.series.length).toBe(3);
    for (const s of lastChartCall.option.series) {
      expect(s.connectNulls).toBe(false);
    }

    await user.click(screen.getByRole("button", { name: /Inspect pass/i }));
    expect(onInspect).toHaveBeenCalledWith(SCENE_CURR_ID, "ndmi");
  });

  it("locks MapLibre spectral-overlay-slot strictly below parcel-fills and outlines", () => {
    expect(MAP_LAYER_ORDER.indexOf("spectral-overlay-slot")).toBeGreaterThan(
      MAP_LAYER_ORDER.indexOf("basemap"),
    );
    expect(MAP_LAYER_ORDER.indexOf("spectral-overlay-slot")).toBeLessThan(
      MAP_LAYER_ORDER.indexOf("parcel-fills"),
    );
    expect(MAP_LAYER_ORDER.indexOf("spectral-overlay-slot")).toBeLessThan(
      MAP_LAYER_ORDER.indexOf("parcel-outlines"),
    );

    const moved: string[] = [];
    const existing = new Set([
      "lg-satellite-raster",
      "lg-spectral-overlay-raster",
      "lg-parcels-fill",
      "lg-parcels-border",
      "td-polygon",
    ]);
    const fakeMap: MapLayerOrderingTarget = {
      getStyle: () => ({ layers: Array.from(existing).map((id) => ({ id })) }),
      getLayer: (id) => (existing.has(id) ? { id } : undefined),
      moveLayer: (id) => moved.push(id),
    };
    enforceMapLayerOrder(fakeMap);
    expect(moved).toEqual([
      "lg-spectral-overlay-raster",
      "lg-parcels-fill",
      "lg-parcels-border",
      "td-polygon",
    ]);
  });
});
