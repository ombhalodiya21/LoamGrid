// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import { apiClient } from "@/lib/api/client";
import { sanitizeNextPath } from "@/lib/auth/redirect";
import { AuthProvider, useAuth } from "@/lib/auth/auth-context";
import {
  AUTH_BROADCAST_CHANNEL,
  getInMemoryAccessToken,
  registerTokenRefreshHandler,
  setInMemoryAccessToken,
  setSessionHintCookie,
} from "@/lib/auth/token-store";
import { MethodologyProvider } from "@/components/methodology/MethodologyDrawer";
import { DemoWorkspace } from "@/components/demo/DemoWorkspace";
import LoginPage from "@/app/login/page";
import ResetPasswordPage from "@/app/reset-password/page";
import VerifyEmailPage from "@/app/verify-email/page";
import ProfileSettingsPage from "@/app/app/settings/profile/page";

const mockReplace = vi.fn();
let mockPathname = "/login";
let mockSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: mockReplace, push: vi.fn() }),
  usePathname: () => mockPathname,
  useSearchParams: () => mockSearchParams,
}));

vi.mock("echarts/core", () => ({
  use: vi.fn(),
  init: vi.fn(() => ({
    setOption: vi.fn(),
    resize: vi.fn(),
    dispose: vi.fn(),
  })),
}));
vi.mock("echarts/charts", () => ({
  BarChart: {},
  CustomChart: {},
  LineChart: {},
  ScatterChart: {},
}));
vi.mock("echarts/components", () => ({
  GridComponent: {},
  LegendComponent: {},
  TooltipComponent: {},
}));
vi.mock("echarts/renderers", () => ({ CanvasRenderer: {} }));

function renderApp(ui: React.ReactNode) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      <AuthProvider>
        <MethodologyProvider>{ui}</MethodologyProvider>
      </AuthProvider>
    </NextIntlClientProvider>,
  );
}

