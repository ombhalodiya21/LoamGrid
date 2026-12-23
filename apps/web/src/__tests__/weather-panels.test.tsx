// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import type {
  DiseaseScreeningResponse,
  GddResponse,
  SprayWindowsResponse,
  WaterBalanceResponse,
} from "@/lib/api/client";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import { DiseaseScreeningCard } from "@/components/weather/DiseaseScreeningCard";
import { GddPhenologyCard } from "@/components/weather/GddPhenologyCard";
import { SprayWindowTimeline } from "@/components/weather/SprayWindowTimeline";
import { WaterBalancePanel } from "@/components/weather/WaterBalancePanel";
import { DataPanel } from "@/components/epistemic/DataPanel";

const PARCEL_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";

function makeProvenance(overrides: Partial<ProvenanceEnvelope> = {}): ProvenanceEnvelope {
  return {
    data_kind: "forecast",
    epistemic_badge: "ESTIMATED",
    source_name: "Open-Meteo Weather Forecast",
    source_identifier: "open-meteo-forecast:+22.305,+70.805",
    source_citation: "Weather data by Open-Meteo.com (https://open-meteo.com/), CC BY 4.0.",
    retrieved_at: "2026-12-23T06:00:00Z",
    observed_at: { start: "2026-12-23T00:00:00Z", end: "2026-12-25T00:00:00Z" },
    method_name: "FAO-56 Penman-Monteith",
    method_version: "fao56-water-balance-v1.0",
    spatial_resolution_m: 11000,
    resampling_method: "nearest_grid_cell",
    uncertainty: {
      metric: "missing_days",
      value: 0,
      unit: "days",
      valid_pixel_fraction: null,
      missing_days: 0,
      notes: "Test note",
    },
    assumptions: ["Test assumption"],
    missing_inputs: [],
    advisory_boundary_note: "Decision-support estimate only.",
    ...overrides,
  };
}

const SAMPLE_SPRAY: SprayWindowsResponse = {
  data: {
    parcel_id: PARCEL_ID,
    timezone: "Asia/Kolkata",
    status: "ready",
    is_stale_cache: false,
    go_hours: 1,
    caution_hours: 1,
    avoid_hours: 1,
    unavailable_hours: 0,
    thresholds: {
      wind_go_max_kmh: 15,
      wind_avoid_kmh: 22,
      gust_go_max_kmh: 22,
      gust_avoid_kmh: 28,
      precip_prob_caution_pct: 20,
      precip_prob_avoid_pct: 35,
      precip_mm_avoid: 0.2,
      delta_t_min_avoid_c: 1,
      delta_t_min_go_c: 2,
      delta_t_max_go_c: 8,
      delta_t_max_avoid_c: 10,
    },
    hours: [
      {
        observed_at: "2026-12-23T06:00:00Z",
        local_time_label: "2026-12-23 11:30",
        status: "go",
        temp_c: 20.0,
        rh_pct: 60.0,
        wet_bulb_c: 15.0,
        delta_t_c: 5.0,
        wind_10m_kmh: 10.0,
        wind_gust_10m_kmh: 16.0,
        precip_mm: 0.0,
        precip_prob_pct: 5.0,
        reasons: ["all_thresholds_within_go_bounds"],
      },
      {
        observed_at: "2026-12-23T07:00:00Z",
        local_time_label: "2026-12-23 12:30",
        status: "caution",
        temp_c: 24.0,
        rh_pct: 55.0,
        wet_bulb_c: 17.5,
        delta_t_c: 6.5,
        wind_10m_kmh: 18.0,
        wind_gust_10m_kmh: 24.0,
        precip_mm: 0.0,
        precip_prob_pct: 15.0,
        reasons: ["wind_above_15_kmh"],
      },
      {
        observed_at: "2026-12-23T08:00:00Z",
        local_time_label: "2026-12-23 13:30",
        status: "avoid",
        temp_c: 32.0,
        rh_pct: 20.0,
        wet_bulb_c: 16.0,
        delta_t_c: 16.0,
        wind_10m_kmh: 26.0,
        wind_gust_10m_kmh: 34.0,
        precip_mm: 0.0,
        precip_prob_pct: 10.0,
        reasons: ["wind_gust_exceeds_28_kmh", "delta_t_above_10c_evaporation_risk"],
      },
    ],
  },
  provenance: makeProvenance({ method_version: "spray-delta-t-v1.0" }),
};

const SAMPLE_WB_COMPUTED: WaterBalanceResponse = {
  data: {
    parcel_id: PARCEL_ID,
    season_id: "11111111-1111-4111-8111-111111111111",
    season_year: 2026,
    crop_name: "Winter Wheat",
    sowing_date: "2026-11-15",
    status: "computed",
    is_stale_cache: false,
    total_et0_mm: 25.4,
    total_etc_mm: 12.7,
    total_precip_mm: 5.0,
    total_effective_precip_mm: 4.0,
    latest_cumulative_deficit_mm: 8.7,
    current_crop_stage: "development",
    missing_inputs: [],
    days: [
      {
        balance_date: "2026-12-22",
        weather_data_kind: "reanalysis",
        weather_provider: "open_meteo",
        et0_mm: 3.5,
        kc: 0.45,
        etc_mm: 1.58,
        crop_stage: "development",
        precip_mm: 0.0,
        effective_precip_mm: 0.0,
        irrigation_mm: 0.0,
        daily_balance_mm: -1.58,
        cumulative_deficit_mm: 1.58,
        status: "computed",
        missing_inputs: [],
      },
    ],
  },
  provenance: makeProvenance({ data_kind: "reanalysis" }),
};

