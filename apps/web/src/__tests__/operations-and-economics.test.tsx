// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import {
  apiClient,
  type ApplicationLogSchema,
  type AppliedNutrientsResponse,
  type CropPresetSummary,
  type FarmEconomicsResponse,
  type InputCatalogItemSchema,
  type InventoryLotSchema,
  type ParcelSummary,
} from "@/lib/api/client";
import { AuthProvider } from "@/lib/auth/auth-context";
import { FarmProvider } from "@/lib/workspace/farm-context";
import { getFarmPermissions } from "@/lib/workspace/permissions";
import { MethodologyProvider } from "@/components/methodology/MethodologyDrawer";
import { ApplicationLogPanel } from "@/components/operations/ApplicationLogPanel";
import { InputCatalogPanel } from "@/components/operations/InputCatalogPanel";
import { SeasonEconomicsCard } from "@/components/operations/SeasonEconomicsCard";
import { NutrientBalanceCard } from "@/components/soil/NutrientBalanceCard";
import { ParcelOperationsTab } from "@/components/operations/ParcelOperationsTab";
import { AppLeftRail } from "@/components/workspace/AppLeftRail";
import SettingsHubPage from "@/app/app/settings/page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/app/operations",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

const FARM_ID = "11111111-1111-4111-8111-111111111111";
const PARCEL_ID = "22222222-2222-4222-8222-222222222222";
const CATALOG_ID = "33333333-3333-4333-8333-333333333333";
const LOT_ID = "44444444-4444-4444-8444-444444444444";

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
  area_ha: 2.0,
  perimeter_m: 600,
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

const SAMPLE_CATALOG_SPRAY: InputCatalogItemSchema = {
  id: CATALOG_ID,
  farm_id: FARM_ID,
  name: "Azoxystrobin 250 SC",
  category: "crop_protection",
  brand: "FieldShield",
  active_ingredient: "Azoxystrobin",
  unit: "l",
  n_pct: null,
  p2o5_pct: null,
  k2o_pct: null,
  phi_days: 14,
  rei_hours: 12,
  notes: null,
  created_by_user_id: null,
  created_at: "2026-06-01T00:00:00Z",
  updated_at: "2026-06-01T00:00:00Z",
};

const SAMPLE_LOT: InventoryLotSchema = {
  id: LOT_ID,
  farm_id: FARM_ID,
  input_item_id: CATALOG_ID,
  input_item_name: "Azoxystrobin 250 SC",
  input_item_category: "crop_protection",
  input_item_unit: "l",
  batch_code: "AZO-2026",
  supplier_name: "Coop Supply",
  quantity_initial: "20.0000",
  quantity_remaining: "15.0000",
  unit_cost: "40.0000",
  currency_code: "USD",
  purchased_at: "2026-06-01",
  expires_at: null,
  notes: null,
  created_by_user_id: null,
  created_at: "2026-06-01T00:00:00Z",
  updated_at: "2026-06-01T00:00:00Z",
};

const SAMPLE_APP: ApplicationLogSchema = {
  id: "55555555-5555-4555-8555-555555555555",
  farm_id: FARM_ID,
  parcel_id: PARCEL_ID,
  parcel_name: "North Block",
  season_id: null,
  operation_type: "spraying",
  input_item_id: CATALOG_ID,
  input_item_name: "Azoxystrobin 250 SC",
  inventory_lot_id: LOT_ID,
  inventory_batch_code: "AZO-2026",
  applied_at: "2026-06-10T08:00:00Z",
  applied_local_date: "2026-06-10",
  quantity_total: "2.0000",
  unit: "l",
  area_treated_ha: "2.0000",
  rate_per_ha: "1.0000",
  irrigation_mm: null,
  earliest_safe_harvest_date: "2026-06-24",
  earliest_reentry_at: "2026-06-10T20:00:00Z",
  safety_interval_disclaimer:
    "Informational interval computed from user-entered product label values.",
  lot_deducted_quantity: "2.0000",
  auto_cost_entry_id: "66666666-6666-4666-8666-666666666666",
  weather_snapshot_note: null,
  notes: null,
  created_by_user_id: null,
  created_at: "2026-06-10T08:00:00Z",
  updated_at: "2026-06-10T08:00:00Z",
};

function renderWithIntl(ui: React.ReactElement) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      <MethodologyProvider>{ui}</MethodologyProvider>
    </NextIntlClientProvider>,
  );
}

