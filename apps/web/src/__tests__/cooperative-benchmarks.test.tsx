// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import {
  apiClient,
  type BenchmarkCohortsListResponse,
  type BenchmarkCompareResponse,
  type BenchmarkOptInResponse,
} from "@/lib/api/client";
import { MethodologyProvider } from "@/components/methodology/MethodologyDrawer";
import { FALLBACK_METHODOLOGY_DATA } from "@/components/methodology/MethodologyPublicPage";
import { BenchmarkConsentCard } from "@/components/research/BenchmarkConsentCard";
import { CooperativeBenchmarksPanel } from "@/components/research/CooperativeBenchmarksPanel";

const FARM_ID = "11111111-1111-4111-8111-111111111111";
const USER_ID = "44444444-4444-4444-8444-444444444444";

function makeOptIn(overrides: Partial<BenchmarkOptInResponse> = {}): BenchmarkOptInResponse {
  return {
    farm_id: FARM_ID,
    country_code: "IN",
    is_opted_in: false,
    region_code: "IN-GJ",
    share_yield: true,
    share_water_efficiency: true,
    share_nutrients: true,
    share_economics: false,
    consent_version: "benchmark-consent-v1.0",
    opted_in_by_user_id: null,
    opted_in_at: null,
    revoked_by_user_id: null,
    revoked_at: null,
    consent_terms: [],
    ...overrides,
  };
}

function makeCohorts(isOptedIn: boolean): BenchmarkCohortsListResponse {
  return {
    farm_id: FARM_ID,
    country_code: "IN",
    default_region_code: "IN-GJ",
    is_opted_in: isOptedIn,
    share_economics: true,
    items: [
      {
        crop_slug: "winter_wheat",
        crop_label: "Winter Wheat",
        season_year: 2026,
        region_code: "IN-GJ",
        regional_cohort_available: isOptedIn,
        regional_cohort_size_band: isOptedIn ? "5-9 farms" : null,
        national_cohort_available: isOptedIn,
        national_cohort_size_band: isOptedIn ? "10-24 farms" : null,
        currency_codes: ["INR", "USD"],
      },
    ],
  };
}

