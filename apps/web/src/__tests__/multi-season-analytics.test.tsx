// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import type {
  CropRotationMatrixData,
  ParcelSeasonRollupItem,
  YearlyFarmSeriesPoint,
} from "@/lib/api/client";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import { FALLBACK_METHODOLOGY_DATA } from "@/components/methodology/MethodologyPublicPage";
import { MethodologyProvider } from "@/components/methodology/MethodologyDrawer";
import { ExportBuilderCard } from "@/components/research/ExportBuilderCard";
import { CropRotationMatrix } from "@/components/analytics/CropRotationMatrix";
import { SeasonRollupTable } from "@/components/analytics/SeasonRollupTable";
import {
  buildCanopyWaterChartOption,
  buildMarginTrendChartOption,
  buildYieldWueChartOption,
  YearOverYearTrendCharts,
} from "@/components/analytics/YearOverYearTrendCharts";

const FARM_ID = "11111111-1111-4111-8111-111111111111";
const PARCEL_ID = "22222222-2222-4222-8222-222222222222";

const SAMPLE_SERIES: YearlyFarmSeriesPoint[] = [
  {
    season_year: 2024,
    has_seasons: true,
    season_count: 1,
    parcel_count: 1,
    total_area_ha: "2.0000",
    weighted_yield_t_ha: "4.0000",
    weighted_wue_kg_m3: "0.9000",
    mean_irrigation_mm: "120.00",
    mean_effective_precip_mm: "220.00",
    mean_peak_ndvi: 0.72,
    mean_integrated_ndvi: 14.5,
    calibrated_parcel_count: 0,
    uncalibrated_parcel_count: 1,
    calibration_marker: "default_uncalibrated",
    yoy_yield_delta: null,
    yoy_wue_delta: null,
    economics_by_currency: [
      {
        currency_code: "INR",
        direct_cost: "20000.00",
        cost_per_ha: "10000.00",
        gross_revenue: "80000.00",
        revenue_per_ha: "40000.00",
        net_margin: "60000.00",
        margin_per_ha: "30000.00",
        economics_status: "computed",
        yoy_margin_per_ha_delta: null,
      },
    ],
  },
  {
    season_year: 2025,
    has_seasons: false,
    season_count: 0,
    parcel_count: 0,
    total_area_ha: null,
    weighted_yield_t_ha: null,
    weighted_wue_kg_m3: null,
    mean_irrigation_mm: null,
    mean_effective_precip_mm: null,
    mean_peak_ndvi: null,
    mean_integrated_ndvi: null,
    calibrated_parcel_count: 0,
    uncalibrated_parcel_count: 0,
    calibration_marker: "none",
    yoy_yield_delta: null,
    yoy_wue_delta: null,
    economics_by_currency: [],
  },
  {
    season_year: 2026,
    has_seasons: true,
    season_count: 1,
    parcel_count: 1,
    total_area_ha: "2.0000",
    weighted_yield_t_ha: "5.5000",
    weighted_wue_kg_m3: "1.2500",
    mean_irrigation_mm: "100.00",
    mean_effective_precip_mm: "260.00",
    mean_peak_ndvi: 0.81,
    mean_integrated_ndvi: 18.2,
    calibrated_parcel_count: 1,
    uncalibrated_parcel_count: 0,
    calibration_marker: "calibrated",
    yoy_yield_delta: null,
    yoy_wue_delta: null,
    economics_by_currency: [
      {
        currency_code: "USD",
        direct_cost: "500.00",
        cost_per_ha: "250.00",
        gross_revenue: "2200.00",
        revenue_per_ha: "1100.00",
        net_margin: "1700.00",
        margin_per_ha: "850.00",
        economics_status: "computed",
        yoy_margin_per_ha_delta: null,
      },
    ],
  },
];

