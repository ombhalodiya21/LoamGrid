// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import type {
  CropPresetSummary,
  NutrientBalanceResponse,
  ParcelSummary,
  SoilComparisonResponse,
  SoilEstimatesResponse,
  SoilSampleListResponse,
} from "@/lib/api/client";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import { SoilBaselineCard } from "@/components/soil/SoilBaselineCard";
import { SoilComparisonChart } from "@/components/soil/SoilComparisonChart";
import { SoilLabSamplesPanel } from "@/components/soil/SoilLabSamplesPanel";
import { SoilLabCsvImportDialog } from "@/components/soil/SoilLabCsvImportDialog";
import { NutrientBalanceCard } from "@/components/soil/NutrientBalanceCard";
import { apiClient } from "@/lib/api/client";
import {
  MAP_LAYER_ORDER,
  enforceMapLayerOrder,
  type MapLayerOrderingTarget,
} from "@/lib/map/cartography";

const PARCEL_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd";
const FARM_ID = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee";

const SAMPLE_PARCEL: ParcelSummary = {
  id: PARCEL_ID,
  farm_id: FARM_ID,
  parcel_code: "P-001",
  name: "North Block",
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
  area_ha: 4.2,
  perimeter_m: 820,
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

const SAMPLE_PRESETS: CropPresetSummary[] = [
  {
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
    source_citation: "FAO-56",
    version: "fao56-t12-v1.0.0",
    region: "global",
  },
  {
    id: "10000000-0000-4000-8000-000000000003",
    slug: "soybean",
    name: "Soybean",
    color_key: "soy",
    base_temp_c: 10.0,
    upper_temp_c: 30.0,
    kc_ini: 0.4,
    kc_mid: 1.15,
    kc_end: 0.5,
    stage_days_json: { ini: 20, dev: 35, mid: 60, late: 25 },
    source_citation: "FAO-56",
    version: "fao56-t12-v1.0.0",
    region: "global",
  },
];

function makeSoilProvenance(overrides: Partial<ProvenanceEnvelope> = {}): ProvenanceEnvelope {
  return {
    data_kind: "global_model",
    epistemic_badge: "ESTIMATED",
    source_name: "ISRIC SoilGrids v2.0 (250 m global baseline)",
    source_identifier: "soilgrids:v2:lat=+22.3050:lon=+70.8050",
    source_citation: "SoilGrids v2.0, ISRIC - World Soil Information (Poggio et al. 2021), CC BY 4.0.",
    retrieved_at: "2026-12-24T06:00:00Z",
    observed_at: "2026-12-24T06:00:00Z",
    method_name: "ISRIC SoilGrids v2.0 Quantile Random Forest baseline",
    method_version: "soilgrids-v2-parse-v1.0",
    spatial_resolution_m: 250,
    resampling_method: null,
    uncertainty: {
      metric: "q05_q95_interval",
      value: { lower: 6.9, upper: 7.9 },
      unit: "pH",
      valid_pixel_fraction: null,
      missing_days: null,
      notes: "6 standard SoilGrids intervals.",
    },
    assumptions: ["Does not measure live soil moisture."],
    missing_inputs: [],
    advisory_boundary_note:
      "SoilGrids v2.0 is a 250 m global modeled baseline, not a field laboratory test and does not indicate live soil moisture.",
    ...overrides,
  };
}

const SAMPLE_ESTIMATES: SoilEstimatesResponse = {
  data: {
    parcel_id: PARCEL_ID,
    provider: "soilgrids",
    provider_version: "v2.0",
    spatial_cell_key: "soilgrids:v2:lat=+22.3050:lon=+70.8050",
    query_lon: 70.805,
    query_lat: 22.305,
    spatial_resolution_m: 250,
    status: "ready",
    inferred_topsoil_texture: "Clay Loam",
    is_stale_cache: false,
    latest_job_status: "succeeded",
    latest_job_error_code: null,
    properties: [
      {
        property_code: "phh2o",
        label: "Soil pH (H2O)",
        unit: "pH",
        mapped_unit: "pHx10",
        depths: [
          {
            depth_label: "0-5cm",
            depth_top_cm: 0,
            depth_bottom_cm: 5,
            mean_value: 7.4,
            q05_value: 6.9,
            q50_value: 7.4,
            q95_value: 7.9,
            uncertainty_value: 0.3,
            unit: "pH",
            mapped_unit: "pHx10",
            conversion_factor: 10,
            status: "available",
            is_stale_cache: false,
          },
          {
            depth_label: "5-15cm",
            depth_top_cm: 5,
            depth_bottom_cm: 15,
            mean_value: 7.5,
            q05_value: 7.0,
            q50_value: 7.5,
            q95_value: 8.0,
            uncertainty_value: 0.3,
            unit: "pH",
            mapped_unit: "pHx10",
            conversion_factor: 10,
            status: "available",
            is_stale_cache: false,
          },
          {
            depth_label: "15-30cm",
            depth_top_cm: 15,
            depth_bottom_cm: 30,
            mean_value: 7.6,
            q05_value: 7.1,
            q50_value: 7.6,
            q95_value: 8.1,
            uncertainty_value: 0.3,
            unit: "pH",
            mapped_unit: "pHx10",
            conversion_factor: 10,
            status: "available",
            is_stale_cache: false,
          },
          {
            depth_label: "30-60cm",
            depth_top_cm: 30,
            depth_bottom_cm: 60,
            mean_value: 7.7,
            q05_value: 7.2,
            q50_value: 7.7,
            q95_value: 8.2,
            uncertainty_value: 0.3,
            unit: "pH",
            mapped_unit: "pHx10",
            conversion_factor: 10,
            status: "available",
            is_stale_cache: false,
          },
          {
            depth_label: "60-100cm",
            depth_top_cm: 60,
            depth_bottom_cm: 100,
            mean_value: 7.8,
            q05_value: 7.3,
            q50_value: 7.8,
            q95_value: 8.3,
            uncertainty_value: 0.3,
            unit: "pH",
            mapped_unit: "pHx10",
            conversion_factor: 10,
            status: "available",
            is_stale_cache: false,
          },
          {
            depth_label: "100-200cm",
            depth_top_cm: 100,
            depth_bottom_cm: 200,
            mean_value: null,
            q05_value: null,
            q50_value: null,
            q95_value: null,
            uncertainty_value: null,
            unit: "pH",
            mapped_unit: "pHx10",
            conversion_factor: 10,
            status: "unavailable_masked",
            is_stale_cache: false,
          },
        ],
      },
    ],
  },
  provenance: makeSoilProvenance(),
};

const SAMPLE_LAB_LIST: SoilSampleListResponse = {
  data: {
    parcel_id: PARCEL_ID,
    total: 1,
    limit: 100,
    offset: 0,
    items: [
      {
        id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        parcel_id: PARCEL_ID,
        farm_id: FARM_ID,
        sample_code: "LAB-01",
        longitude: 70.805,
        latitude: 22.305,
        sampled_at: "2026-03-15",
        depth_top_cm: 0,
        depth_bottom_cm: 15,
        lab_name: "Gujarat Soil Lab",
        lab_report_id: "RPT-01",
        lab_method: "1:2.5 H2O pH",
        within_parcel_boundary: true,
        notes: null,
        results: [
          {
            id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
            analyte_code: "ph",
            measured_value: 7.9,
            unit: "pH",
            analytical_method: "1:2.5 H2O",
          },
        ],
        created_at: "2026-03-16T00:00:00Z",
        updated_at: "2026-03-16T00:00:00Z",
      },
    ],
  },
  provenance: makeSoilProvenance({
    data_kind: "lab_measured",
    epistemic_badge: "MEASURED",
    source_name: "Verified Field Laboratory Soil Assays",
    spatial_resolution_m: null,
  }),
};

const SAMPLE_COMPARISON: SoilComparisonResponse = {
  modeled_baseline: SAMPLE_ESTIMATES,
  measured_lab_samples: SAMPLE_LAB_LIST,
  depth_aligned_deltas: [
    {
      property_code: "phh2o",
      analyte_code: "ph",
      property_label: "Soil pH (H2O)",
      unit: "pH",
      comparison_unit: "pH",
      conversion_note: "Direct 1:1 comparison in pH without unit scaling; raw tables remain unblended.",
      sample_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      sample_code: "LAB-01",
      sampled_at: "2026-03-15",
      sample_depth_label: "0-15 cm",
      matched_soilgrids_depth_label: "5-15cm",
      soilgrids_mean_value: 7.5,
      soilgrids_q05_value: 7.0,
      soilgrids_q95_value: 8.0,
      lab_measured_value: 7.9,
      delta_measured_minus_estimated: 0.4,
    },
  ],
};

function renderWithIntl(ui: React.ReactElement) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      {ui}
    </NextIntlClientProvider>,
  );
}

