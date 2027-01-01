// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import {
  apiClient,
  type MultiParcelComparisonResponse,
  type ParcelCalibrationsResponse,
  type ParcelSummary,
  type ResearchExperimentItem,
} from "@/lib/api/client";
import { MethodologyProvider } from "@/components/methodology/MethodologyDrawer";
import {
  FALLBACK_METHODOLOGY_DATA,
  MethodologyPublicPage,
} from "@/components/methodology/MethodologyPublicPage";
import { ExportBuilderCard } from "@/components/research/ExportBuilderCard";
import { MultiParcelComparisonPanel } from "@/components/research/MultiParcelComparisonPanel";
import { SavedExperimentsList } from "@/components/research/SavedExperimentsList";
import { ParcelCalibrationCard } from "@/components/weather/ParcelCalibrationCard";

const FARM_ID = "11111111-1111-4111-8111-111111111111";
const PARCEL_1_ID = "22222222-2222-4222-8222-222222222222";
const PARCEL_2_ID = "33333333-3333-4333-8333-333333333333";
const USER_ID = "44444444-4444-4444-8444-444444444444";

function makeParcel(id: string, code: string, name: string): ParcelSummary {
  return {
    id,
    farm_id: FARM_ID,
    parcel_code: code,
    name,
    boundary: {
      type: "Polygon",
      coordinates: [[[70.8, 22.3], [70.81, 22.3], [70.81, 22.31], [70.8, 22.31], [70.8, 22.3]]],
    },
    area_ha: 12.5,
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

function makeCalibrationResponse(isCalibrated: boolean): ParcelCalibrationsResponse {
  const calItem = {
    id: "55555555-5555-4555-8555-555555555555",
    farm_id: FARM_ID,
    parcel_id: PARCEL_1_ID,
    season_id: null,
    calibration_source: "lab_calibrated" as const,
    taw_mm: 160,
    root_depth_m: 1.4,
    kc_ini_override: null,
    kc_mid_override: 1.25,
    kc_end_override: null,
    soil_sample_id: null,
    soil_sample_code: null,
    rationale: "Lab pressure plate AWC 160 mm",
    is_active: true,
    created_by_user_id: USER_ID,
    created_at: "2026-12-25T10:00:00Z",
    updated_at: "2026-12-25T10:00:00Z",
  };
  return {
    data: {
      parcel_id: PARCEL_1_ID,
      effective: isCalibrated
        ? {
            is_calibrated: true,
            calibration_id: calItem.id,
            calibration_source: "lab_calibrated",
            taw_mm: 160,
            root_depth_m: 1.4,
            kc_ini_override: null,
            kc_mid_override: 1.25,
            kc_end_override: null,
            soil_sample_id: null,
            soil_sample_code: null,
            rationale: calItem.rationale,
          }
        : {
            is_calibrated: false,
            calibration_id: null,
            calibration_source: "default_uncalibrated",
            taw_mm: 100,
            root_depth_m: null,
            kc_ini_override: null,
            kc_mid_override: null,
            kc_end_override: null,
            soil_sample_id: null,
            soil_sample_code: null,
            rationale: null,
          },
      active_calibration: isCalibrated ? calItem : null,
      history: isCalibrated ? [calItem] : [],
    },
    provenance: {
      data_kind: isCalibrated ? "lab_measured" : "global_model",
      epistemic_badge: isCalibrated ? "MEASURED" : "ESTIMATED",
      source_name: "Calibration Ledger",
      source_identifier: "cal-01",
      source_citation: "FAO-56",
      retrieved_at: "2026-12-25T10:00:00Z",
      observed_at: "2026-12-25T10:00:00Z",
      method_name: "FAO-56 Calibration",
      method_version: "calibration-override-v1.0",
      spatial_resolution_m: null,
      resampling_method: null,
      uncertainty: {
        metric: "calibration_records",
        value: isCalibrated ? 1 : 0,
        unit: "records",
        valid_pixel_fraction: null,
        missing_days: null,
        notes: "Test calibration",
      },
      assumptions: [],
      missing_inputs: [],
      advisory_boundary_note: "Estimate only.",
    },
  };
}

function makeComparisonResponse(includeSim = false): MultiParcelComparisonResponse {
  return {
    data: {
      farm_id: FARM_ID,
      index_code: "ndmi",
      native_resolution_m: 20,
      start_date: null,
      end_date: null,
      include_simulated_telemetry: includeSim,
      aligned_satellite_dates: ["2026-12-18", "2026-12-20"],
      aligned_water_dates: ["2026-12-18", "2026-12-19"],
      parcels: [
        {
          parcel_id: PARCEL_1_ID,
          parcel_code: "P-001",
          name: "North Block",
          area_ha: 12.5,
          active_crop_name: "Winter Wheat",
          taw_source: "lab_calibrated",
          taw_mm: 160,
          total_precip_mm: 12.0,
          total_irrigation_mm: 20.0,
          total_et0_mm: 30.0,
          total_etc_mm: 34.5,
          latest_deficit_mm: 18.2,
          total_gdd: 410.0,
          water_balance_status: "computed",
          deficit_series: [
            {
              balance_date: "2026-12-18",
              cumulative_deficit_mm: 14.0,
              et0_mm: 3.5,
              etc_mm: 4.0,
              status: "computed",
            },
            {
              balance_date: "2026-12-19",
              cumulative_deficit_mm: 18.2,
              et0_mm: 3.6,
              etc_mm: 4.2,
              status: "computed",
            },
          ],
          latest_satellite_mean: 0.285,
          latest_valid_pixel_fraction: 0.94,
          native_resolution_m: 20,
          ready_scene_count: 1,
          cloudy_scene_count: 1,
          satellite_series: [
            {
              acquired_date: "2026-12-18",
              mean_value: 0.285,
              valid_pixel_fraction: 0.94,
              status: "ready",
            },
            {
              acquired_date: "2026-12-20",
              mean_value: null,
              valid_pixel_fraction: 0.12,
              status: "unavailable_cloudy",
            },
          ],
          soilgrids_topsoil_ph: 7.8,
          soilgrids_topsoil_soc_g_kg: 8.5,
          lab_sample_count: 2,
          lab_mean_ph: 6.9,
          lab_mean_oc_pct: 1.15,
          applied_n_kg_ha: 92.0,
          applied_p2o5_kg_ha: 40.0,
          applied_k2o_kg_ha: 25.0,
          scouting_event_count: 3,
          harvest_yield_t_ha: 4.6,
          economics_by_currency: [
            {
              currency_code: "USD",
              total_cost: "1200.00",
              cost_per_ha: "96.00",
              gross_revenue: "5500.00",
              net_margin_per_ha: "344.00",
            },
          ],
          latest_observed_moisture_pct: 24.5,
          latest_simulated_moisture_pct: includeSim ? 18.2 : null,
        },
        {
          parcel_id: PARCEL_2_ID,
          parcel_code: "P-002",
          name: "South Terrace",
          area_ha: 8.4,
          active_crop_name: null,
          taw_source: "default_uncalibrated",
          taw_mm: 100,
          total_precip_mm: 12.0,
          total_irrigation_mm: 0.0,
          total_et0_mm: null,
          total_etc_mm: null,
          latest_deficit_mm: null,
          total_gdd: null,
          water_balance_status: "insufficient_inputs",
          deficit_series: [],
          latest_satellite_mean: null,
          latest_valid_pixel_fraction: null,
          native_resolution_m: 20,
          ready_scene_count: 0,
          cloudy_scene_count: 1,
          satellite_series: [],
          soilgrids_topsoil_ph: 7.4,
          soilgrids_topsoil_soc_g_kg: 7.9,
          lab_sample_count: 0,
          lab_mean_ph: null,
          lab_mean_oc_pct: null,
          applied_n_kg_ha: 0,
          applied_p2o5_kg_ha: 0,
          applied_k2o_kg_ha: 0,
          scouting_event_count: 0,
          harvest_yield_t_ha: null,
          economics_by_currency: [],
          latest_observed_moisture_pct: null,
          latest_simulated_moisture_pct: null,
        },
      ],
    },
    provenance: {
      data_kind: "satellite_derived",
      epistemic_badge: "ESTIMATED",
      source_name: "LoamGrid Comparison Engine",
      source_identifier: "farm:compare",
      source_citation: "Copernicus + Open-Meteo + SoilGrids",
      retrieved_at: "2026-12-26T10:00:00Z",
      observed_at: "2026-12-26T10:00:00Z",
      method_name: "Aligned Multi-Parcel Comparison",
      method_version: "research-compare-v1.0",
      spatial_resolution_m: 20,
      resampling_method: "bilinear",
      uncertainty: {
        metric: "compared_parcels",
        value: 2,
        unit: "parcels",
        valid_pixel_fraction: null,
        missing_days: null,
        notes: "Separated",
      },
      assumptions: [],
      missing_inputs: [],
      advisory_boundary_note: "Decision-support only.",
    },
  };
}

function renderIntl(ui: React.ReactNode) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      <MethodologyProvider>{ui}</MethodologyProvider>
    </NextIntlClientProvider>,
  );
}