const SAMPLE_ROLLUP: ParcelSeasonRollupItem = {
  id: "33333333-3333-4333-8333-333333333333",
  farm_id: FARM_ID,
  parcel_id: PARCEL_ID,
  parcel_code: "P-01",
  parcel_name: "North Bench",
  season_id: "44444444-4444-4444-8444-444444444444",
  season_year: 2026,
  crop_name: "Winter Wheat",
  crop_slug: "winter_wheat",
  crop_family: "cereal",
  sowing_date: "2026-01-10",
  harvest_date: "2026-04-20",
  parcel_area_ha: "2.0000",
  harvest_count: 1,
  total_harvest_kg: "11000.00",
  yield_t_ha: "5.5000",
  phi_warning_count: 0,
  water_balance_status: "computed",
  water_balance_days_computed: 90,
  total_precip_mm: "300.00",
  effective_precip_mm: "260.00",
  irrigation_mm: "100.00",
  total_et0_mm: "350.00",
  total_etc_mm: "320.00",
  peak_deficit_mm: "42.00",
  total_gdd: "1450.00",
  water_use_efficiency_kg_m3: "1.2500",
  calibration_status: "calibrated",
  calibration_source: "lab_calibrated",
  taw_mm_used: 165,
  ready_scene_count: 3,
  cloudy_scene_count: 1,
  peak_ndvi: 0.81,
  peak_ndvi_date: "2026-03-10",
  mean_ndvi: 0.62,
  integrated_ndvi: 18.2,
  peak_ndmi: 0.38,
  mean_ndmi: 0.29,
  spectral_20m_disclosed: true,
  applied_n_kg_ha: "120.00",
  applied_p2o5_kg_ha: "40.00",
  applied_k2o_kg_ha: "20.00",
  application_count: 3,
  scouting_event_count: 2,
  economics_by_currency: [
    {
      currency_code: "USD",
      direct_cost: "500.00",
      cost_per_ha: "250.00",
      gross_revenue: "2200.00",
      revenue_per_ha: "1100.00",
      net_margin: "1700.00",
      margin_per_ha: "850.00",
      breakeven_yield_t_ha: "1.2500",
      economics_status: "computed",
    },
  ],
  is_stale: false,
  method_version: "multi-season-analytics-v1.0",
  computed_at: "2027-01-01T10:00:00Z",
};

const SAMPLE_PROVENANCE: ProvenanceEnvelope = {
  data_kind: "satellite_derived",
  epistemic_badge: "ESTIMATED",
  source_name: "LoamGrid Multi-Season Analytics & Rollup Ledger",
  source_identifier: `farm:${FARM_ID}`,
  source_citation: "Contains modified Copernicus Sentinel data [2026].",
  retrieved_at: "2027-01-01T10:00:00Z",
  observed_at: { start: "2024-01-01T00:00:00Z", end: "2026-12-31T23:59:59Z" },
  method_name: "Farm multi-season analytics",
  method_version: "multi-season-analytics-v1.0",
  spatial_resolution_m: 20,
  resampling_method: "bilinear",
  uncertainty: {
    metric: "season_rollup_count",
    value: 1,
    unit: "parcel_seasons",
    valid_pixel_fraction: null,
    missing_days: null,
    notes: "Calibrated vs uncalibrated disclosed.",
  },
  assumptions: [],
  missing_inputs: [],
  advisory_boundary_note: "Decision-support summary only.",
};

function renderIntl(ui: React.ReactNode) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      <MethodologyProvider>{ui}</MethodologyProvider>
    </NextIntlClientProvider>,
  );
}