const SAMPLE_DEMO_WORKSPACE = {
  workspace_id: "demo-valley-view-001",
  farm_name: "Valley View Demonstration Farm",
  region_label: "Semi-Arid Loam Bench · 22.30° N, 70.80° E",
  is_read_only: true,
  seed_notice: "Seeded read-only demonstration dataset.",
  generated_at: "2026-12-18T06:15:00Z",
  request_id: "req-demo-test",
  parcels: [
    {
      parcel_id: "demo-north-block",
      name: "North Block",
      code: "VV-NB-01",
      area_ha: 18.4,
      perimeter_m: 1742,
      crop_name: "Winter Wheat",
      growth_stage: "Heading (Zadoks 55)",
      previous_crop: "Soybean",
      crop_color_hex: "#D9A441",
      status_tone: "inspect",
      centroid: { lat: 22.3048, lon: 70.8024 },
      geometry: {
        type: "Polygon",
        coordinates: [[[70.8, 22.3], [70.81, 22.3], [70.81, 22.31], [70.8, 22.3]]],
        svg_preview_points: [
          { x: 24, y: 28 },
          { x: 184, y: 20 },
          { x: 196, y: 132 },
          { x: 16, y: 140 },
        ],
      },
      satellite_passes: [
        {
          data: {
            scene_id: "S2B_CLOUDY_TEST",
            index_code: "NDVI",
            formula: "(B08 - B04) / (B08 + B04)",
            status: "unavailable",
            mean: null,
            p10: null,
            p90: null,
            cloud_cover_pct: 74.0,
            valid_pixel_fraction: 0.26,
            pixel_count_total: 1840,
            pixel_count_valid: 478,
            scl_rule_version: "scl-v1.0.0",
          },
          provenance: {
            data_kind: "satellite_derived",
            epistemic_badge: "UNAVAILABLE",
            source_name: "Copernicus Sentinel-2 L2A",
            source_identifier: "S2B_CLOUDY_TEST",
            source_citation: "Contains modified Copernicus Sentinel data [2026].",
            retrieved_at: "2026-12-18T06:15:00Z",
            observed_at: "2026-12-17T05:32:09Z",
            method_name: "Sentinel-2 L2A NDVI with SCL masking",
            method_version: "ndvi-scl-v1.0.0",
            spatial_resolution_m: 10,
            resampling_method: null,
            uncertainty: {
              metric: null,
              value: null,
              unit: null,
              valid_pixel_fraction: 0.26,
              missing_days: null,
              notes: "Cloud-masked below threshold.",
            },
            assumptions: [],
            missing_inputs: [],
            advisory_boundary_note: "No summary calculated.",
          },
        },
      ],
      weather_summary: {
        data: {
          window_label: "7-day",
          total_precip_mm: 5.4,
          mean_et0_mm_day: 3.47,
          spray_window_note: "4 favorable days",
          days: [
            {
              date: "2026-12-18",
              temp_min_c: 10.8,
              temp_max_c: 22.1,
              precip_mm: 0.0,
              wind_max_ms: 2.6,
              et0_mm: 3.2,
              spray_window: "favorable",
            },
          ],
        },
        provenance: {
          data_kind: "forecast",
          epistemic_badge: "ESTIMATED",
          source_name: "Open-Meteo",
          source_identifier: "om-north",
          source_citation: "Weather data by Open-Meteo.com",
          retrieved_at: "2026-12-18T06:15:00Z",
          observed_at: "2026-12-18T00:00:00Z",
          method_name: "NWP forecast",
          method_version: "weather-v1.0.0",
          spatial_resolution_m: 11000,
          resampling_method: "nearest_grid_cell",
          uncertainty: {
            metric: "missing_days",
            value: 0,
            unit: "days",
            valid_pixel_fraction: null,
            missing_days: 0,
            notes: null,
          },
          assumptions: [],
          missing_inputs: [],
          advisory_boundary_note: "Verify wind on-site.",
        },
      },
      water_balance: {
        data: {
          status: "ready",
          crop_kc_mid: 1.15,
          soil_awc_mm_per_m: 150,
          latest_et0_mm: 3.2,
          latest_etc_mm: 3.68,
          latest_depletion_mm: 34.2,
          latest_gdd_cumulative: 486.5,
          daily_series: [],
        },
        provenance: {
          data_kind: "reanalysis",
          epistemic_badge: "ESTIMATED",
          source_name: "NASA POWER",
          source_identifier: "wb-north",
          source_citation: "NASA LaRC POWER",
          retrieved_at: "2026-12-18T06:15:00Z",
          observed_at: "2026-12-18T00:00:00Z",
          method_name: "FAO-56",
          method_version: "fao56-wb-v1.0.0",
          spatial_resolution_m: 50000,
          resampling_method: "nearest_grid_cell",
          uncertainty: {
            metric: "rmse",
            value: 3.2,
            unit: "mm",
            valid_pixel_fraction: null,
            missing_days: 0,
            notes: null,
          },
          assumptions: [],
          missing_inputs: [],
          advisory_boundary_note: "Estimate only.",
        },
      },
      soil_baseline: {
        data: {
          source_scale_m: 250,
          horizons: [
            {
              depth_interval_cm: "0-5",
              soc_q05_g_kg: 5.4,
              soc_q50_g_kg: 8.9,
              soc_q95_g_kg: 14.2,
              ph_q50: 7.4,
              clay_pct_q50: 32.5,
            },
          ],
        },
        provenance: {
          data_kind: "global_model",
          epistemic_badge: "ESTIMATED",
          source_name: "ISRIC SoilGrids v2.0",
          source_identifier: "sg-north",
          source_citation: "SoilGrids v2.0 CC BY 4.0",
          retrieved_at: "2026-12-18T06:15:00Z",
          observed_at: "2021-01-01T00:00:00Z",
          method_name: "QRF 250 m",
          method_version: "soilgrids-v2.0",
          spatial_resolution_m: 250,
          resampling_method: "bilinear",
          uncertainty: {
            metric: "q05_q95_interval",
            value: { lower: 5.4, upper: 14.2 },
            unit: "g/kg",
            valid_pixel_fraction: null,
            missing_days: null,
            notes: null,
          },
          assumptions: [],
          missing_inputs: [],
          advisory_boundary_note: "Not a lab assay.",
        },
      },
      soil_lab_assay: {
        data: {
          sample_code: "VV-LAB-2026-014",
          sampled_on: "2026-11-24",
          depth_interval_cm: "0-15 cm",
          lab_name: "Regional Soil Lab",
          analytical_method: "Walkley-Black",
          soc_g_kg: 11.8,
          ph_h2o: 7.2,
          available_p_mg_kg: 24.6,
        },
        provenance: {
          data_kind: "lab_measured",
          epistemic_badge: "MEASURED",
          source_name: "Field Soil Laboratory Assay",
          source_identifier: "VV-LAB-2026-014",
          source_citation: "Certificate VV-LAB-2026-014",
          retrieved_at: "2026-12-18T06:15:00Z",
          observed_at: "2026-11-24T08:30:00Z",
          method_name: "Walkley-Black",
          method_version: "lab-assay-v1.0.0",
          spatial_resolution_m: null,
          resampling_method: null,
          uncertainty: {
            metric: "std_dev",
            value: 0.35,
            unit: "g/kg",
            valid_pixel_fraction: null,
            missing_days: null,
            notes: null,
          },
          assumptions: [],
          missing_inputs: [],
          advisory_boundary_note: "Valid for sampled composite zone.",
        },
      },
      soil_moisture_comparison: {
        dates: ["Dec 08", "Dec 10", "Dec 12", "Dec 14", "Dec 16", "Dec 18"],
        modeled_vwc_pct: [27.5, 26.2, 25.0, 23.8, 22.4, 24.9],
        measured_vwc_pct: [28.1, 26.9, 25.4, 23.2, 21.8, 26.4],
        modeled_provenance: {
          data: "FAO-56 root-zone modeled VWC",
          provenance: {
            data_kind: "reanalysis",
            epistemic_badge: "ESTIMATED",
            source_name: "FAO-56 Model",
            source_identifier: "fao56-vwc",
            source_citation: "NASA POWER",
            retrieved_at: "2026-12-18T06:15:00Z",
            observed_at: "2026-12-18T00:00:00Z",
            method_name: "FAO-56",
            method_version: "fao56-wb-v1.0.0",
            spatial_resolution_m: null,
            resampling_method: null,
            uncertainty: {
              metric: "rmse",
              value: 1.8,
              unit: "%",
              valid_pixel_fraction: null,
              missing_days: 0,
              notes: null,
            },
            assumptions: [],
            missing_inputs: [],
            advisory_boundary_note: "Modeled estimate.",
          },
        },
        measured_provenance: {
          data: "Field probe check",
          provenance: {
            data_kind: "observed",
            epistemic_badge: "MEASURED",
            source_name: "Field Probe",
            source_identifier: "probe-nb",
            source_citation: "Demo instrumentation",
            retrieved_at: "2026-12-18T06:15:00Z",
            observed_at: "2026-12-18T00:00:00Z",
            method_name: "Capacitance probe",
            method_version: "field-probe-v1.0.0",
            spatial_resolution_m: null,
            resampling_method: null,
            uncertainty: {
              metric: "sensor_accuracy",
              value: 0.9,
              unit: "%",
              valid_pixel_fraction: null,
              missing_days: 0,
              notes: null,
            },
            assumptions: [],
            missing_inputs: [],
            advisory_boundary_note: "Measured point reading.",
          },
        },
      },
      advisories: [
        {
          data: {
            advisory_id: "adv-north-ndmi-01",
            severity: "inspect",
            title: "Inspect irrigation line on North Block",
            summary: "NDMI declined along eastern lateral.",
            rule_code: "ndmi_drop_plus_depletion_v1",
            thresholds: ["NDMI delta <= -0.050"],
            linked_scene_id: "S2A_CLEAR_TEST",
            linked_metric_delta: "NDMI -0.068",
          },
          provenance: {
            data_kind: "satellite_derived",
            epistemic_badge: "PROVISIONAL",
            source_name: "LoamGrid Screening Rule",
            source_identifier: "rule-nb-01",
            source_citation: "Copernicus Sentinel-2",
            retrieved_at: "2026-12-18T06:15:00Z",
            observed_at: "2026-12-14T05:32:11Z",
            method_name: "Uncalibrated screening",
            method_version: "advisory-screen-v1.0.0",
            spatial_resolution_m: 20,
            resampling_method: "bilinear",
            uncertainty: {
              metric: "valid_pixel_fraction",
              value: 0.92,
              unit: "fraction",
              valid_pixel_fraction: 0.92,
              missing_days: 0,
              notes: null,
            },
            assumptions: [],
            missing_inputs: [],
            advisory_boundary_note: "PROVISIONAL screening rule.",
          },
        },
      ],
      scouting_logs: [
        {
          log_id: "scout-1",
          occurred_at: "2026-12-15T07:45:00Z",
          event_type: "scouting",
          title: "Checked eastern drip manifold pressure",
          notes: "Slight drop at riser #4.",
          observer_role: "Farm Manager (Demo Record)",
        },
      ],
    },
    {
      parcel_id: "demo-south-terrace",
      name: "South Terrace",
      code: "VV-ST-02",
      area_ha: 12.1,
      perimeter_m: 1418,
      crop_name: "Soybean",
      growth_stage: "Vegetative (V4)",
      previous_crop: "Winter Wheat",
      crop_color_hex: "#789E7A",
      status_tone: "nominal",
      centroid: { lat: 22.3012, lon: 70.8065 },
      geometry: {
        type: "Polygon",
        coordinates: [[[70.8, 22.29], [70.81, 22.29], [70.81, 22.3], [70.8, 22.29]]],
        svg_preview_points: [
          { x: 32, y: 34 },
          { x: 188, y: 42 },
          { x: 176, y: 136 },
          { x: 24, y: 126 },
        ],
      },
      satellite_passes: [],
      weather_summary: {
        data: {
          window_label: "7-day",
          total_precip_mm: 5.4,
          mean_et0_mm_day: 3.47,
          spray_window_note: "4 favorable days",
          days: [],
        },
        provenance: {
          data_kind: "forecast",
          epistemic_badge: "ESTIMATED",
          source_name: "Open-Meteo",
          source_identifier: "om-south",
          source_citation: "Weather data by Open-Meteo.com",
          retrieved_at: "2026-12-18T06:15:00Z",
          observed_at: "2026-12-18T00:00:00Z",
          method_name: "NWP forecast",
          method_version: "weather-v1.0.0",
          spatial_resolution_m: 11000,
          resampling_method: "nearest_grid_cell",
          uncertainty: {
            metric: "missing_days",
            value: 0,
            unit: "days",
            valid_pixel_fraction: null,
            missing_days: 0,
            notes: null,
          },
          assumptions: [],
          missing_inputs: [],
          advisory_boundary_note: "Verify wind on-site.",
        },
      },
      water_balance: {
        data: {
          status: "insufficient_inputs",
          crop_kc_mid: null,
          soil_awc_mm_per_m: 142,
          latest_et0_mm: 3.2,
          latest_etc_mm: null,
          latest_depletion_mm: null,
          latest_gdd_cumulative: null,
          daily_series: [],
        },
        provenance: {
          data_kind: "reanalysis",
          epistemic_badge: "INSUFFICIENT_INPUTS",
          source_name: "NASA POWER",
          source_identifier: "wb-south",
          source_citation: "NASA LaRC POWER",
          retrieved_at: "2026-12-18T06:15:00Z",
          observed_at: "2026-12-18T00:00:00Z",
          method_name: "FAO-56",
          method_version: "fao56-wb-v1.0.0",
          spatial_resolution_m: 50000,
          resampling_method: "nearest_grid_cell",
          uncertainty: {
            metric: null,
            value: null,
            unit: "mm",
            valid_pixel_fraction: null,
            missing_days: 0,
            notes: null,
          },
          assumptions: [],
          missing_inputs: ["season.sowing_date", "crop_preset.kc_curve"],
          advisory_boundary_note: "Provide missing inputs.",
        },
      },
      soil_baseline: {
        data: { source_scale_m: 250, horizons: [] },
        provenance: {
          data_kind: "global_model",
          epistemic_badge: "ESTIMATED",
          source_name: "ISRIC SoilGrids v2.0",
          source_identifier: "sg-south",
          source_citation: "SoilGrids v2.0",
          retrieved_at: "2026-12-18T06:15:00Z",
          observed_at: "2021-01-01T00:00:00Z",
          method_name: "QRF 250 m",
          method_version: "soilgrids-v2.0",
          spatial_resolution_m: 250,
          resampling_method: "bilinear",
          uncertainty: {
            metric: null,
            value: null,
            unit: null,
            valid_pixel_fraction: null,
            missing_days: null,
            notes: null,
          },
          assumptions: [],
          missing_inputs: [],
          advisory_boundary_note: "Not a lab assay.",
        },
      },
      soil_lab_assay: {
        data: {
          sample_code: "VV-LAB-2026-019",
          sampled_on: "2026-11-24",
          depth_interval_cm: "0-15 cm",
          lab_name: "Regional Soil Lab",
          analytical_method: "Walkley-Black",
          soc_g_kg: 12.4,
          ph_h2o: 7.1,
          available_p_mg_kg: 28.2,
        },
        provenance: {
          data_kind: "lab_measured",
          epistemic_badge: "MEASURED",
          source_name: "Field Soil Laboratory Assay",
          source_identifier: "VV-LAB-2026-019",
          source_citation: "Certificate VV-LAB-2026-019",
          retrieved_at: "2026-12-18T06:15:00Z",
          observed_at: "2026-11-24T08:30:00Z",
          method_name: "Walkley-Black",
          method_version: "lab-assay-v1.0.0",
          spatial_resolution_m: null,
          resampling_method: null,
          uncertainty: {
            metric: "std_dev",
            value: 0.35,
            unit: "g/kg",
            valid_pixel_fraction: null,
            missing_days: null,
            notes: null,
          },
          assumptions: [],
          missing_inputs: [],
          advisory_boundary_note: "Measured sample.",
        },
      },
      soil_moisture_comparison: {
        dates: ["Dec 08", "Dec 10", "Dec 12", "Dec 14", "Dec 16", "Dec 18"],
        modeled_vwc_pct: [25.8, 25.0, 24.1, 23.5, 22.9, 24.2],
        measured_vwc_pct: [26.2, 25.6, 24.7, 24.0, 23.6, 25.1],
        modeled_provenance: {
          data: "FAO-56",
          provenance: {
            data_kind: "reanalysis",
            epistemic_badge: "ESTIMATED",
            source_name: "FAO-56",
            source_identifier: "fao56-st",
            source_citation: "NASA POWER",
            retrieved_at: "2026-12-18T06:15:00Z",
            observed_at: "2026-12-18T00:00:00Z",
            method_name: "FAO-56",
            method_version: "fao56-wb-v1.0.0",
            spatial_resolution_m: null,
            resampling_method: null,
            uncertainty: {
              metric: "rmse",
              value: 1.8,
              unit: "%",
              valid_pixel_fraction: null,
              missing_days: 0,
              notes: null,
            },
            assumptions: [],
            missing_inputs: [],
            advisory_boundary_note: "Modeled.",
          },
        },
        measured_provenance: {
          data: "Probe",
          provenance: {
            data_kind: "observed",
            epistemic_badge: "MEASURED",
            source_name: "Field Probe",
            source_identifier: "probe-st",
            source_citation: "Demo instrumentation",
            retrieved_at: "2026-12-18T06:15:00Z",
            observed_at: "2026-12-18T00:00:00Z",
            method_name: "Capacitance probe",
            method_version: "field-probe-v1.0.0",
            spatial_resolution_m: null,
            resampling_method: null,
            uncertainty: {
              metric: "sensor_accuracy",
              value: 0.9,
              unit: "%",
              valid_pixel_fraction: null,
              missing_days: 0,
              notes: null,
            },
            assumptions: [],
            missing_inputs: [],
            advisory_boundary_note: "Measured.",
          },
        },
      },
      advisories: [
        {
          data: {
            advisory_id: "adv-south-inputs-01",
            severity: "info",
            title: "Complete South Terrace season inputs to unlock ETc",
            summary: "Missing sowing date and Kc preset.",
            rule_code: "missing_agronomy_inputs_check_v1",
            thresholds: ["Required: season.sowing_date"],
            linked_scene_id: null,
            linked_metric_delta: "2 missing inputs",
          },
          provenance: {
            data_kind: "reanalysis",
            epistemic_badge: "PROVISIONAL",
            source_name: "LoamGrid Completeness Check",
            source_identifier: "rule-st-01",
            source_citation: "LoamGrid",
            retrieved_at: "2026-12-18T06:15:00Z",
            observed_at: "2026-12-18T00:00:00Z",
            method_name: "Input gate",
            method_version: "input-gate-v1.0.0",
            spatial_resolution_m: null,
            resampling_method: null,
            uncertainty: {
              metric: null,
              value: null,
              unit: null,
              valid_pixel_fraction: null,
              missing_days: null,
              notes: null,
            },
            assumptions: [],
            missing_inputs: ["season.sowing_date", "crop_preset.kc_curve"],
            advisory_boundary_note: "PROVISIONAL workflow prompt.",
          },
        },
      ],
      scouting_logs: [],
    },
  ],
};