const SAMPLE_GDD: GddResponse = {
  data: {
    parcel_id: PARCEL_ID,
    season_id: "11111111-1111-4111-8111-111111111111",
    crop_name: "Winter Wheat",
    sowing_date: "2026-11-15",
    status: "computed",
    is_stale_cache: false,
    total_gdd: 450.0,
    base_temp_c: 4.0,
    upper_temp_c: 30.0,
    current_crop_stage: "development",
    observed_days: 28,
    missing_days: 2,
    missing_inputs: [],
    days: [
      {
        local_date: "2026-12-22",
        tmin_c: 10.0,
        tmax_c: 24.0,
        gdd_daily: 13.0,
        gdd_cumulative: 450.0,
        is_missing: false,
      },
    ],
  },
  provenance: makeProvenance({
    data_kind: "reanalysis",
    method_version: "gdd-capped-v1.0",
    uncertainty: {
      metric: "missing_days",
      value: 2,
      unit: "days",
      valid_pixel_fraction: null,
      missing_days: 2,
      notes: "2 missing days",
    },
  }),
};

const SAMPLE_DISEASE: DiseaseScreeningResponse = {
  data: {
    parcel_id: PARCEL_ID,
    risk_level: "moderate",
    matched_hours: 8,
    evaluated_hours: 48,
    precip_48h_mm: 12.7,
    thresholds_used: { fungal_rh_min_pct: 85 },
    rules: [
      {
        rule_id: "foliar_fungal_humidity_window",
        label: "Warm high-humidity canopy window (RH >= 85%, 15-28 C)",
        triggered: true,
        observed_value: 8,
        threshold_summary: "Moderate >= 6h, Elevated >= 14h",
      },
    ],
    disclaimer:
      "Uncalibrated regional weather screening rule — indicates conditions worth scouting, not a validated disease forecast or diagnosis.",
    is_stale_cache: false,
  },
  provenance: makeProvenance({
    epistemic_badge: "PROVISIONAL",
    method_version: "disease-screen-v1.0",
  }),
};

function renderIntl(ui: React.ReactNode) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      {ui}
    </NextIntlClientProvider>,
  );
}