describe("Phase 20 Multi-Season Analytics UI", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("enforces connectNulls=false on every line option and distinguishes calibrated vs uncalibrated markers", () => {
    const yieldOpt = buildYieldWueChartOption(SAMPLE_SERIES, "metric", {
      yieldLabel: "Yield (t/ha)",
      wueLabel: "WUE (kg/m3)",
    });
    for (const s of yieldOpt.series as Array<{ type: string; connectNulls?: boolean; data?: unknown[] }>) {
      if (s.type === "line") {
        expect(s.connectNulls).toBe(false);
      }
    }
    const yieldSeriesData = (yieldOpt.series as Array<{ data: Array<{ symbol?: string; itemStyle?: { color?: string } } | null> }>)[0]!.data;
    // 2024 uncalibrated -> hollow circle
    expect(yieldSeriesData[0]?.symbol).toBe("circle");
    expect(yieldSeriesData[0]?.itemStyle?.color).toBe("#FFFFFF");
    // 2025 fallow -> explicit null gap
    expect(yieldSeriesData[1]).toBeNull();
    // 2026 calibrated -> solid diamond
    expect(yieldSeriesData[2]?.symbol).toBe("diamond");
    expect(yieldSeriesData[2]?.itemStyle?.color).toBe("#155734");

    const marginOpt = buildMarginTrendChartOption(SAMPLE_SERIES, "USD", {
      costLabel: "Cost/ha",
      revenueLabel: "Rev/ha",
      marginLabel: "Margin/ha",
    });
    for (const s of marginOpt.series as Array<{ type: string; connectNulls?: boolean; stack?: string }>) {
      expect(s.stack).toBeUndefined();
      if (s.type === "line") {
        expect(s.connectNulls).toBe(false);
      }
    }

    const canopyOpt = buildCanopyWaterChartOption(SAMPLE_SERIES, "metric", {
      ndviLabel: "Peak NDVI",
      precipLabel: "Precip",
      irrigationLabel: "Irrigation",
    });
    for (const s of canopyOpt.series as Array<{ type: string; connectNulls?: boolean }>) {
      if (s.type === "line") {
        expect(s.connectNulls).toBe(false);
      }
    }
  });

  it("renders currency switcher without blending INR and USD in YearOverYearTrendCharts", async () => {
    const user = userEvent.setup();
    const onSelectCurrency = vi.fn();

    renderIntl(
      <YearOverYearTrendCharts
        yearlySeries={SAMPLE_SERIES}
        availableCurrencies={["INR", "USD"]}
        selectedCurrency="INR"
        onSelectCurrency={onSelectCurrency}
        preferredUnits="metric"
      />,
    );

    expect(screen.getByText(/Solid diamond: Calibrated/i)).toBeInTheDocument();
    expect(screen.getByText(/Hollow circle: Uncalibrated/i)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "USD" }));
    expect(onSelectCurrency).toHaveBeenCalledWith("USD");
  });

  it("renders CropRotationMatrix consecutive same-crop streak observation badge", () => {
    const matrix: CropRotationMatrixData = {
      farm_id: FARM_ID,
      years: [2024, 2025, 2026],
      parcels_with_streak_count: 1,
      parcels: [
        {
          parcel_id: PARCEL_ID,
          parcel_code: "P-01",
          parcel_name: "North Bench",
          area_ha: "2.0000",
          seasons: [
            {
              season_id: "s1",
              season_year: 2024,
              crop_name: "Wheat",
              crop_slug: "wheat",
              crop_family: "cereal",
              yield_t_ha: "4.0000",
              calibration_status: "default_uncalibrated",
              taw_mm_used: 100,
            },
            {
              season_id: "s2",
              season_year: 2025,
              crop_name: "Wheat",
              crop_slug: "wheat",
              crop_family: "cereal",
              yield_t_ha: "4.2000",
              calibration_status: "default_uncalibrated",
              taw_mm_used: 100,
            },
            {
              season_id: "s3",
              season_year: 2026,
              crop_name: "Soybean",
              crop_slug: "soybean",
              crop_family: "legume",
              yield_t_ha: "3.1000",
              calibration_status: "calibrated",
              taw_mm_used: 165,
            },
          ],
          distinct_crop_count: 2,
          distinct_family_count: 2,
          consecutive_same_crop_count: 2,
          streaks: [
            {
              crop_slug: "wheat",
              crop_name: "Wheat",
              start_year: 2024,
              end_year: 2025,
              season_count: 2,
            },
          ],
          observations: [
            "Same crop (Wheat) recorded for 2 consecutive seasons — review rotation balance and soil health.",
          ],
        },
      ],
    };

    renderIntl(<CropRotationMatrix matrix={matrix} preferredUnits="metric" />);
    expect(screen.getByText(/1 parcel\(s\) with consecutive same-crop streak/i)).toBeInTheDocument();
    expect(screen.getByText(/2x Wheat/i)).toBeInTheDocument();
    expect(screen.getByText(/Same crop \(Wheat\) recorded for 2 consecutive seasons/i)).toBeInTheDocument();
    expect(screen.getByText("Legume")).toBeInTheDocument();
  });

  it("converts yield units to short tons/ac in SeasonRollupTable and includes season_rollups in ExportBuilderCard", () => {
    renderIntl(
      <SeasonRollupTable
        rollups={[SAMPLE_ROLLUP]}
        provenance={SAMPLE_PROVENANCE}
        status="ready"
        selectedCurrency="USD"
        preferredUnits="imperial"
      />,
    );
    // 5.5 / 2.2417023 = 2.45 short tons/ac
    expect(screen.getByText(/2\.45 short tons\/ac/i)).toBeInTheDocument();
    expect(screen.getByText(/Calibrated \(165 mm\)/i)).toBeInTheDocument();
    expect(screen.getByText(/\$850\.00/i)).toBeInTheDocument();

    renderIntl(
      <ExportBuilderCard
        farmId={FARM_ID}
        parcels={[]}
        canExport
        isSubmitting={false}
        onSubmit={vi.fn()}
      />,
    );
    expect(screen.getByLabelText(/Multi-Season Rollups/i)).toBeChecked();
  });

  it("keeps /methodology fallback in sync with multi-season-analytics-v1.0", () => {
    const match = FALLBACK_METHODOLOGY_DATA.formulas.find(
      (f) => f.method_version === "multi-season-analytics-v1.0",
    );
    expect(match).toBeDefined();
    expect(match?.id).toBe("multi_season_analytics");
  });

  it("renders stacked same-year double-crop pills cleanly inside CropRotationMatrix", () => {
    const doubleCropMatrix: CropRotationMatrixData = {
      farm_id: FARM_ID,
      years: [2026],
      parcels_with_streak_count: 0,
      parcels: [
        {
          parcel_id: PARCEL_ID,
          parcel_code: "P-01",
          parcel_name: "Irrigated Plot",
          area_ha: "2.0000",
          seasons: [
            {
              season_id: "kharif-2026",
              season_year: 2026,
              crop_name: "Cotton",
              crop_slug: "cotton",
              crop_family: "fiber",
              yield_t_ha: "3.2000",
              calibration_status: "default_uncalibrated",
              taw_mm_used: 100,
            },
            {
              season_id: "rabi-2026",
              season_year: 2026,
              crop_name: "Winter Wheat",
              crop_slug: "winter_wheat",
              crop_family: "cereal",
              yield_t_ha: "5.1000",
              calibration_status: "calibrated",
              taw_mm_used: 165,
            },
          ],
          distinct_crop_count: 2,
          distinct_family_count: 2,
          consecutive_same_crop_count: 0,
          streaks: [],
          observations: [],
        },
      ],
    };

    renderIntl(<CropRotationMatrix matrix={doubleCropMatrix} preferredUnits="metric" />);
    expect(screen.getByText("Cotton")).toBeInTheDocument();
    expect(screen.getByText("Winter Wheat")).toBeInTheDocument();
    expect(screen.getByText("Fiber")).toBeInTheDocument();
    expect(screen.getByText("Cereal")).toBeInTheDocument();
  });

  it("converts chart yield axis to short tons/ac when preferredUnits is imperial", () => {
    const impOpt = buildYieldWueChartOption(SAMPLE_SERIES, "imperial", {
      yieldLabel: "Yield (short tons/ac)",
      wueLabel: "WUE (kg/m3)",
    });
    const yAxes = impOpt.yAxis as Array<{ name?: string }>;
    expect(yAxes[0]?.name).toBe("tons/ac");
    const firstYieldPt = (impOpt.series as Array<{ data: Array<{ value: number } | null> }>)[0]!.data[0]!;
    // 4.0 / 2.2417023 = 1.784
    expect(firstYieldPt.value).toBeCloseTo(1.784, 2);
  });
});