describe("Phase 13 Operations, Inventory, Economics & NPK Bridge", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("ApplicationLogPanel previews irrigation_mm, stock remaining, PHI/REI pills, and restore copy", async () => {
    const user = userEvent.setup();

    renderWithIntl(
      <ApplicationLogPanel
        parcels={[SAMPLE_PARCEL]}
        catalogItems={[SAMPLE_CATALOG_SPRAY]}
        lots={[SAMPLE_LOT]}
        applications={[SAMPLE_APP]}
        canWriteOperations={true}
        onChanged={vi.fn()}
      />,
    );

    // Existing row shows PHI & REI badges
    expect(screen.getByText(/Safe harvest after 2026-06-24/i)).toBeInTheDocument();
    expect(screen.getByText(/Re-entry after 2026-06-10 20:00:00 UTC/i)).toBeInTheDocument();

    // Archive confirmation explicitly mentions stock restoration
    await user.click(screen.getByRole("button", { name: /Archive/i }));
    expect(
      await screen.findByText(/Stock deducted from inventory lot will be restored/i),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Cancel/i }));

    // Open log application dialog and test live irrigation_mm + lot stock preview
    await user.click(screen.getByRole("button", { name: /Log application/i }));
    const dialog = screen.getByRole("dialog");
    const opSelect = within(dialog).getByLabelText(/Operation type/i);
    await user.selectOptions(opSelect, "irrigation");
    await user.selectOptions(within(dialog).getByLabelText(/^Unit$/i), "m3");
    await user.type(within(dialog).getByLabelText(/Total quantity/i), "500");

    // 500 m3 over 2.0 ha = 25.0 mm
    expect(
      await within(dialog).findByText(/Will add 25\.0 mm to FAO-56 water balance/i),
    ).toBeInTheDocument();

    // Switch to spraying with lot -> shows remaining stock & auto-cost preview
    await user.selectOptions(opSelect, "spraying");
    await user.selectOptions(within(dialog).getByLabelText(/Draw from inventory lot/i), LOT_ID);
    expect(await within(dialog).findByText(/Remaining: 15\.00 L/i)).toBeInTheDocument();

    const qtyInput = within(dialog).getByLabelText(/Total quantity/i);
    await user.clear(qtyInput);
    await user.type(qtyInput, "2");
    expect(await within(dialog).findByText(/Auto-cost preview: \$80\.00/i)).toBeInTheDocument();
  });

  it("SeasonEconomicsCard renders INSUFFICIENT_INPUTS, multi-currency tabs, and Imperial yield", async () => {
    const user = userEvent.setup();
    const econResp: FarmEconomicsResponse = {
      data: {
        farm_id: FARM_ID,
        parcel_id: null,
        season_id: null,
        season_year: null,
        total_area_ha: "4.0000",
        status: "computed",
        missing_inputs: [],
        cost_entries_count: 2,
        harvest_records_count: 1,
        total_harvested_t: "10.0000",
        weighted_yield_t_ha: "4.4834",
        currencies: [
          {
            currency_code: "INR",
            status: "insufficient_inputs",
            missing_inputs: ["harvest_records.sale_price_per_kg"],
            total_cost: "12000.00",
            direct_parcel_cost: "12000.00",
            farm_overhead_cost: "0.00",
            cost_by_category: { labor: "12000.00" },
            cost_per_ha: "3000.00",
            total_gross_revenue: null,
            net_margin: null,
            margin_per_ha: null,
            total_harvested_t: null,
            weighted_yield_t_ha: null,
            breakeven_yield_t_ha: null,
          },
          {
            currency_code: "USD",
            status: "computed",
            missing_inputs: [],
            total_cost: "400.00",
            direct_parcel_cost: "400.00",
            farm_overhead_cost: "0.00",
            cost_by_category: { fertilizer: "400.00" },
            cost_per_ha: "100.00",
            total_gross_revenue: "2400.00",
            net_margin: "2000.00",
            margin_per_ha: "500.00",
            total_harvested_t: "10.0000",
            weighted_yield_t_ha: "4.4834",
            breakeven_yield_t_ha: "0.4167",
          },
        ],
      },
      provenance: {
        data_kind: "observed",
        epistemic_badge: "MEASURED",
        source_name: "Farm Cost & Harvest Ledger",
        source_identifier: `farm:${FARM_ID}:economics`,
        source_citation: "Operator-recorded ledger.",
        retrieved_at: "2026-08-01T00:00:00Z",
        observed_at: "2026-08-01T00:00:00Z",
        method_name: "Currency-Isolated Decimal Farm Economics Ledger",
        method_version: "farm-economics-v1.0",
        spatial_resolution_m: null,
        resampling_method: null,
        uncertainty: {
          metric: "ledger_entries",
          value: 3,
          unit: "records",
          valid_pixel_fraction: null,
          missing_days: null,
          notes: "Currencies strictly isolated.",
        },
        assumptions: [],
        missing_inputs: [],
        advisory_boundary_note: "Decision-support only.",
      },
    };

    renderWithIntl(
      <SeasonEconomicsCard
        economics={econResp}
        status="ready"
        preferredUnits="imperial"
      />,
    );

    // First currency tab is INR -> INSUFFICIENT_INPUTS notice visible & INR 12,000.00 cost
    expect(await screen.findByText(/Margin & breakeven incomplete/i)).toBeInTheDocument();
    expect(screen.getByText(/harvest_records\.sale_price_per_kg/i)).toBeInTheDocument();
    // 4.4834 t/ha / 2.2417023 = 2.00 short tons/ac
    expect(screen.getByText("2.00 short tons/ac")).toBeInTheDocument();

    // Switch to USD currency tab -> shows $2,400.00 revenue and $2,000.00 net margin
    await user.click(screen.getByRole("tab", { name: "USD" }));
    expect(await screen.findByText("$2,400.00")).toBeInTheDocument();
    expect(screen.getByText("$2,000.00")).toBeInTheDocument();
  });

  it("NutrientBalanceCard pre-fills N, P2O5, and K2O via 1-click Load from application logs", async () => {
    const user = userEvent.setup();
    const presets: CropPresetSummary[] = [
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
        source_citation: "FAO-56 Table 12",
        version: "fao56-t12-v1.0.0",
        region: "global",
      },
    ];

    const appliedResp: AppliedNutrientsResponse = {
      data: {
        parcel_id: PARCEL_ID,
        season_id: null,
        applied_n_kg_ha: "46.0000",
        applied_p2o5_kg_ha: "23.0000",
        applied_k2o_kg_ha: "0.0000",
        fertilizer_application_count: 2,
        skipped_non_mass_entries: [],
      },
      provenance: {
        data_kind: "observed",
        epistemic_badge: "MEASURED",
        source_name: "Farm Field Operations Ledger",
        source_identifier: `parcel:${PARCEL_ID}:applications`,
        source_citation: "Logged applications.",
        retrieved_at: "2026-06-15T00:00:00Z",
        observed_at: "2026-06-15T00:00:00Z",
        method_name: "Logged fertilizer N-P2O5-K2O",
        method_version: "farm-operations-v1.0",
        spatial_resolution_m: null,
        resampling_method: null,
        uncertainty: { metric: "record_count", value: 2, unit: "records" },
        assumptions: [],
        missing_inputs: [],
        advisory_boundary_note: "Verify physical product labels.",
      },
    };

    vi.spyOn(apiClient, "GET").mockResolvedValueOnce({
      data: appliedResp,
      response: new Response(null, { status: 200 }),
    } as never);

    renderWithIntl(
      <NutrientBalanceCard
        parcel={SAMPLE_PARCEL}
        cropPresets={presets}
        activeYearSeason={null}
        preferredUnits="metric"
      />,
    );

    await user.click(screen.getByRole("button", { name: /Load from application logs/i }));

    await waitFor(() => {
      expect(screen.getByLabelText(/Applied N \(kg\/ha\)/i)).toHaveValue(46);
      expect(screen.getByLabelText(/Applied P2O5 \(kg\/ha\)/i)).toHaveValue(23);
      expect(screen.getByLabelText(/Applied K2O \(kg\/ha\)/i)).toHaveValue(0);
    });
    expect(screen.getByText(/Pre-filled from 2 logged fertilizer application\(s\)/i)).toBeInTheDocument();
  });

  it("NutrientBalanceCard converts SI applied NPK to lb/ac on Imperial pre-fill and back to kg/ha on submit", async () => {
    const user = userEvent.setup();
    const presets: CropPresetSummary[] = [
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
        source_citation: "FAO-56 Table 12",
        version: "fao56-t12-v1.0.0",
        region: "global",
      },
    ];

    const appliedResp: AppliedNutrientsResponse = {
      data: {
        parcel_id: PARCEL_ID,
        season_id: null,
        scope_note: "Scoped to active season 2026 (Winter Wheat).",
        applied_n_kg_ha: "46.0000",
        applied_p2o5_kg_ha: "23.0000",
        applied_k2o_kg_ha: "0.0000",
        fertilizer_application_count: 1,
        skipped_non_mass_entries: [],
      },
      provenance: {
        data_kind: "observed",
        epistemic_badge: "MEASURED",
        source_name: "Farm Field Operations Ledger",
        source_identifier: `parcel:${PARCEL_ID}:applications`,
        source_citation: "Logged applications.",
        retrieved_at: "2026-06-15T00:00:00Z",
        observed_at: "2026-06-15T00:00:00Z",
        method_name: "Logged fertilizer N-P2O5-K2O",
        method_version: "farm-operations-v1.0",
        spatial_resolution_m: null,
        resampling_method: null,
        uncertainty: { metric: "record_count", value: 1, unit: "records" },
        assumptions: [],
        missing_inputs: [],
        advisory_boundary_note: "Verify physical product labels.",
      },
    };

    const getSpy = vi.spyOn(apiClient, "GET").mockResolvedValueOnce({
      data: appliedResp,
      response: new Response(null, { status: 200 }),
    } as never);
    const postSpy = vi.spyOn(apiClient, "POST").mockResolvedValueOnce({
      data: {
        data: {
          parcel_id: PARCEL_ID,
          crop_slug: "winter_wheat",
          crop_name: "Winter Wheat",
          target_yield_t_ha: 5.0,
          status: "computed",
          nitrogen_fixing: false,
          missing_inputs: [],
          lines: [],
        },
        provenance: appliedResp.provenance,
      },
      response: new Response(null, { status: 200 }),
    } as never);

    renderWithIntl(
      <NutrientBalanceCard
        parcel={SAMPLE_PARCEL}
        cropPresets={presets}
        activeYearSeason={null}
        preferredUnits="imperial"
      />,
    );

    await user.click(screen.getByRole("button", { name: /Load from application logs/i }));

    // 46.0 kg/ha * 0.89217912 = 41.0 lb/ac; 23.0 kg/ha * 0.89217912 = 20.5 lb/ac
    await waitFor(() => {
      expect(screen.getByLabelText(/Applied N \(lb\/ac\)/i)).toHaveValue(41.0);
      expect(screen.getByLabelText(/Applied P2O5 \(lb\/ac\)/i)).toHaveValue(20.5);
      expect(screen.getByLabelText(/Applied K2O \(lb\/ac\)/i)).toHaveValue(0);
    });
    expect(getSpy).toHaveBeenCalledTimes(1);

    await user.selectOptions(screen.getByLabelText(/Crop preset/i), "winter_wheat");
    await user.type(screen.getByLabelText(/Target yield/i), "2.0");
    await user.click(screen.getByRole("button", { name: /Calculate balance/i }));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledTimes(1);
    });
    const postArgs = postSpy.mock.calls[0]?.[1] as unknown as {
      body: { applied_n_kg_ha: number };
    };
    // 41.0 lb/ac * 1.12085116 ≈ 45.95 kg/ha
    expect(postArgs.body.applied_n_kg_ha).toBeCloseTo(45.95, 1);
  });

  it("ParcelOperationsTab surfaces active PHI and REI safety pills cleanly", async () => {
    vi.spyOn(apiClient, "GET").mockImplementation(async (url: string) => {
      if (url.includes("/applications")) {
        return {
          data: {
            data: {
              farm_id: FARM_ID,
              parcel_id: PARCEL_ID,
              items: [SAMPLE_APP],
              alerts: {
                active_phi: [
                  {
                    application_id: SAMPLE_APP.id,
                    parcel_id: PARCEL_ID,
                    parcel_name: "North Block",
                    input_item_name: "Azoxystrobin 250 SC",
                    earliest_safe_harvest_date: "2026-06-24",
                    days_remaining: 14,
                  },
                ],
                active_rei: [
                  {
                    application_id: SAMPLE_APP.id,
                    parcel_id: PARCEL_ID,
                    parcel_name: "North Block",
                    input_item_name: "Azoxystrobin 250 SC",
                    earliest_reentry_at: "2026-06-10T20:00:00Z",
                  },
                ],
                low_stock_lots: [],
                expiring_lots: [],
              },
              total: 1,
              limit: 15,
              offset: 0,
            },
            provenance: {
              data_kind: "observed",
              epistemic_badge: "MEASURED",
              source_name: "Farm Field Operations Ledger",
              source_identifier: `parcel:${PARCEL_ID}:applications`,
              source_citation: "Logged applications.",
              retrieved_at: "2026-06-10T08:00:00Z",
              observed_at: "2026-06-10T08:00:00Z",
              method_name: "Parcel journal",
              method_version: "farm-operations-v1.0",
              spatial_resolution_m: null,
              resampling_method: null,
              uncertainty: { metric: "record_count", value: 1, unit: "records" },
              assumptions: [],
              missing_inputs: [],
              advisory_boundary_note: "Verify labels.",
            },
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return {
        data: { items: [], total: 0, limit: 100, offset: 0 },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    renderWithIntl(
      <ParcelOperationsTab
        parcel={SAMPLE_PARCEL}
        seasons={[]}
        preferredUnits="metric"
        canWriteOperations={true}
      />,
    );

    const safetyBanner = await screen.findByTestId("parcel-active-safety-pills");
    expect(within(safetyBanner).getByText(/Safe harvest after 2026-06-24/i)).toBeInTheDocument();
    expect(within(safetyBanner).getByText(/Re-entry after 2026-06-10 20:00:00 UTC/i)).toBeInTheDocument();
  });

  it("enforces agronomist vs researcher permissions and 5-slot mobile AppLeftRail", async () => {
    const agroPerms = getFarmPermissions("agronomist");
    expect(agroPerms.canWriteOperations).toBe(true);
    expect(agroPerms.canWriteParcels).toBe(false);

    const resPerms = getFarmPermissions("researcher");
    expect(resPerms.canWriteOperations).toBe(false);
    expect(resPerms.canWriteParcels).toBe(false);

    // Agronomist cannot add catalog inputs
    const { rerender } = renderWithIntl(
      <InputCatalogPanel
        farmId={FARM_ID}
        items={[SAMPLE_CATALOG_SPRAY]}
        canWriteParcels={agroPerms.canWriteParcels}
        onChanged={vi.fn()}
      />,
    );
    expect(screen.queryByRole("button", { name: /Add input/i })).toBeNull();

    // Agronomist CAN log applications
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <MethodologyProvider>
          <ApplicationLogPanel
            parcels={[SAMPLE_PARCEL]}
            catalogItems={[SAMPLE_CATALOG_SPRAY]}
            lots={[SAMPLE_LOT]}
            applications={[]}
            canWriteOperations={agroPerms.canWriteOperations}
            onChanged={vi.fn()}
          />
        </MethodologyProvider>
      </NextIntlClientProvider>,
    );
    expect(screen.getByRole("button", { name: /Log application/i })).toBeInTheDocument();

    // Researcher CANNOT log applications
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <MethodologyProvider>
          <ApplicationLogPanel
            parcels={[SAMPLE_PARCEL]}
            catalogItems={[SAMPLE_CATALOG_SPRAY]}
            lots={[SAMPLE_LOT]}
            applications={[]}
            canWriteOperations={resPerms.canWriteOperations}
            onChanged={vi.fn()}
          />
        </MethodologyProvider>
      </NextIntlClientProvider>,
    );
    expect(screen.queryByRole("button", { name: /Log application/i })).toBeNull();

    // AppLeftRail: desktop 6 nav links + mobile 5 touch-safe links
    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: { items: [], total: 0, limit: 100, offset: 0 },
      response: new Response(null, { status: 200 }),
    } as never);

    renderWithIntl(
      <AuthProvider>
        <FarmProvider>
          <AppLeftRail />
        </FarmProvider>
      </AuthProvider>,
    );

    const mobileNav = screen.getByTestId("mobile-bottom-nav");
    const mobileLinks = within(mobileNav).getAllByRole("link");
    expect(mobileLinks).toHaveLength(5);
    expect(mobileLinks.map((el) => el.textContent?.trim())).toEqual([
      "Overview",
      "Map",
      "Operations",
      "Research",
      "Settings",
    ]);
    for (const link of mobileLinks) {
      expect(link.className).toContain("min-h-11");
    }
    const settingsMobileLink = mobileLinks[4]!;
    expect(settingsMobileLink.getAttribute("href")).toBe("/app/settings");

    // Settings hub reaches BOTH /app/settings/profile and /app/settings/members in 1 tap (>= 44px)
    const hub = renderWithIntl(<SettingsHubPage />);
    const profileLink = within(hub.container).getByRole("link", { name: /Profile & Units/i });
    const membersLink = within(hub.container).getByRole("link", { name: /Members & Quotas/i });
    expect(profileLink.getAttribute("href")).toBe("/app/settings/profile");
    expect(membersLink.getAttribute("href")).toBe("/app/settings/members");
    expect(profileLink.className).toContain("min-h-14");
    expect(membersLink.className).toContain("min-h-14");
  });
});