describe("Phase 15B Calibrations, Multi-Parcel Comparisons, Release 2 Exports & /methodology", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders ParcelCalibrationCard read-only for researcher and allows calibrate + revert for agronomist", async () => {
    const user = userEvent.setup();
    let calibrated = true;
    const onChanged = vi.fn();

    vi.spyOn(apiClient, "GET").mockImplementation(async (path) => {
      if (path === "/api/v1/parcels/{parcel_id}/calibrations") {
        return {
          data: makeCalibrationResponse(calibrated),
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return {
        data: { data: { items: [], total: 0, limit: 50, offset: 0 } },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    const postSpy = vi.spyOn(apiClient, "POST").mockResolvedValue({
      data: { data: makeCalibrationResponse(true).data.active_calibration },
      response: new Response(null, { status: 201 }),
    } as never);
    const deleteSpy = vi.spyOn(apiClient, "DELETE").mockImplementation(async () => {
      calibrated = false;
      return {
        data: { id: "555", parcel_id: PARCEL_1_ID, status: "archived", recomputed_water_balance_days: 10 },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    // Researcher sees read-only notice and NO Calibrate / Revert buttons
    const { rerender } = renderIntl(
      <ParcelCalibrationCard
        parcelId={PARCEL_1_ID}
        activeYearSeason={null}
        preferredUnits="metric"
        canWriteOperations={false}
        onCalibrationChanged={onChanged}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(/160.0 mm/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: /Calibrate TAW \/ Kc/i })).not.toBeInTheDocument();
    expect(screen.getByText(/Agronomist, farmer, or admin access is required/i)).toBeInTheDocument();

    // Agronomist can open dialog, save calibration, and revert to defaults
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <MethodologyProvider>
          <ParcelCalibrationCard
            parcelId={PARCEL_1_ID}
            activeYearSeason={null}
            preferredUnits="metric"
            canWriteOperations={true}
            onCalibrationChanged={onChanged}
          />
        </MethodologyProvider>
      </NextIntlClientProvider>,
    );

    await user.click(screen.getByRole("button", { name: /Calibrate TAW \/ Kc/i }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByLabelText(/Root-zone TAW/i)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: /Save calibration/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledTimes(1);
      expect(onChanged).toHaveBeenCalledTimes(1);
    });

    await user.click(screen.getByRole("button", { name: /Revert to defaults/i }));
    const confirmDialog = screen.getByRole("dialog");
    await user.click(within(confirmDialog).getByRole("button", { name: /Revert to defaults/i }));

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText(/Default uncalibrated \(100 mm TAW\)/i)).toBeInTheDocument();
    });
  });

  it("renders MultiParcelComparisonPanel with 2-6 validation, separated SoilGrids vs Lab rows, 20m native badge, and SavedExperimentsList", async () => {
    const user = userEvent.setup();
    const parcels = [
      makeParcel(PARCEL_1_ID, "P-001", "North Block"),
      makeParcel(PARCEL_2_ID, "P-002", "South Terrace"),
    ];

    const savedExp: ResearchExperimentItem = {
      id: "66666666-6666-4666-8666-666666666666",
      farm_id: FARM_ID,
      title: "Drip vs Rainfed 2026",
      hypothesis_notes: "Check NDMI divergence.",
      parcel_ids: [PARCEL_1_ID, PARCEL_2_ID],
      start_date: null,
      end_date: null,
      metrics: ["water_balance", "satellite_ndmi", "soil"],
      include_simulated_telemetry: false,
      created_by_user_id: USER_ID,
      created_at: "2026-12-26T08:00:00Z",
      updated_at: "2026-12-26T08:00:00Z",
    };

    const postSpy = vi.spyOn(apiClient, "POST").mockImplementation(async (path) => {
      if (path === "/api/v1/farms/{farm_id}/research/compare") {
        return {
          data: makeComparisonResponse(false),
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return {
        data: savedExp,
        response: new Response(null, { status: 201 }),
      } as never;
    });

    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: { items: [savedExp], total: 1 },
      response: new Response(null, { status: 200 }),
    } as never);

    const onLoadExp = vi.fn();

    renderIntl(
      <div>
        <MultiParcelComparisonPanel
          farmId={FARM_ID}
          parcels={parcels}
          canExport={true}
          preferredUnits="metric"
        />
        <SavedExperimentsList
          farmId={FARM_ID}
          refreshToken={0}
          currentUserId={USER_ID}
          canManageFarm={false}
          canExport={true}
          onLoadExperiment={onLoadExp}
        />
      </div>,
    );

    const syntheticCheckbox = screen.getByLabelText(/Include Virtual Simulator Telemetry/i);
    expect(syntheticCheckbox).not.toBeChecked();

    // Select NDMI -> displays 20m native badge
    await user.click(screen.getByRole("button", { name: /^ndmi$/i }));
    expect(screen.getByText(/20m native/i)).toBeInTheDocument();

    // Unchecking one parcel leaves < 2 -> Compare parcels disabled
    await user.click(screen.getByLabelText(/P-002/i));
    expect(screen.getByRole("button", { name: /Compare parcels/i })).toBeDisabled();

    // Re-check -> Compare parcels succeeds and renders strictly separated SoilGrids vs Lab rows
    await user.click(screen.getByLabelText(/P-002/i));
    await user.click(screen.getByRole("button", { name: /Compare parcels/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText(/Side-by-Side Comparison Matrix/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/SoilGrids 250 m \(0-5 cm\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Lab Soil Samples/i)).toBeInTheDocument();
    expect(screen.getByText(/Economics \(USD\)/i)).toBeInTheDocument();
    expect(screen.queryByText(/^Virtual Simulator Moisture$/i)).not.toBeInTheDocument();

    // Save experiment dialog
    await user.click(screen.getByRole("button", { name: /Save experiment/i }));
    const saveDialog = screen.getByRole("dialog");
    await user.type(within(saveDialog).getByLabelText(/Experiment title/i), "Drip vs Rainfed 2026");
    await user.click(within(saveDialog).getByRole("button", { name: /Save experiment/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledTimes(2);
    });

    // SavedExperimentsList renders & triggers onLoadExperiment
    await waitFor(() => {
      expect(screen.getByText("Drip vs Rainfed 2026")).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: /Load comparison/i }));
    expect(onLoadExp).toHaveBeenCalledWith(savedExp);
  });

  it("renders Release 2 domain checkboxes inside ExportBuilderCard with synthetic opt-in unchecked", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderIntl(
      <ExportBuilderCard
        farmId={FARM_ID}
        parcels={[makeParcel(PARCEL_1_ID, "P-001", "North Block")]}
        canExport={true}
        isSubmitting={false}
        onSubmit={onSubmit}
      />,
    );

    expect(screen.getByText(/Release 2 Operations & Calibration Domains/i)).toBeInTheDocument();
    for (const label of [
      "Field Scouting Events",
      "Application Logs",
      "Direct Costs",
      "Harvest Records",
      "Inspection Advisories",
      "Parcel Calibrations",
    ]) {
      expect(screen.getByLabelText(new RegExp(label, "i"))).toBeChecked();
    }

    await user.click(screen.getByRole("button", { name: /Generate provenance export/i }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
    const domains = onSubmit.mock.calls[0]![0].domains as string[];
    expect(domains).toContain("field_events");
    expect(domains).toContain("parcel_calibrations");
    expect(domains).not.toContain("telemetry_simulated");
  });

  it("renders public /methodology page with all 6 EpistemicBadges and graceful fallback when API fails", async () => {
    vi.spyOn(apiClient, "GET").mockRejectedValue(new Error("Control plane waking"));

    renderIntl(<MethodologyPublicPage />);

    await waitFor(() => {
      expect(screen.getByText(/Showing bundled Release 1 & 2 specification snapshot/i)).toBeInTheDocument();
    });

    for (const badgeLabel of [
      "MEASURED",
      "ESTIMATED",
      "PROVISIONAL",
      "SYNTHETIC",
      "UNAVAILABLE",
      "INSUFFICIENT INPUTS",
    ]) {
      expect(screen.getAllByText(badgeLabel).length).toBeGreaterThanOrEqual(1);
    }

    expect(screen.getAllByText(/calibration-override-v1.0/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/research-compare-v1.0/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/Copernicus Sentinel-2 L2A/i).length).toBeGreaterThanOrEqual(1);
  });

  it("aborts hanging /methodology fetch at 3000 ms and renders complete Release 1 & 2 fallback method parity", async () => {
    const expectedMethods: Record<string, string> = {
      ndvi: "ndvi-scl-v1.0.0",
      ndmi: "ndmi-scl-v1.0.0",
      ndwi: "ndwi-scl-v1.0.0",
      evi: "evi-scl-v1.0.0",
      ndre: "ndre-scl-v1.0.0",
      scl_cloud_mask: "scl-mask-v1.0",
      spectral_change_screening: "spectral-change-screen-v1.0",
      fao56_pm: "fao56-pm-v1.0",
      fao56_water_balance: "fao56-water-balance-v1.0",
      parcel_calibration_override: "calibration-override-v1.0",
      gdd: "gdd-capped-v1.0",
      spray_windows: "spray-delta-t-v1.0",
      disease_screening: "disease-screen-v1.0",
      soilgrids_baseline: "soilgrids-v2-parse-v1.0",
      soil_lab_csv_import: "soil-lab-csv-v1.0",
      partial_nutrient_balance: "partial-nutrient-balance-v1.0",
      telemetry_ingest: "telemetry-ingest-v1.0",
      virtual_sensor_simulator: "virtual-sensor-sim-v1.0",
      research_export: "research-export-v1.0",
      research_compare: "research-compare-v1.0",
      field_scouting: "field-scouting-v1.0",
      farm_economics: "farm-economics-v1.0",
      advisory_rules: "advisory-rules-v1.0",
      management_zones_kmeans: "management-zones-kmeans-v1.0",
      vra_prescription_export: "vra-export-v1.0",
      mqtt_hardware_gateway: "mqtt-webhook-v1.0",
      cooperative_benchmarks: "cooperative-benchmark-v1.0",
      multi_season_analytics: "multi-season-analytics-v1.0",
    };

    const actualMap = Object.fromEntries(
      FALLBACK_METHODOLOGY_DATA.formulas.map((f) => [f.id, f.method_version]),
    );
    expect(actualMap).toEqual(expectedMethods);

    vi.useFakeTimers();
    let capturedSignal: AbortSignal | undefined;
    vi.spyOn(apiClient, "GET").mockImplementation((_path, init) => {
      capturedSignal = (init as { signal?: AbortSignal } | undefined)?.signal;
      return new Promise(() => {}) as never;
    });

    try {
      renderIntl(<MethodologyPublicPage />);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(3050);
      });
      expect(capturedSignal?.aborted).toBe(true);
      expect(
        screen.getByText(/Showing bundled Release 1 & 2 specification snapshot/i),
      ).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("handles archived parcels in saved experiments calmly without sending archived IDs to /compare", async () => {
    const parcels = [
      makeParcel(PARCEL_1_ID, "P-001", "North Block"),
      makeParcel(PARCEL_2_ID, "P-002", "South Terrace"),
    ];
    const archivedId = "99999999-9999-4999-8999-999999999999";
    const expWithArchived: ResearchExperimentItem = {
      id: "77777777-7777-4777-8777-777777777777",
      farm_id: FARM_ID,
      title: "Archived Parcel Trial",
      hypothesis_notes: "One parcel archived later.",
      parcel_ids: [PARCEL_1_ID, archivedId],
      active_parcel_ids: [PARCEL_1_ID],
      archived_parcel_ids: [archivedId],
      start_date: null,
      end_date: null,
      metrics: ["water_balance", "satellite_ndmi"],
      include_simulated_telemetry: false,
      created_by_user_id: USER_ID,
      created_at: "2026-12-26T08:00:00Z",
      updated_at: "2026-12-26T08:00:00Z",
    };

    const postSpy = vi.spyOn(apiClient, "POST");
    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: { items: [expWithArchived], total: 1 },
      response: new Response(null, { status: 200 }),
    } as never);

    renderIntl(
      <div>
        <MultiParcelComparisonPanel
          farmId={FARM_ID}
          parcels={parcels}
          canExport={true}
          preferredUnits="metric"
          loadedExperiment={{ experiment: expWithArchived, nonce: 1 }}
        />
        <SavedExperimentsList
          farmId={FARM_ID}
          refreshToken={0}
          currentUserId={USER_ID}
          canManageFarm={false}
          canExport={true}
          onLoadExperiment={() => {}}
        />
      </div>,
    );

    expect(
      screen.getByText(/1 saved parcel\(s\) in this experiment were archived; select at least 2 active parcels/i),
    ).toBeInTheDocument();
    expect(postSpy).not.toHaveBeenCalled();

    await waitFor(() => {
      expect(screen.getByText("1 archived")).toBeInTheDocument();
    });
  });
});