describe("Phase 4 Auth, Open-Redirect, Public Demo & Profile", () => {
  beforeEach(() => {
    mockReplace.mockReset();
    mockPathname = "/login";
    mockSearchParams = new URLSearchParams();
    registerTokenRefreshHandler(null);
    setInMemoryAccessToken(null);
    setSessionHintCookie(false);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("blocks open-redirect targets and permits only relative /app and /demo paths", () => {
    expect(sanitizeNextPath("https://evil.com")).toBe("/app");
    expect(sanitizeNextPath("http://evil.com/app")).toBe("/app");
    expect(sanitizeNextPath("javascript:alert(1)")).toBe("/app");
    expect(sanitizeNextPath("//evil.com/app")).toBe("/app");
    expect(sanitizeNextPath("/\\evil.com")).toBe("/app");
    expect(sanitizeNextPath("/app/../evil")).toBe("/app");
    expect(sanitizeNextPath("/app\nSet-Cookie: a=1")).toBe("/app");
    expect(sanitizeNextPath("/app-other")).toBe("/app");
    expect(sanitizeNextPath("/demo")).toBe("/demo");
    expect(sanitizeNextPath("/demo?parcel=north")).toBe("/demo?parcel=north");
    expect(sanitizeNextPath("/app")).toBe("/app");
    expect(sanitizeNextPath("/app/settings/profile?saved=1")).toBe("/app/settings/profile?saved=1");
  });

  it("deduplicates 3 simultaneous 401 responses into a single POST /api/v1/auth/refresh call", async () => {
    setInMemoryAccessToken("expired-jwt");
    let refreshCalls = 0;
    let meCalls = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const req = input as Request;
      const url = typeof input === "string" ? input : req.url;
      if (url.endsWith("/api/v1/auth/refresh")) {
        refreshCalls += 1;
        await new Promise((resolve) => setTimeout(resolve, 15));
        return new Response(
          JSON.stringify({
            access_token: "fresh-jwt-999",
            token_type: "bearer",
            expires_in: 900,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/me")) {
        meCalls += 1;
        const authHeader = req.headers.get("Authorization");
        if (authHeader === "Bearer fresh-jwt-999") {
          return new Response(
            JSON.stringify({
              id: "00000000-0000-0000-0000-000000000001",
              email: "asha@example.org",
              display_name: "Asha Patel",
              email_verified_at: "2026-12-20T00:00:00Z",
              preferred_units: "metric",
              currency_code: "USD",
              locale: "en",
              created_at: "2026-12-20T00:00:00Z",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response(
          JSON.stringify({
            error: { code: "unauthenticated", message: "Expired", request_id: "req-1", details: {} },
          }),
          { status: 401, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    const [r1, r2, r3] = await Promise.all([
      apiClient.GET("/api/v1/me"),
      apiClient.GET("/api/v1/me"),
      apiClient.GET("/api/v1/me"),
    ]);

    expect(refreshCalls).toBe(1);
    expect(meCalls).toBe(6);
    expect(r1.data?.email).toBe("asha@example.org");
    expect(r2.data?.email).toBe("asha@example.org");
    expect(r3.data?.email).toBe("asha@example.org");
    expect(getInMemoryAccessToken()).toBe("fresh-jwt-999");
  });

  it("clears in-memory auth state across tabs via BroadcastChannel and avoids public 401 refresh without hint", async () => {
    mockPathname = "/";
    const fetchSpy = vi.spyOn(globalThis, "fetch");

    function StatusProbe() {
      const { status, user } = useAuth();
      return <div data-testid="auth-probe">{`${status}:${user?.email ?? "none"}`}</div>;
    }

    renderApp(<StatusProbe />);
    expect(await screen.findByText("unauthenticated:none")).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();

    // Now test BroadcastChannel clearing an authenticated tab
    fetchSpy.mockResolvedValue(
      new Response(
        JSON.stringify({
          access_token: "tab-jwt-1",
          token_type: "bearer",
          expires_in: 900,
          user: {
            id: "00000000-0000-0000-0000-000000000001",
            email: "asha@example.org",
            display_name: "Asha Patel",
            email_verified_at: "2026-12-20T00:00:00Z",
            preferred_units: "metric",
            currency_code: "USD",
            locale: "en",
            created_at: "2026-12-20T00:00:00Z",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    mockPathname = "/app";
    setSessionHintCookie(true);

    const { unmount } = renderApp(<StatusProbe />);
    expect(await screen.findByText("authenticated:asha@example.org")).toBeInTheDocument();

    if (typeof BroadcastChannel !== "undefined") {
      const sender = new BroadcastChannel(AUTH_BROADCAST_CHANNEL);
      sender.postMessage({ type: "AUTH_CLEARED", reason: "password_reset" });
      sender.close();

      await waitFor(() => {
        expect(screen.getAllByTestId("auth-probe").every((el) => el.textContent === "unauthenticated:none")).toBe(true);
      });
      expect(getInMemoryAccessToken()).toBeNull();
    }
    unmount();
  });

  it("does not auto-consume /verify-email or submit /reset-password on mount under StrictMode", async () => {
    const user = userEvent.setup();
    mockPathname = "/verify-email";
    mockSearchParams = new URLSearchParams("token=single-use-verify-token-123456");

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          status: "verified",
          message: "Email address verified. You can now sign in to your LoamGrid workspace.",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    const { unmount } = render(
      <React.StrictMode>
        <NextIntlClientProvider locale="en" messages={enMessages}>
          <AuthProvider>
            <MethodologyProvider>
              <VerifyEmailPage />
            </MethodologyProvider>
          </AuthProvider>
        </NextIntlClientProvider>
      </React.StrictMode>,
    );

    const confirmBtn = screen.getByRole("button", { name: "Verify email address" });
    expect(fetchSpy).not.toHaveBeenCalled();

    await user.click(confirmBtn);
    expect(await screen.findByText("Email verified")).toBeInTheDocument();
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    unmount();

    // Reset password never submits on mount either
    fetchSpy.mockClear();
    mockPathname = "/reset-password";
    mockSearchParams = new URLSearchParams("token=single-use-reset-token-123456");

    renderApp(<ResetPasswordPage />);
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Update password" })).toBeEnabled();
  });

  it("rejects next=https://evil.com on login and supports 1-click unverified resend", async () => {
    const user = userEvent.setup();
    mockSearchParams = new URLSearchParams("next=https://evil.com");

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input) => {
        const req = input as Request;
        if (req.url.endsWith("/api/v1/auth/login")) {
          const body = (await req.json()) as { email: string; password: string };
          if (body.password === "VerifiedPass123!") {
            return new Response(
              JSON.stringify({
                access_token: "jwt-token-123",
                token_type: "bearer",
                expires_in: 900,
                user: {
                  id: "00000000-0000-0000-0000-000000000001",
                  email: body.email,
                  display_name: "Asha Patel",
                  email_verified_at: "2026-12-20T00:00:00Z",
                  preferred_units: "metric",
                  currency_code: "USD",
                  locale: "en",
                  created_at: "2026-12-20T00:00:00Z",
                },
              }),
              { status: 200, headers: { "Content-Type": "application/json" } },
            );
          }
          return new Response(
            JSON.stringify({
              error: {
                code: "email_not_verified",
                message: "Verify your email address before signing in.",
                request_id: "req-unverified",
                details: {},
              },
            }),
            { status: 403, headers: { "Content-Type": "application/json" } },
          );
        }
        if (req.url.endsWith("/api/v1/auth/resend-verification")) {
          return new Response(
            JSON.stringify({
              status: "ok",
              message:
                "If an unverified account exists for that email, a new verification link has been sent.",
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response("{}", { status: 404 });
      });

    renderApp(<LoginPage />);

    await user.type(screen.getByLabelText(/Email address/i), "asha@example.org");
    await user.type(screen.getByLabelText(/^Password/i, { selector: "input" }), "UnverifiedPass123!");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Email verification required")).toBeInTheDocument();

    const resendBtn = screen.getByRole("button", { name: "Resend verification email" });
    await user.click(resendBtn);
    expect(
      await screen.findByText(/a new verification link has been sent/i),
    ).toBeInTheDocument();

    // Now sign in with verified password -> redirects safely to /app (not https://evil.com)
    const pwInput = screen.getByLabelText(/^Password/i, { selector: "input" });
    await user.clear(pwInput);
    await user.type(pwInput, "VerifiedPass123!");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(mockReplace).toHaveBeenCalledWith("/app");
    });
    expect(fetchSpy).toHaveBeenCalled();
  });

  it("renders zero-login /demo workspace and switches between parcels", async () => {
    const user = userEvent.setup();
    mockPathname = "/demo";

    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(SAMPLE_DEMO_WORKSPACE), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    renderApp(<DemoWorkspace />);

    expect(
      await screen.findByText("Inspect irrigation line on North Block"),
    ).toBeInTheDocument();

    // Switch to South Terrace
    await user.click(screen.getByRole("button", { name: /South Terrace/i }));
    expect(
      await screen.findByText("Complete South Terrace season inputs to unlock ETc"),
    ).toBeInTheDocument();

    // Open Weather & Water tab to confirm INSUFFICIENT_INPUTS renders explicitly
    await user.click(screen.getByRole("tab", { name: "Weather & Water" }));
    expect(
      await screen.findByText("Calculation withheld: Insufficient inputs"),
    ).toBeInTheDocument();
  });

  it("loads and saves measurement unit preferences on /app/settings/profile", async () => {
    const user = userEvent.setup();
    mockPathname = "/app/settings/profile";
    setInMemoryAccessToken("valid-jwt");
    setSessionHintCookie(true);

    const baseProfile = {
      id: "00000000-0000-0000-0000-000000000001",
      email: "asha@example.org",
      display_name: "Asha Patel",
      email_verified_at: "2026-12-20T00:00:00Z",
      preferred_units: "metric",
      currency_code: "USD",
      locale: "en",
      created_at: "2026-12-20T00:00:00Z",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const req = input as Request;
      if (req.url.endsWith("/api/v1/auth/refresh")) {
        return new Response(
          JSON.stringify({
            access_token: "valid-jwt",
            token_type: "bearer",
            expires_in: 900,
            user: baseProfile,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (req.url.endsWith("/api/v1/me") && req.method === "GET") {
        return new Response(JSON.stringify(baseProfile), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (req.url.endsWith("/api/v1/me") && req.method === "PATCH") {
        const body = (await req.json()) as Record<string, string>;
        return new Response(
          JSON.stringify({
            ...baseProfile,
            ...body,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    renderApp(<ProfileSettingsPage />);

    const unitsSelect = await screen.findByLabelText("Measurement Units");
    await user.selectOptions(unitsSelect, "imperial");

    const currencySelect = screen.getByLabelText("Currency Code");
    await user.selectOptions(currencySelect, "INR");

    await user.click(screen.getByRole("button", { name: "Save preferences" }));

    expect(await screen.findByText("Profile preferences updated")).toBeInTheDocument();
    expect(document.cookie).toContain("loamgrid_locale=en");
  });

  it("preserves offline user identity on network refresh error while offline, and clears it on 401", async () => {
    mockPathname = "/app/parcels/p1/scouting";
    setSessionHintCookie(true);
    window.localStorage.setItem(
      "loamgrid_offline_user_hint",
      JSON.stringify({
        id: "00000000-0000-0000-0000-000000000009",
        email: "scout@example.org",
        display_name: "Field Scout",
        email_verified_at: "2026-12-20T00:00:00Z",
        preferred_units: "metric",
        currency_code: "USD",
        locale: "en",
        created_at: "2026-12-20T00:00:00Z",
      }),
    );

    const onLineSpy = vi.spyOn(window.navigator, "onLine", "get").mockReturnValue(false);
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));

    function Probe() {
      const { status, user, accessToken } = useAuth();
      return (
        <div data-testid="offline-auth-probe">
          {`${status}:${user?.email ?? "none"}:${accessToken ?? "null"}`}
        </div>
      );
    }

    const { unmount } = renderApp(<Probe />);
    expect(
      await screen.findByText("authenticated:scout@example.org:null", {}, { timeout: 5000 }),
    ).toBeInTheDocument();
    expect(window.localStorage.getItem("loamgrid_offline_user_hint")).not.toBeNull();
    unmount();

    onLineSpy.mockRestore();
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          error: { code: "unauthenticated", message: "Revoked", request_id: "r1", details: {} },
        }),
        { status: 401, headers: { "Content-Type": "application/json" } },
      ),
    );
    renderApp(<Probe />);
    expect(
      await screen.findByText("unauthenticated:none:null", {}, { timeout: 5000 }),
    ).toBeInTheDocument();
    expect(window.localStorage.getItem("loamgrid_offline_user_hint")).toBeNull();
  });
});