describe("Phase 8 Daylight Weather Panels", () => {
  it("renders SprayWindowTimeline, WaterBalancePanel, GddPhenologyCard, and DiseaseScreeningCard in Metric and Imperial units", async () => {
    const user = userEvent.setup();

    const { rerender } = renderIntl(
      <div>
        <SprayWindowTimeline
          response={SAMPLE_SPRAY}
          isLoading={false}
          error={null}
          preferredUnits="metric"
        />
        <WaterBalancePanel
          response={SAMPLE_WB_COMPUTED}
          isLoading={false}
          error={null}
          preferredUnits="metric"
        />
        <GddPhenologyCard
          response={SAMPLE_GDD}
          isLoading={false}
          error={null}
          preferredUnits="metric"
        />
        <DiseaseScreeningCard
          response={SAMPLE_DISEASE}
          isLoading={false}
          error={null}
          preferredUnits="metric"
        />
      </div>,
    );

    // Metric assertions
    expect(screen.getByText(/20\.0 °C/)).toBeInTheDocument();
    expect(screen.getByText(/10\.0 km\/h/)).toBeInTheDocument();
    expect(screen.getByText(/25\.4 mm/)).toBeInTheDocument();
    expect(screen.getByText(/450 °C-d/)).toBeInTheDocument();
    expect(screen.getByText(/Missing days: 2/i)).toBeInTheDocument();
    expect(screen.getAllByText("PROVISIONAL").length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText(/not a validated disease forecast or diagnosis/i),
    ).toBeInTheDocument();

    // Select avoid hour -> shows exact failing rule reasons
    await user.click(screen.getByRole("option", { name: /13:30 Avoid/i }));
    expect(screen.getByText(/Wind gusts exceed Avoid limit/i)).toBeInTheDocument();
    expect(screen.getByText(/Delta-T above 10 C/i)).toBeInTheDocument();

    // Switch to Imperial units
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <div>
          <SprayWindowTimeline
            response={SAMPLE_SPRAY}
            isLoading={false}
            error={null}
            preferredUnits="imperial"
          />
          <WaterBalancePanel
            response={SAMPLE_WB_COMPUTED}
            isLoading={false}
            error={null}
            preferredUnits="imperial"
          />
          <GddPhenologyCard
            response={SAMPLE_GDD}
            isLoading={false}
            error={null}
            preferredUnits="imperial"
          />
          <DiseaseScreeningCard
            response={SAMPLE_DISEASE}
            isLoading={false}
            error={null}
            preferredUnits="imperial"
          />
        </div>
      </NextIntlClientProvider>,
    );

    // 32.0 C -> 89.6 F, 26.0 km/h -> 16.2 mph, 25.4 mm -> 1.00 in, 450 C-d -> 810 F-d
    expect(screen.getByText(/89\.6 °F/)).toBeInTheDocument();
    expect(screen.getByText(/16\.2 mph/)).toBeInTheDocument();
    expect(screen.getByText(/1\.00 in/)).toBeInTheDocument();
    expect(screen.getByText(/810 °F-d/)).toBeInTheDocument();
  });

  it("renders INSUFFICIENT_INPUTS CTA jumping to Seasons, stale cache banner, and provider_unavailable state", async () => {
    const user = userEvent.setup();
    const onJumpToSeasons = vi.fn();
    const onRetry = vi.fn();

    const insufficientWb: WaterBalanceResponse = {
      data: {
        parcel_id: PARCEL_ID,
        season_id: null,
        season_year: null,
        crop_name: null,
        sowing_date: null,
        status: "insufficient_inputs",
        is_stale_cache: false,
        total_et0_mm: 18.2,
        total_etc_mm: null,
        total_precip_mm: null,
        total_effective_precip_mm: null,
        latest_cumulative_deficit_mm: null,
        current_crop_stage: null,
        missing_inputs: ["season.sowing_date", "season.crop_preset"],
        days: [],
      },
      provenance: makeProvenance({
        epistemic_badge: "INSUFFICIENT_INPUTS",
        missing_inputs: ["season.sowing_date", "season.crop_preset"],
      }),
    };

    const staleWb: WaterBalanceResponse = {
      ...SAMPLE_WB_COMPUTED,
      data: { ...SAMPLE_WB_COMPUTED.data, is_stale_cache: true },
    };

    const { rerender } = renderIntl(
      <WaterBalancePanel
        response={insufficientWb}
        isLoading={false}
        error={null}
        preferredUnits="metric"
        onJumpToSeasons={onJumpToSeasons}
      />,
    );

    expect(screen.getAllByText("INSUFFICIENT INPUTS").length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText(/Water balance paused — add sowing date and FAO-56 crop preset/i),
    ).toBeInTheDocument();
    expect(screen.getByText("season.sowing_date")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Configure in Seasons/i }));
    expect(onJumpToSeasons).toHaveBeenCalledTimes(1);

    // Stale cache banner
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <WaterBalancePanel
          response={staleWb}
          isLoading={false}
          error={null}
          preferredUnits="metric"
          onRetry={onRetry}
        />
      </NextIntlClientProvider>,
    );
    expect(screen.getByText(/Showing cached data from/i)).toBeInTheDocument();

    // provider_unavailable DataPanel state
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <DataPanel status="provider_unavailable" onRetry={onRetry} />
      </NextIntlClientProvider>,
    );
    expect(screen.getByText(/Upstream provider temporarily unavailable/i)).toBeInTheDocument();
  });

  it("renders calm pre_sowing state on WaterBalancePanel and GddPhenologyCard without errors", () => {
    const preSowingWb: WaterBalanceResponse = {
      data: {
        parcel_id: PARCEL_ID,
        season_id: "11111111-1111-4111-8111-111111111111",
        season_year: 2027,
        crop_name: "Winter Wheat",
        sowing_date: "2027-01-15",
        status: "pre_sowing",
        is_stale_cache: false,
        current_crop_stage: "pre_sowing",
        missing_inputs: [],
        days: [],
      },
      provenance: makeProvenance({ data_kind: "reanalysis" }),
    };

    const preSowingGdd: GddResponse = {
      data: {
        parcel_id: PARCEL_ID,
        season_id: "11111111-1111-4111-8111-111111111111",
        crop_name: "Winter Wheat",
        sowing_date: "2027-01-15",
        status: "pre_sowing",
        is_stale_cache: false,
        total_gdd: null,
        base_temp_c: 4.0,
        upper_temp_c: 30.0,
        current_crop_stage: "pre_sowing",
        observed_days: 0,
        missing_days: 0,
        missing_inputs: [],
        days: [],
      },
      provenance: makeProvenance({ data_kind: "reanalysis", method_version: "gdd-capped-v1.0" }),
    };

    renderIntl(
      <div>
        <WaterBalancePanel
          response={preSowingWb}
          isLoading={false}
          error={null}
          preferredUnits="metric"
        />
        <GddPhenologyCard
          response={preSowingGdd}
          isLoading={false}
          error={null}
          preferredUnits="metric"
        />
      </div>,
    );

    expect(screen.getAllByText(/Planned season — pre-sowing/i)).toHaveLength(2);
    expect(screen.getAllByText(/2027-01-15/).length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByText("INSUFFICIENT INPUTS")).not.toBeInTheDocument();
  });
});