describe("Soil Intelligence UI panels", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders SoilBaselineCard with 6 depths, non-moisture notice, and masked UNAVAILABLE depth", () => {
    const onSelect = vi.fn();
    renderWithIntl(
      <SoilBaselineCard
        response={SAMPLE_ESTIMATES}
        isLoading={false}
        error={null}
        selectedProperty="phh2o"
        onSelectProperty={onSelect}
      />,
    );

    expect(
      screen.getByText(/250 m global modeled baseline \(ISRIC SoilGrids v2\.0\)/i),
    ).toBeInTheDocument();
    expect(screen.getByText("Clay Loam")).toBeInTheDocument();
    expect(screen.getByText("0-5cm")).toBeInTheDocument();
    expect(screen.getByText("100-200cm")).toBeInTheDocument();
    expect(screen.getByText("Unavailable (masked)")).toBeInTheDocument();
    expect(screen.getAllByText("ESTIMATED").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("UNAVAILABLE")).toBeInTheDocument();
  });

  it("renders SoilComparisonChart with separate ESTIMATED and MEASURED badges and deltas", () => {
    renderWithIntl(
      <SoilComparisonChart comparison={SAMPLE_COMPARISON} selectedProperty="phh2o" />,
    );

    expect(screen.getByText("Depth-Profile Comparison (Non-Blended)")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Depth-Profile Comparison (Non-Blended)" })).toBeInTheDocument();
    expect(screen.getAllByText("ESTIMATED").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("MEASURED").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("+0.40 pH")).toBeInTheDocument();
  });

  it("enforces read-only researcher permissions on SoilLabSamplesPanel", () => {
    const { rerender } = renderWithIntl(
      <SoilLabSamplesPanel
        parcel={SAMPLE_PARCEL}
        samplesResponse={SAMPLE_LAB_LIST}
        canWriteOperations={false}
        onSamplesUpdated={vi.fn()}
        onOpenCsvImport={vi.fn()}
      />,
    );

    expect(screen.getByText("LAB-01")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Add lab sample/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Import CSV/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Archive/i })).not.toBeInTheDocument();

    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <SoilLabSamplesPanel
          parcel={SAMPLE_PARCEL}
          samplesResponse={SAMPLE_LAB_LIST}
          canWriteOperations={true}
          onSamplesUpdated={vi.fn()}
          onOpenCsvImport={vi.fn()}
        />
      </NextIntlClientProvider>,
    );

    expect(screen.getByRole("button", { name: /Add lab sample/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Import CSV/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Archive/i })).toBeInTheDocument();
  });

  it("runs dry-run error table then valid commit flow in SoilLabCsvImportDialog", async () => {
    const user = userEvent.setup();
    const onImported = vi.fn();
    const onOpenChange = vi.fn();

    const postSpy = vi
      .spyOn(apiClient, "POST")
      .mockResolvedValueOnce({
        data: {
          data: {
            dry_run: true,
            all_or_nothing: true,
            total_rows: 1,
            valid_count: 0,
            imported_count: 0,
            skipped_count: 1,
            errors: [
              {
                row_number: 2,
                column: "ph",
                code: "out_of_range",
                message: "ph (16.5) must be [0.0, 14.0] pH.",
              },
            ],
            imported_samples: [],
          },
          provenance: makeSoilProvenance({ data_kind: "lab_measured", epistemic_badge: "PROVISIONAL" }),
        },
        response: new Response(null, { status: 200 }),
      } as never)
      .mockResolvedValueOnce({
        data: {
          data: {
            dry_run: true,
            all_or_nothing: true,
            total_rows: 1,
            valid_count: 1,
            imported_count: 0,
            skipped_count: 1,
            errors: [],
            imported_samples: [],
          },
          provenance: makeSoilProvenance({ data_kind: "lab_measured", epistemic_badge: "PROVISIONAL" }),
        },
        response: new Response(null, { status: 200 }),
      } as never)
      .mockResolvedValueOnce({
        data: {
          data: {
            dry_run: false,
            all_or_nothing: true,
            total_rows: 1,
            valid_count: 1,
            imported_count: 1,
            skipped_count: 0,
            errors: [],
            imported_samples: [],
          },
          provenance: makeSoilProvenance({ data_kind: "lab_measured", epistemic_badge: "MEASURED" }),
        },
        response: new Response(null, { status: 200 }),
      } as never);

    renderWithIntl(
      <SoilLabCsvImportDialog
        open={true}
        onOpenChange={onOpenChange}
        parcelId={PARCEL_ID}
        onImported={onImported}
      />,
    );

    const textarea = screen.getByLabelText(/Or paste CSV content/i);
    await user.type(
      textarea,
      "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph\nS-1,2026-03-10,70.805,22.305,0,15,16.5",
    );

    const dryRunBtn = screen.getByRole("button", { name: /Validate CSV \(Dry Run\)/i });
    const commitBtn = screen.getByRole("button", { name: /Import verified samples/i });
    expect(commitBtn).toBeDisabled();

    await user.click(dryRunBtn);
    expect(await screen.findByText(/ph \(16\.5\) must be \[0\.0, 14\.0\] pH/i)).toBeInTheDocument();
    expect(commitBtn).toBeDisabled();

    await user.clear(textarea);
    await user.type(
      textarea,
      "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph\nS-1,2026-03-10,70.805,22.305,0,15,7.4",
    );
    await user.click(dryRunBtn);
    expect(await screen.findByText(/1 sample\(s\) validated and ready to import/i)).toBeInTheDocument();
    expect(commitBtn).toBeEnabled();

    await user.click(commitBtn);
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledTimes(3);
      expect(onImported).toHaveBeenCalledTimes(1);
    });
  });

  it("renders NutrientBalanceCard INSUFFICIENT_INPUTS and computed legume citation state", async () => {
    const user = userEvent.setup();
    const nbInsufficient: NutrientBalanceResponse = {
      data: {
        parcel_id: PARCEL_ID,
        status: "insufficient_inputs",
        crop_slug: null,
        crop_name: null,
        harvested_part: null,
        nitrogen_fixing: false,
        target_yield_t_ha: null,
        area_ha: 4.2,
        lines: [],
        missing_inputs: ["crop_slug", "target_yield_t_ha"],
      },
      provenance: makeSoilProvenance({
        epistemic_badge: "INSUFFICIENT_INPUTS",
        source_citation: "IPNI Nutrient Removal Calculator & FAO Bulletin 16",
      }),
    };

    const nbSoybean: NutrientBalanceResponse = {
      data: {
        parcel_id: PARCEL_ID,
        status: "computed",
        crop_slug: "soybean",
        crop_name: "Soybean",
        harvested_part: "grain",
        nitrogen_fixing: true,
        target_yield_t_ha: 3.0,
        area_ha: 4.2,
        lines: [
          {
            nutrient: "N",
            removal_coeff_kg_per_tonne: 60.0,
            crop_removal_kg_ha: 180.0,
            crop_removal_parcel_kg: 756.0,
            applied_kg_ha: 0.0,
            applied_parcel_kg: 0.0,
            net_balance_kg_ha: -180.0,
            net_balance_parcel_kg: -756.0,
          },
        ],
        missing_inputs: [],
      },
      provenance: makeSoilProvenance({
        epistemic_badge: "ESTIMATED",
        source_citation:
          "IPNI Nutrient Removal Calculator & FAO Fertilizer and Plant Nutrition Bulletin 16 reference baselines; uncalibrated regional average",
      }),
    };

    vi.spyOn(apiClient, "POST")
      .mockResolvedValueOnce({ data: nbInsufficient, response: new Response(null, { status: 200 }) } as never)
      .mockResolvedValueOnce({ data: nbSoybean, response: new Response(null, { status: 200 }) } as never);

    renderWithIntl(
      <NutrientBalanceCard
        parcel={SAMPLE_PARCEL}
        cropPresets={SAMPLE_PRESETS}
        activeYearSeason={null}
        preferredUnits="metric"
      />,
    );

    const calcBtn = screen.getByRole("button", { name: /Calculate balance/i });
    await user.click(calcBtn);
    expect(await screen.findByText(/Nutrient balance paused/i)).toBeInTheDocument();
    expect(screen.getByText("target_yield_t_ha")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/Crop preset/i), "soybean");
    await user.type(screen.getByLabelText(/Target yield \(t\/ha\)/i), "3");
    await user.type(screen.getByLabelText(/Applied N \(kg\/ha\)/i), "0");
    await user.click(calcBtn);

    expect(await screen.findByText(/Nitrogen-fixing legume/i)).toBeInTheDocument();
    expect(screen.getByText("180.0 kg/ha")).toBeInTheDocument();
    expect(screen.getByText("-180.0 kg/ha")).toBeInTheDocument();
  });

  it("pre-fills Add lab sample coordinates from parcel.label_point rather than centroid on L-shaped parcels", async () => {
    const user = userEvent.setup();
    const lShapedParcel: ParcelSummary = {
      ...SAMPLE_PARCEL,
      centroid: { lon: 70.81234, lat: 22.31234 },
      label_point: { longitude: 70.8025, latitude: 22.3025 },
    };

    renderWithIntl(
      <SoilLabSamplesPanel
        parcel={lShapedParcel}
        samplesResponse={SAMPLE_LAB_LIST}
        canWriteOperations={true}
        onSamplesUpdated={vi.fn()}
        onOpenCsvImport={vi.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: /Add lab sample/i }));
    const lonInput = (await screen.findByLabelText(/Longitude/i)) as HTMLInputElement;
    const latInput = (await screen.findByLabelText(/Latitude/i)) as HTMLInputElement;
    expect(lonInput.value).toBe("70.8025");
    expect(latInput.value).toBe("22.3025");
  });

  it("converts Imperial NutrientBalanceCard inputs to SI on API POST and formats output in lb/ac and lb", async () => {
    const user = userEvent.setup();
    const nbImperialResponse: NutrientBalanceResponse = {
      data: {
        parcel_id: PARCEL_ID,
        status: "computed",
        crop_slug: "winter_wheat",
        crop_name: "Winter Wheat",
        harvested_part: "grain",
        nitrogen_fixing: false,
        target_yield_t_ha: 4.483,
        area_ha: 4.2,
        lines: [
          {
            nutrient: "N",
            removal_coeff_kg_per_tonne: 21.0,
            crop_removal_kg_ha: 94.15,
            crop_removal_parcel_kg: 395.43,
            applied_kg_ha: 112.09,
            applied_parcel_kg: 470.78,
            net_balance_kg_ha: 17.94,
            net_balance_parcel_kg: 75.35,
          },
        ],
        missing_inputs: [],
      },
      provenance: makeSoilProvenance({
        epistemic_badge: "ESTIMATED",
        source_citation: "IPNI & FAO Bulletin 16",
      }),
    };

    const postSpy = vi
      .spyOn(apiClient, "POST")
      .mockResolvedValueOnce({ data: nbImperialResponse, response: new Response(null, { status: 200 }) } as never);

    renderWithIntl(
      <NutrientBalanceCard
        parcel={SAMPLE_PARCEL}
        cropPresets={SAMPLE_PRESETS}
        activeYearSeason={null}
        preferredUnits="imperial"
      />,
    );

    await user.selectOptions(screen.getByLabelText(/Crop preset/i), "winter_wheat");
    await user.type(screen.getByLabelText(/Target yield \(tons\/ac\)/i), "2");
    await user.type(screen.getByLabelText(/Applied N \(lb\/ac\)/i), "100");
    await user.click(screen.getByRole("button", { name: /Calculate balance/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledTimes(1);
    });
    const callBody = postSpy.mock.calls[0]![1] as {
      body: { target_yield_t_ha: number; applied_n_kg_ha: number };
    };
    expect(callBody.body.target_yield_t_ha).toBeCloseTo(4.4834, 3);
    expect(callBody.body.applied_n_kg_ha).toBeCloseTo(112.085, 2);

    expect(await screen.findByText(/100\.0 lb\/ac/)).toBeInTheDocument();
    expect(screen.getByText(/\+16\.0 lb\/ac/)).toBeInTheDocument();
    expect(screen.getByText(/\+166 lb/)).toBeInTheDocument();
  });

  it("locks deterministic MapLibre layer z-order constants with spectral slot above basemap", () => {
    expect([...MAP_LAYER_ORDER]).toEqual([
      "basemap",
      "spectral-overlay-slot",
      "parcel-fills",
      "management-zones-slot",
      "parcel-outlines",
      "farm-features",
      "soil-sample-pins",
      "parcel-labels",
      "terra-draw",
    ]);

    const layerOrder = [
      "lg-satellite-bg",
      "lg-satellite-raster",
      "lg-parcels-labels-name",
      "lg-soil-samples-pin",
      "lg-features-point-ring",
      "lg-parcels-border",
      "lg-parcels-fill",
      "td-polygon",
    ];
    const mockMap: MapLayerOrderingTarget = {
      getStyle: () => ({ layers: layerOrder.map((id) => ({ id })) }),
      getLayer: (id) => (layerOrder.includes(id) ? { id } : undefined),
      moveLayer: (id) => {
        const idx = layerOrder.indexOf(id);
        if (idx !== -1) {
          layerOrder.splice(idx, 1);
          layerOrder.push(id);
        }
      },
    };

    enforceMapLayerOrder(mockMap);
    expect(layerOrder.indexOf("lg-satellite-raster")).toBeLessThan(layerOrder.indexOf("lg-parcels-fill"));
    expect(layerOrder.indexOf("lg-parcels-fill")).toBeLessThan(layerOrder.indexOf("lg-parcels-border"));
    expect(layerOrder.indexOf("lg-parcels-border")).toBeLessThan(layerOrder.indexOf("lg-features-point-ring"));
    expect(layerOrder.indexOf("lg-features-point-ring")).toBeLessThan(layerOrder.indexOf("lg-soil-samples-pin"));
    expect(layerOrder.indexOf("lg-soil-samples-pin")).toBeLessThan(layerOrder.indexOf("lg-parcels-labels-name"));
    expect(layerOrder.indexOf("lg-parcels-labels-name")).toBeLessThan(layerOrder.indexOf("td-polygon"));
  });
});
