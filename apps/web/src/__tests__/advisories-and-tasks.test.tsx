// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import {
  apiClient,
  type AdvisorySchema,
  type FarmSummary,
  type FieldTaskSchema,
  type NotificationPreferenceResponse,
  type ParcelSummary,
} from "@/lib/api/client";
import { AuthProvider } from "@/lib/auth/auth-context";
import { setInMemoryAccessToken } from "@/lib/auth/token-store";
import { FarmProvider } from "@/lib/workspace/farm-context";
import { getFarmPermissions } from "@/lib/workspace/permissions";
import { MethodologyProvider } from "@/components/methodology/MethodologyDrawer";
import { AdvisoryCard } from "@/components/advisories/AdvisoryCard";
import { DigestPreferencesCard } from "@/components/advisories/DigestPreferencesCard";
import { FarmActionInboxSummary } from "@/components/advisories/FarmActionInboxSummary";
import { FieldTaskList } from "@/components/advisories/FieldTaskList";
import { AppLeftRail } from "@/components/workspace/AppLeftRail";

vi.mock("next/navigation", () => ({
  usePathname: () => "/app/advisories",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

const FARM_ID = "11111111-1111-4111-8111-111111111111";
const PARCEL_ID = "22222222-2222-4222-8222-222222222222";
const ADVISORY_ID = "33333333-3333-4333-8333-333333333333";
const TASK_ID = "44444444-4444-4444-8444-444444444444";
const USER_ID = "55555555-5555-4555-8555-555555555555";

const SAMPLE_FARM: FarmSummary = {
  id: FARM_ID,
  name: "Valley View Cooperative",
  country_code: "IN",
  timezone: "Asia/Kolkata",
  default_location: { lon: 70.8, lat: 22.3 },
  owner_user_id: USER_ID,
  my_role: "researcher",
  member_count: 2,
  quotas: {
    max_parcels: 25,
    max_parcel_area_ha: 2500,
    max_total_area_ha: 10000,
    max_daily_stac_jobs: 20,
    max_storage_mb: 250,
  },
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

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
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const SAMPLE_ADVISORY: AdvisorySchema = {
  id: ADVISORY_ID,
  farm_id: FARM_ID,
  parcel_id: PARCEL_ID,
  parcel_name: "North Block",
  rule_code: "spectral_ndmi_drop",
  fingerprint: `spectral:ndmi:${PARCEL_ID}:S2A_CURR`,
  severity: "high",
  status: "open",
  epistemic_badge: "ESTIMATED",
  data_kind: "satellite_derived",
  title: "Canopy Water Stress (NDMI drop) on North Block",
  summary: "NDMI shifted -0.160 (0.380 -> 0.220) between 2026-07-01 and 2026-07-11.",
  recommended_action: "Inspect North Block in-field for canopy stress or irrigation uniformity.",
  method_version: "advisory-rules-v1.0",
  thresholds_json: { index_code: "NDMI", delta_threshold: -0.15, observed_delta: -0.16 },
  evidence_json: {
    current_stac_item_id: "S2A_CURR",
    previous_stac_item_id: "S2A_PREV",
    current_valid_pixel_fraction: 0.94,
    native_resolution_m: 20,
    resampling_method: "bilinear",
  },
  advisory_boundary_note:
    "Satellite index shift indicates a parcel worth inspecting in the field; verify before acting.",
  first_detected_at: "2026-07-11T08:00:00Z",
  last_evaluated_at: "2026-07-11T08:00:00Z",
  snoozed_until: null,
  acknowledged_by_user_id: null,
  acknowledged_at: null,
  resolved_at: null,
  dismissed_reason: null,
  task_count: 0,
  created_at: "2026-07-11T08:00:00Z",
  updated_at: "2026-07-11T08:00:00Z",
};

const SAMPLE_TASK: FieldTaskSchema = {
  id: TASK_ID,
  farm_id: FARM_ID,
  parcel_id: PARCEL_ID,
  parcel_name: "North Block",
  advisory_id: ADVISORY_ID,
  advisory_title: SAMPLE_ADVISORY.title,
  advisory_rule_code: "spectral_ndmi_drop",
  title: "Inspect irrigation pressure on North Block",
  description: "Check eastern drip lateral.",
  category: "irrigation",
  priority: "high",
  status: "todo",
  due_date: "2026-07-14",
  is_overdue: true,
  assigned_to_user_id: USER_ID,
  assignee_display_name: "Asha Farmer",
  created_by_user_id: USER_ID,
  completed_by_user_id: null,
  completed_at: null,
  completion_notes: null,
  created_at: "2026-07-11T09:00:00Z",
  updated_at: "2026-07-11T09:00:00Z",
};

function renderWithIntl(ui: React.ReactElement) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      <MethodologyProvider>{ui}</MethodologyProvider>
    </NextIntlClientProvider>,
  );
}

describe("Phase 14 Advisories, Field Tasks & Digest Preferences", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("AdvisoryCard inspects evidence, discloses 20m native resolution & boundary note, and converts to task in 1 click", async () => {
    const user = userEvent.setup();
    const postSpy = vi.spyOn(apiClient, "POST").mockResolvedValue({
      data: SAMPLE_TASK,
      response: new Response(null, { status: 201 }),
    } as never);
    const onUpdated = vi.fn();
    const onTaskCreated = vi.fn();

    renderWithIntl(
      <AdvisoryCard
        advisory={SAMPLE_ADVISORY}
        canWriteOperations={true}
        onUpdated={onUpdated}
        onTaskCreated={onTaskCreated}
      />,
    );

    expect(screen.getByText(/Canopy Water Stress \(NDMI drop\) on North Block/i)).toBeInTheDocument();
    expect(screen.getAllByText("ESTIMATED").length).toBeGreaterThanOrEqual(1);

    // Expand evidence & thresholds
    await user.click(screen.getByRole("button", { name: /Inspect Evidence & Thresholds/i }));
    expect(await screen.findByText(/20 m native SWIR\/Red-edge band/i)).toBeInTheDocument();
    expect(screen.getByText(/S2A_CURR/)).toBeInTheDocument();
    expect(
      screen.getByText(/Satellite index shift indicates a parcel worth inspecting in the field/i),
    ).toBeInTheDocument();

    // 1-click Create task from advisory
    await user.click(screen.getByRole("button", { name: /Create task/i }));
    await waitFor(() => expect(postSpy).toHaveBeenCalledTimes(1));
    expect(postSpy).toHaveBeenCalledWith(
      "/api/v1/advisories/{advisory_id}/convert-to-task",
      expect.objectContaining({
        params: { path: { advisory_id: ADVISORY_ID } },
      }),
    );
    expect(onTaskCreated).toHaveBeenCalledTimes(1);
    expect(onUpdated).toHaveBeenCalledTimes(1);
  });

  it("FieldTaskList advances status and enforces researcher read-only gating", async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: {
        farm_id: FARM_ID,
        items: [
          {
            id: "member-1",
            user_id: USER_ID,
            email: "asha@example.org",
            display_name: "Asha Farmer",
            role: "farmer",
            status: "active",
            created_at: "2026-01-01T00:00:00Z",
          },
        ],
        total: 1,
        limit: 100,
        offset: 0,
      },
      response: new Response(null, { status: 200 }),
    } as never);
    const patchSpy = vi.spyOn(apiClient, "PATCH").mockResolvedValue({
      data: { ...SAMPLE_TASK, status: "done" },
      response: new Response(null, { status: 200 }),
    } as never);

    const onChanged = vi.fn();
    const { rerender } = renderWithIntl(
      <FieldTaskList
        farmId={FARM_ID}
        tasks={[SAMPLE_TASK]}
        parcels={[SAMPLE_PARCEL]}
        canWriteOperations={true}
        onChanged={onChanged}
      />,
    );

    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(screen.getByText(/From advisory: Canopy Water Stress/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Mark done/i }));
    await waitFor(() => expect(patchSpy).toHaveBeenCalledTimes(1));
    expect(patchSpy).toHaveBeenCalledWith(
      "/api/v1/tasks/{task_id}",
      expect.objectContaining({
        params: { path: { task_id: TASK_ID } },
        body: { status: "done" },
      }),
    );

    // Researcher role has canWriteOperations=false -> action buttons hidden
    const researcherPerms = getFarmPermissions("researcher");
    expect(researcherPerms.canWriteOperations).toBe(false);

    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <MethodologyProvider>
          <AdvisoryCard advisory={SAMPLE_ADVISORY} canWriteOperations={researcherPerms.canWriteOperations} />
          <FieldTaskList
            farmId={FARM_ID}
            tasks={[SAMPLE_TASK]}
            parcels={[SAMPLE_PARCEL]}
            canWriteOperations={researcherPerms.canWriteOperations}
          />
        </MethodologyProvider>
      </NextIntlClientProvider>,
    );

    expect(screen.queryByRole("button", { name: /Create task/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Acknowledge/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Mark done/i })).toBeNull();
  });

  it("DigestPreferencesCard allows researcher opt-in & test digest while keeping mobile nav at 5 tabs", async () => {
    const user = userEvent.setup();
    setInMemoryAccessToken(null);
    document.cookie = "loamgrid_session_hint=1; Path=/";

    const prefResp: NotificationPreferenceResponse = {
      user_id: USER_ID,
      farm_id: FARM_ID,
      farm_timezone: "Asia/Kolkata",
      digest_frequency: "off",
      digest_hour_local: 7,
      digest_weekday: 0,
      include_open_advisories: true,
      include_due_tasks: true,
      include_low_stock: true,
      send_when_empty: false,
      last_digest_sent_at: null,
    };

    vi.spyOn(apiClient, "GET").mockImplementation((path: string) => {
      if (path === "/api/v1/farms") {
        return Promise.resolve({
          data: { items: [SAMPLE_FARM], total: 1, limit: 100, offset: 0 },
          response: new Response(null, { status: 200 }),
        }) as never;
      }
      if (path === "/api/v1/farms/{farm_id}/notification-preferences") {
        return Promise.resolve({
          data: prefResp,
          response: new Response(null, { status: 200 }),
        }) as never;
      }
      return Promise.resolve({
        data: { items: [], total: 0, limit: 100, offset: 0 },
        response: new Response(null, { status: 200 }),
      }) as never;
    });

    vi.spyOn(apiClient, "PATCH").mockResolvedValue({
      data: { ...prefResp, digest_frequency: "daily", digest_hour_local: 8 },
      response: new Response(null, { status: 200 }),
    } as never);

    vi.spyOn(apiClient, "POST").mockImplementation(async (path: string) => {
      if (path === "/api/v1/auth/refresh") {
        return {
          data: {
            access_token: "tok-researcher",
            token_type: "bearer",
            expires_in: 900,
            user: {
              id: USER_ID,
              email: "researcher@example.org",
              display_name: "Researcher User",
              email_verified_at: "2026-01-01T00:00:00Z",
              preferred_units: "metric",
              currency_code: "USD",
              locale: "en",
              created_at: "2026-01-01T00:00:00Z",
            },
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return {
        data: {
          sent: true,
          recipient_email: "researcher@example.org",
          advisory_count: 1,
          due_task_count: 1,
          low_stock_count: 0,
          message_id: "<test-1@loamgrid.test>",
        },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    renderWithIntl(
      <AuthProvider>
        <FarmProvider>
          <AppLeftRail />
          <DigestPreferencesCard />
        </FarmProvider>
      </AuthProvider>,
    );

    const mobileNav = screen.getByTestId("mobile-bottom-nav");
    expect(within(mobileNav).getAllByRole("link")).toHaveLength(5);

    const freqSelect = await screen.findByLabelText(/Delivery cadence/i);
    await user.selectOptions(freqSelect, "daily");
    await user.selectOptions(screen.getByLabelText(/Local delivery hour/i), "8");
    await user.click(screen.getByRole("button", { name: /Save digest preferences/i }));

    expect(await screen.findByText(/Digest preferences saved/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Send test digest/i }));
    expect(await screen.findByText(/Test digest dispatched/i)).toBeInTheDocument();
    expect(screen.getByText(/researcher@example\.org/i)).toBeInTheDocument();
  });

  it("FarmActionInboxSummary lists open field tasks even when open advisories count is zero", async () => {
    vi.spyOn(apiClient, "GET").mockImplementation(async (path: string) => {
      if (path === "/api/v1/farms/{farm_id}/advisories") {
        return {
          data: {
            farm_id: FARM_ID,
            items: [],
            total: 0,
            limit: 3,
            offset: 0,
            open_high: 0,
            open_moderate: 0,
            open_total: 0,
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return {
        data: {
          farm_id: FARM_ID,
          items: [SAMPLE_TASK],
          total: 1,
          limit: 5,
          offset: 0,
          todo_count: 1,
          in_progress_count: 0,
          done_count: 0,
          overdue_count: 1,
        },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    renderWithIntl(<FarmActionInboxSummary farmId={FARM_ID} />);

    expect(await screen.findByText("Inspect irrigation pressure on North Block")).toBeInTheDocument();
    expect(
      screen.queryByText(/No open advisories or upcoming field tasks right now/i),
    ).not.toBeInTheDocument();
  });

  it("FarmActionInboxSummary renders exact non-snoozed open badge counts and AdvisoryCard wraps long tokens safely on mobile", async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, "GET").mockImplementation(async (path: string) => {
      if (path === "/api/v1/farms/{farm_id}/advisories") {
        return {
          data: {
            farm_id: FARM_ID,
            items: [SAMPLE_ADVISORY],
            total: 1,
            limit: 3,
            offset: 0,
            open_high: 1,
            open_moderate: 0,
            open_info: 0,
            open_total: 1,
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return {
        data: {
          farm_id: FARM_ID,
          items: [],
          total: 0,
          limit: 5,
          offset: 0,
          todo_count: 0,
          in_progress_count: 0,
          done_count: 0,
          overdue_count: 0,
        },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    renderWithIntl(
      <div>
        <FarmActionInboxSummary farmId={FARM_ID} />
        <AdvisoryCard
          advisory={{
            ...SAMPLE_ADVISORY,
            title: "LongUnbrokenTokenTitle_S2A_MSIL2A_20260711T053211_N0511_R105_T43QCG",
          }}
          canWriteOperations={true}
        />
      </div>,
    );

    expect(await screen.findByText(/1 High · 0 Moderate/i)).toBeInTheDocument();
    const heading = screen.getByRole("heading", {
      name: /LongUnbrokenTokenTitle_S2A_MSIL2A/i,
    });
    expect(heading.className).toContain("break-words");

    await user.click(screen.getByRole("button", { name: /Inspect Evidence & Thresholds/i }));
    const evidenceHeading = await screen.findByText("Triggering Thresholds");
    expect(evidenceHeading).toBeInTheDocument();
  });
});