function makeCompare(scope: "regional" | "national", currency: string): BenchmarkCompareResponse {
  return {
    data: {
      farm_id: FARM_ID,
      status: "ready",
      country_code: "IN",
      scope,
      resolved_region_code: scope === "regional" ? "IN-GJ" : "NATIONAL",
      crop_slug: "winter_wheat",
      season_year: 2026,
      selected_currency_code: currency,
      available_currency_codes: ["INR", "USD"],
      is_opted_in: true,
      share_economics: true,
      metrics: [
        {
          metric_code: "yield_t_ha",
          metric_label: "Harvest Yield",
          category: "yield",
          is_monetary: false,
          status: scope === "regional" ? "insufficient_inputs" : "ready",
          reason: scope === "regional" ? "cohort_too_small" : null,
          epistemic_badge: scope === "regional" ? "INSUFFICIENT_INPUTS" : "MEASURED",
          data_kind: "observed",
          unit: "t/ha",
          currency_code: "N/A",
          farm_value: "5.2000",
          p25: scope === "regional" ? null : "4.0000",
          p50: scope === "regional" ? null : "5.0000",
          p75: scope === "regional" ? null : "6.0000",
          iqr: scope === "regional" ? null : "2.0000",
          cohort_size_band: scope === "regional" ? null : "10-24 farms",
          farm_quartile_band: scope === "regional" ? null : "p50_to_p75",
          calibrated_farm_fraction: scope === "regional" ? null : 0.4,
          national_fallback_available: scope === "regional",
          computed_at: scope === "regional" ? null : "2026-12-31T10:00:00Z",
        },
        {
          metric_code: "cost_per_ha",
          metric_label: "Direct Cost / ha",
          category: "economics",
          is_monetary: true,
          status: currency === "INR" ? "ready" : "insufficient_inputs",
          reason: currency === "INR" ? null : "cohort_too_small",
          epistemic_badge: currency === "INR" ? "MEASURED" : "INSUFFICIENT_INPUTS",
          data_kind: "observed",
          unit: `${currency}/ha`,
          currency_code: currency,
          farm_value: currency === "INR" ? "2500.0000" : null,
          p25: currency === "INR" ? "2000.0000" : null,
          p50: currency === "INR" ? "2400.0000" : null,
          p75: currency === "INR" ? "3000.0000" : null,
          iqr: currency === "INR" ? "1000.0000" : null,
          cohort_size_band: currency === "INR" ? "5-9 farms" : null,
          farm_quartile_band: currency === "INR" ? "p50_to_p75" : null,
          calibrated_farm_fraction: currency === "INR" ? 0.5 : null,
          national_fallback_available: false,
          computed_at: currency === "INR" ? "2026-12-31T10:00:00Z" : null,
        },
      ],
    },
    provenance: {
      data_kind: "observed",
      epistemic_badge: "ESTIMATED",
      source_name: "LoamGrid Cooperative Benchmarking Engine",
      source_identifier: "benchmark:IN:IN-GJ:winter_wheat:2026",
      source_citation: "Anonymous k >= 5 cooperative cohort quartiles (LoamGrid).",
      retrieved_at: "2026-12-31T10:00:00Z",
      observed_at: "2026-12-31T10:00:00Z",
      method_name: "Continuous Decimal Cohort Quartiles",
      method_version: "cooperative-benchmark-v1.0",
      spatial_resolution_m: null,
      resampling_method: null,
      uncertainty: {
        metric: "iqr_and_k_anonymity",
        value: 5,
        unit: "min_distinct_farms",
        valid_pixel_fraction: null,
        missing_days: null,
        notes: "Quartiles only",
      },
      assumptions: [],
      missing_inputs: [],
      advisory_boundary_note: "Observational peer summaries only.",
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

describe("Phase 19 Privacy-Preserving Cooperative Benchmarks UI", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders BenchmarkConsentCard read-only for researcher/farmer and allows admin opt-in + ConfirmDialog revocation", async () => {
    const user = userEvent.setup();
    const onUpdated = vi.fn();

    const { rerender } = renderIntl(
      <BenchmarkConsentCard
        farmId={FARM_ID}
        optIn={makeOptIn({ is_opted_in: false })}
        canManageFarm={false}
        userRole="researcher"
        onConsentUpdated={onUpdated}
      />,
    );

    expect(screen.getByText(/Only a farm administrator can change cooperative opt-in settings/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Opt in & save consent/i })).not.toBeInTheDocument();

    // Admin sees form with share_economics unchecked by default
    const putSpy = vi.spyOn(apiClient, "PUT").mockResolvedValue({
      data: makeOptIn({ is_opted_in: true }),
      response: new Response(null, { status: 200 }),
    } as never);
    const postSpy = vi.spyOn(apiClient, "POST").mockResolvedValue({
      data: {
        farm_id: FARM_ID,
        is_opted_in: false,
        share_economics: false,
        revoked_at: "2026-12-31T10:05:00Z",
        revoked_by_user_id: USER_ID,
        cohorts_recomputed: 0,
        cohorts_pruned_under_k5: 2,
      },
      response: new Response(null, { status: 200 }),
    } as never);

    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <MethodologyProvider>
          <BenchmarkConsentCard
            farmId={FARM_ID}
            optIn={makeOptIn({ is_opted_in: false })}
            canManageFarm={true}
            userRole="admin"
            onConsentUpdated={onUpdated}
          />
        </MethodologyProvider>
      </NextIntlClientProvider>,
    );

    const econCheckbox = screen.getByLabelText(/Operational Economics/i);
    expect(econCheckbox).not.toBeChecked();

    await user.click(screen.getByRole("button", { name: /Opt in & save consent/i }));
    await waitFor(() => {
      expect(putSpy).toHaveBeenCalledTimes(1);
    });

    // When opted in, admin can open consent settings and trigger instant Revoke ConfirmDialog
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <MethodologyProvider>
          <BenchmarkConsentCard
            farmId={FARM_ID}
            optIn={makeOptIn({ is_opted_in: true })}
            canManageFarm={true}
            userRole="admin"
            onConsentUpdated={onUpdated}
          />
        </MethodologyProvider>
      </NextIntlClientProvider>,
    );

    await user.click(screen.getByRole("button", { name: /Revoke participation immediately/i }));

    const dialog = screen.getByRole("dialog");
    expect(
      within(dialog).getByText(/cohort dropping below 5 distinct farms will be deleted/i),
    ).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: /Revoke immediately/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText(/Participation revoked immediately \(2 sub-5-farm cohort\(s\) removed\)/i)).toBeInTheDocument();
    });
  });

  it("renders opt_in_required state, then cohort_too_small -> National fallback and currency selector with zero min/max", async () => {
    const user = userEvent.setup();
    let optedIn = false;

    vi.spyOn(apiClient, "GET").mockImplementation(async (path, opts) => {
      if (path === "/api/v1/farms/{farm_id}/benchmark-opt-in") {
        return {
          data: makeOptIn({ is_opted_in: optedIn }),
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/farms/{farm_id}/benchmarks/cohorts") {
        return {
          data: makeCohorts(optedIn),
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/farms/{farm_id}/benchmarks/compare") {
        const query = (opts as { params?: { query?: { scope?: "regional" | "national"; currency_code?: string } } })?.params?.query;
        return {
          data: makeCompare(query?.scope ?? "regional", query?.currency_code ?? "INR"),
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return { data: null, response: new Response(null, { status: 404 }) } as never;
    });

    const { rerender } = renderIntl(
      <CooperativeBenchmarksPanel
        farmId={FARM_ID}
        canManageFarm={true}
        userRole="admin"
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(/Reciprocal opt-in required/i)).toBeInTheDocument();
    });

    // Opted in -> sees regional cohort_too_small + 1-click Switch to National cohort + INR/USD currency selector
    optedIn = true;
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <MethodologyProvider>
          <CooperativeBenchmarksPanel
            key="opted-in"
            farmId={FARM_ID}
            canManageFarm={true}
            userRole="admin"
          />
        </MethodologyProvider>
      </NextIntlClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Fewer than 5 opted-in farms in this cohort/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Switch to National cohort/i }));

    await waitFor(() => {
      expect(screen.getAllByText(/10-24 farms/i).length).toBeGreaterThanOrEqual(1);
    });

    // Switch currency from INR to USD -> USD is suppressed cleanly without blending
    const currencySelect = screen.getByLabelText(/Economics currency/i);
    await user.selectOptions(currencySelect, "USD");
    await waitFor(() => {
      expect(screen.getByText(/Fewer than 5 opted-in farms in this cohort/i)).toBeInTheDocument();
    });

    // Strictly zero min/max columns or metric labels
    expect(screen.queryByRole("columnheader", { name: /^Min$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: /^Max$/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/^Min:/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/^Max:/i)).not.toBeInTheDocument();
    expect(screen.getByText(/LoamGrid Cooperative Benchmarking Engine/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Method$/i }));
    expect(screen.getByText(/cooperative-benchmark-v1\.0/i)).toBeInTheDocument();
  });

  it("includes cooperative-benchmark-v1.0 in /methodology bundled fallback snapshot", () => {
    const match = FALLBACK_METHODOLOGY_DATA.formulas.find(
      (f) => f.id === "cooperative_benchmarks",
    );
    expect(match).toBeDefined();
    expect(match?.method_version).toBe("cooperative-benchmark-v1.0");
    expect(
      match?.assumptions?.some((a) => a.includes("BENCHMARK_REOPTIN_COOLDOWN_HOURS")),
    ).toBe(true);
    expect(
      match?.assumptions?.some((a) => a.includes("Complementary Regional-vs-National suppression")),
    ).toBe(true);
  });

  it("displays 429 re-opt-in cooldown error cleanly inside BenchmarkConsentCard", async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, "PUT").mockResolvedValue({
      error: {
        error: {
          code: "rate_limited",
          message:
            "Cooperative benchmarking re-opt-in is limited for 24 hours after revocation to prevent cohort probing.",
          request_id: "req-cooldown-429",
          details: { reason: "benchmark_reoptin_cooldown", cooldown_hours: 24 },
        },
      },
      response: new Response(null, { status: 429 }),
    } as never);

    renderIntl(
      <BenchmarkConsentCard
        farmId={FARM_ID}
        optIn={makeOptIn({ is_opted_in: false })}
        canManageFarm={true}
        userRole="admin"
        onConsentUpdated={vi.fn()}
      />,
    );

    await user.click(screen.getByRole("button", { name: /Opt in & save consent/i }));
    await waitFor(() => {
      expect(
        screen.getByText(/re-opt-in is limited for 24 hours after revocation/i),
      ).toBeInTheDocument();
    });
  });

  it("preserves inline save and revocation confirmation alerts across CooperativeBenchmarksPanel refresh", async () => {
    const user = userEvent.setup();
    let optedIn = false;

    vi.spyOn(apiClient, "GET").mockImplementation(async (path) => {
      if (path === "/api/v1/farms/{farm_id}/benchmark-opt-in") {
        return {
          data: makeOptIn({ is_opted_in: optedIn }),
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/farms/{farm_id}/benchmarks/cohorts") {
        return {
          data: makeCohorts(optedIn),
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/farms/{farm_id}/benchmarks/compare") {
        return {
          data: makeCompare("regional", "INR"),
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return { data: null, response: new Response(null, { status: 404 }) } as never;
    });

    vi.spyOn(apiClient, "PUT").mockImplementation(async () => {
      optedIn = true;
      return {
        data: makeOptIn({ is_opted_in: true }),
        response: new Response(null, { status: 200 }),
      } as never;
    });

    vi.spyOn(apiClient, "POST").mockImplementation(async () => {
      optedIn = false;
      return {
        data: {
          farm_id: FARM_ID,
          is_opted_in: false,
          share_economics: false,
          revoked_at: "2026-12-31T10:05:00Z",
          revoked_by_user_id: USER_ID,
          cohorts_recomputed: 0,
          cohorts_pruned_under_k5: 1,
        },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    renderIntl(
      <CooperativeBenchmarksPanel
        farmId={FARM_ID}
        canManageFarm={true}
        userRole="admin"
      />,
    );

    await waitFor(() => {
      expect(screen.getByText(/Reciprocal opt-in required/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Opt in & save consent/i }));
    await waitFor(() => {
      expect(
        screen.getByText(/Consent settings saved and cohorts recomputed synchronously/i),
      ).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Revoke participation immediately/i }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: /Revoke immediately/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/Participation revoked immediately \(1 sub-5-farm cohort\(s\) removed\)/i),
      ).toBeInTheDocument();
      expect(screen.getByText(/Reciprocal opt-in required/i)).toBeInTheDocument();
    });
  });
});
