// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import { apiClient, type FarmSummary } from "@/lib/api/client";
import { AuthProvider, useAuth } from "@/lib/auth/auth-context";
import { setInMemoryAccessToken } from "@/lib/auth/token-store";
import { FarmProvider, useFarms } from "@/lib/workspace/farm-context";
import { MethodologyProvider } from "@/components/methodology/MethodologyDrawer";
import { AppLeftRail } from "@/components/workspace/AppLeftRail";
import { CreateFarmDialog } from "@/components/workspace/CreateFarmDialog";
import { FarmSwitcher } from "@/components/workspace/FarmSwitcher";
import { QuotaUsageCard } from "@/components/workspace/QuotaUsageCard";
import MembersSettingsPage from "@/app/app/settings/members/page";
import AcceptInvitationPage from "@/app/invitations/accept/page";
import SignupPage from "@/app/signup/page";
import VerifyEmailPage from "@/app/verify-email/page";

const mockPush = vi.fn();
const mockReplace = vi.fn();
let mockPathname = "/app";
let mockSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush, replace: mockReplace }),
  usePathname: () => mockPathname,
  useSearchParams: () => mockSearchParams,
}));

const OWNER_USER_ID = "11111111-1111-4111-8111-111111111111";
const AGRO_USER_ID = "22222222-2222-4222-8222-222222222222";
const FARM_A_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const FARM_B_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";

const SAMPLE_OWNER_USER = {
  id: OWNER_USER_ID,
  email: "owner@example.org",
  display_name: "Owner User",
  email_verified_at: "2026-12-20T04:00:00Z",
  preferred_units: "metric" as const,
  currency_code: "USD",
  locale: "en",
  created_at: "2026-12-20T04:00:00Z",
};

const SAMPLE_FARM_A: FarmSummary = {
  id: FARM_A_ID,
  name: "Valley View Coop",
  country_code: "IN",
  timezone: "Asia/Kolkata",
  default_location: { lat: 22.3048, lon: 70.8024 },
  owner_user_id: OWNER_USER_ID,
  my_role: "admin",
  member_count: 2,
  quotas: {
    max_parcels: 25,
    max_parcel_area_ha: 2500,
    max_total_area_ha: 10000,
    max_daily_stac_jobs: 20,
    max_storage_mb: 250,
  },
  created_at: "2026-12-20T04:00:00Z",
  updated_at: "2026-12-20T04:00:00Z",
};

const SAMPLE_FARM_B: FarmSummary = {
  ...SAMPLE_FARM_A,
  id: FARM_B_ID,
  name: "Ridge Bench Farm",
  country_code: "US",
  timezone: "America/Chicago",
  my_role: "agronomist",
  owner_user_id: AGRO_USER_ID,
  member_count: 1,
};

function renderWithProviders(ui: React.ReactNode, { withFarms = true } = {}) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      <AuthProvider>
        {withFarms ? <FarmProvider>{ui}</FarmProvider> : ui}
      </AuthProvider>
    </NextIntlClientProvider>,
  );
}

describe("Phase 5 multi-farm components, quotas, RBAC dialogs & invitation accept", () => {
  beforeEach(() => {
    mockPush.mockReset();
    mockReplace.mockReset();
    mockPathname = "/app";
    mockSearchParams = new URLSearchParams();
    setInMemoryAccessToken(null);
    window.sessionStorage.clear();
    document.cookie = "loamgrid_session_hint=; Path=/; Max-Age=0";
  });

  afterEach(() => {
    vi.restoreAllMocks();
    setInMemoryAccessToken(null);
    document.cookie = "loamgrid_session_hint=; Path=/; Max-Age=0";
  });

  it("CreateFarmDialog validates coordinate pairs and creates a farm navigating to /app/farms/[id]", async () => {
    const user = userEvent.setup();
    document.cookie = "loamgrid_session_hint=1; Path=/";

    vi.spyOn(apiClient, "POST").mockImplementation(async (path, opts) => {
      if (path === "/api/v1/auth/refresh") {
        return {
          data: { access_token: "tok-1", token_type: "bearer", expires_in: 900, user: SAMPLE_OWNER_USER },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/farms") {
        const body = (opts as { body: { name: string } }).body;
        return {
          data: { ...SAMPLE_FARM_A, name: body.name },
          response: new Response(null, { status: 201 }),
        } as never;
      }
      return { data: undefined, error: undefined, response: new Response(null, { status: 404 }) } as never;
    });

    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: { items: [SAMPLE_FARM_A], total: 1, limit: 100, offset: 0 },
      response: new Response(null, { status: 200 }),
    } as never);

    const onOpenChange = vi.fn();
    renderWithProviders(<CreateFarmDialog open onOpenChange={onOpenChange} />);

    await user.type(screen.getByLabelText(/Farm name/i), "North Ridge Farm");
    await user.type(screen.getByLabelText(/Latitude/i), "22.3");
    await user.click(screen.getByRole("button", { name: "Create farm" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Provide both latitude and longitude/i,
    );

    await user.type(screen.getByLabelText(/Longitude/i), "70.8");
    await user.click(screen.getByRole("button", { name: "Create farm" }));

    await waitFor(() => {
      expect(mockPush).toHaveBeenCalledWith(`/app/farms/${FARM_A_ID}`);
    });
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("FarmSwitcher displays active farm, switches farms, and opens CreateFarmDialog", async () => {
    const user = userEvent.setup();
    document.cookie = "loamgrid_session_hint=1; Path=/";

    vi.spyOn(apiClient, "POST").mockResolvedValue({
      data: { access_token: "tok-1", token_type: "bearer", expires_in: 900, user: SAMPLE_OWNER_USER },
      response: new Response(null, { status: 200 }),
    } as never);

    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: { items: [SAMPLE_FARM_A, SAMPLE_FARM_B], total: 2, limit: 100, offset: 0 },
      response: new Response(null, { status: 200 }),
    } as never);

    renderWithProviders(<FarmSwitcher />);

    const trigger = await screen.findByRole("button", { name: /Active farm/i });
    await waitFor(() => {
      expect(trigger).toHaveTextContent("Valley View Coop");
    });

    await user.click(trigger);
    const secondFarmBtn = await screen.findByRole("button", { name: /Ridge Bench Farm/i });
    await user.click(secondFarmBtn);

    expect(mockPush).toHaveBeenCalledWith(`/app/farms/${FARM_B_ID}`);
    expect(trigger).toHaveTextContent("Ridge Bench Farm");

    await user.click(trigger);
    await user.click(screen.getByRole("button", { name: /Create farm/i }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("Create a farm workspace");
  });

  it("QuotaUsageCard renders tabular-nums quota counts and progress bars", () => {
    render(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <QuotaUsageCard
          quotas={{
            farm_id: FARM_A_ID,
            limits: {
              max_parcels: 25,
              max_parcel_area_ha: 2500,
              max_total_area_ha: 10000,
              max_daily_stac_jobs: 20,
              max_storage_mb: 250,
            },
            parcels_used: 0,
            total_area_ha_used: 0,
            daily_stac_jobs_used: 3,
            storage_mb_used: 12.5,
          }}
        />
      </NextIntlClientProvider>,
    );

    expect(screen.getByText("0 / 25")).toBeInTheDocument();
    expect(screen.getByText("0.0 / 10000.0 ha")).toBeInTheDocument();
    expect(screen.getByText("3 / 20 jobs")).toBeInTheDocument();
    expect(screen.getByText("12.5 / 250.0 MB")).toBeInTheDocument();
    expect(screen.getByText("2500.0 ha")).toBeInTheDocument();
    expect(screen.getAllByRole("progressbar")).toHaveLength(4);
  });

  it("MembersSettingsPage guards role changes and farm archival behind ConfirmDialog", async () => {
    const user = userEvent.setup();
    document.cookie = "loamgrid_session_hint=1; Path=/";
    mockPathname = "/app/settings/members";

    const patchCalls: unknown[] = [];
    const deleteCalls: string[] = [];

    vi.spyOn(apiClient, "POST").mockResolvedValue({
      data: { access_token: "tok-1", token_type: "bearer", expires_in: 900, user: SAMPLE_OWNER_USER },
      response: new Response(null, { status: 200 }),
    } as never);

    vi.spyOn(apiClient, "GET").mockImplementation(async (path) => {
      if (path === "/api/v1/farms") {
        return {
          data: { items: [SAMPLE_FARM_A], total: 1, limit: 100, offset: 0 },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/farms/{farm_id}") {
        return { data: SAMPLE_FARM_A, response: new Response(null, { status: 200 }) } as never;
      }
      if (path === "/api/v1/farms/{farm_id}/members") {
        return {
          data: {
            items: [
              {
                id: "m-owner",
                farm_id: FARM_A_ID,
                user_id: OWNER_USER_ID,
                email: "owner@example.org",
                display_name: "Owner User",
                role: "admin",
                status: "active",
                is_owner: true,
                created_at: "2026-12-20T04:00:00Z",
                updated_at: "2026-12-20T04:00:00Z",
              },
              {
                id: "m-agro",
                farm_id: FARM_A_ID,
                user_id: AGRO_USER_ID,
                email: "agro@example.org",
                display_name: "Asha Patel",
                role: "agronomist",
                status: "active",
                is_owner: false,
                created_at: "2026-12-20T04:00:00Z",
                updated_at: "2026-12-20T04:00:00Z",
              },
            ],
            total: 2,
            limit: 100,
            offset: 0,
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/farms/{farm_id}/quotas") {
        return {
          data: {
            farm_id: FARM_A_ID,
            limits: SAMPLE_FARM_A.quotas,
            parcels_used: 0,
            total_area_ha_used: 0,
            daily_stac_jobs_used: 0,
            storage_mb_used: 0,
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/farms/{farm_id}/invitations") {
        return {
          data: { items: [], total: 0, limit: 100, offset: 0 },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return { data: undefined, response: new Response(null, { status: 404 }) } as never;
    });

    vi.spyOn(apiClient, "PATCH").mockImplementation(async (path, opts) => {
      patchCalls.push({ path, opts });
      return {
        data: {
          id: "m-agro",
          farm_id: FARM_A_ID,
          user_id: AGRO_USER_ID,
          email: "agro@example.org",
          display_name: "Asha Patel",
          role: "farmer",
          status: "active",
          is_owner: false,
          created_at: "2026-12-20T04:00:00Z",
          updated_at: "2026-12-20T04:00:00Z",
        },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    vi.spyOn(apiClient, "DELETE").mockImplementation(async (path) => {
      deleteCalls.push(String(path));
      return {
        data: { id: FARM_A_ID, status: "archived", archived_at: "2026-12-21T04:00:00Z" },
        response: new Response(null, { status: 200 }),
      } as never;
    });

    renderWithProviders(<MembersSettingsPage />);

    const roleSelect = await screen.findByLabelText("Role Asha Patel");
    await user.selectOptions(roleSelect, "farmer");

    // ConfirmDialog opens BEFORE PATCH is sent
    expect(patchCalls).toHaveLength(0);
    const roleDialog = await screen.findByRole("dialog");
    expect(roleDialog).toHaveTextContent("Change member role?");
    await user.click(within(roleDialog).getByRole("button", { name: "Update role" }));

    await waitFor(() => {
      expect(patchCalls).toHaveLength(1);
    });

    // Archive button opens destructive ConfirmDialog BEFORE DELETE is sent
    await user.click(screen.getByRole("button", { name: "Archive farm" }));
    expect(deleteCalls).toHaveLength(0);
    const archiveDialog = await screen.findByRole("dialog");
    expect(archiveDialog).toHaveTextContent("Archive Valley View Coop?");
    await user.click(within(archiveDialog).getByRole("button", { name: "Archive farm" }));

    await waitFor(() => {
      expect(deleteCalls).toContain("/api/v1/farms/{farm_id}");
      expect(mockReplace).toHaveBeenCalledWith("/app");
    });
  });

  it("AcceptInvitationPage performs read-only preview, warns on email mismatch, and accepts when matched", async () => {
    const user = userEvent.setup();
    mockPathname = "/invitations/accept";
    mockSearchParams = new URLSearchParams("token=invite-token-raw-123456");

    const postCalls: string[] = [];

    // 1. Unauthenticated preview -> never mutates
    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: {
        farm_id: FARM_A_ID,
        farm_name: "Valley View Coop",
        role: "agronomist",
        inviter_display_name: "Owner User",
        invited_email_masked: "a***@example.org",
        expires_at: "2026-12-28T04:00:00Z",
        status: "pending",
        email_matches: null,
      },
      response: new Response(null, { status: 200 }),
    } as never);

    vi.spyOn(apiClient, "POST").mockImplementation(async (path) => {
      postCalls.push(String(path));
      if (path === "/api/v1/auth/refresh") {
        return {
          data: { access_token: "tok-1", token_type: "bearer", expires_in: 900, user: SAMPLE_OWNER_USER },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/invitations/accept") {
        return {
          data: {
            farm_id: FARM_A_ID,
            farm_name: "Valley View Coop",
            role: "agronomist",
            membership_id: "m-new",
            status: "accepted",
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return { data: undefined, response: new Response(null, { status: 404 }) } as never;
    });

    const firstView = renderWithProviders(<AcceptInvitationPage />, { withFarms: false });

    expect(await screen.findByText("Valley View Coop")).toBeInTheDocument();
    expect(screen.getByText("a***@example.org")).toBeInTheDocument();
    const signInLink = screen.getByRole("link", { name: "Sign in to accept" });
    expect(signInLink).toHaveAttribute(
      "href",
      expect.stringContaining("/login?next=%2Finvitations%2Faccept%3Ftoken%3Dinvite-token-raw-123456"),
    );
    expect(postCalls).toEqual([]);
    firstView.unmount();

    // 2. Signed in with mismatched email -> shows warning alert and Sign out button
    document.cookie = "loamgrid_session_hint=1; Path=/";
    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: {
        farm_id: FARM_A_ID,
        farm_name: "Valley View Coop",
        role: "agronomist",
        inviter_display_name: "Owner User",
        invited_email_masked: "a***@example.org",
        expires_at: "2026-12-28T04:00:00Z",
        status: "pending",
        email_matches: false,
      },
      response: new Response(null, { status: 200 }),
    } as never);

    const mismatchView = renderWithProviders(<AcceptInvitationPage />, { withFarms: false });
    expect(await screen.findByRole("alert")).toHaveTextContent("Signed in with a different email");
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
    mismatchView.unmount();

    // 3. Signed in with matching email -> Accept invitation button posts and redirects
    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: {
        farm_id: FARM_A_ID,
        farm_name: "Valley View Coop",
        role: "agronomist",
        inviter_display_name: "Owner User",
        invited_email_masked: "o***@example.org",
        expires_at: "2026-12-28T04:00:00Z",
        status: "pending",
        email_matches: true,
      },
      response: new Response(null, { status: 200 }),
    } as never);

    renderWithProviders(<AcceptInvitationPage />, { withFarms: false });
    const acceptBtn = await screen.findByRole("button", { name: "Accept invitation" });
    await user.click(acceptBtn);

    await waitFor(() => {
      expect(postCalls).toContain("/api/v1/invitations/accept");
      expect(mockReplace).toHaveBeenCalledWith(`/app/farms/${FARM_A_ID}`);
    });
  });

  it("clears persisted activeFarmId on sign-out and cross-user login in FarmProvider", async () => {
    const user = userEvent.setup();
    document.cookie = "loamgrid_session_hint=1; Path=/";
    window.sessionStorage.setItem("loamgrid_active_farm_id", FARM_A_ID);

    const SECOND_USER = {
      ...SAMPLE_OWNER_USER,
      id: AGRO_USER_ID,
      email: "agro@example.org",
      display_name: "Asha Patel",
    };

    let activeUser = SAMPLE_OWNER_USER;
    let activeFarms = [SAMPLE_FARM_A];

    vi.spyOn(apiClient, "POST").mockImplementation(async (path) => {
      if (path === "/api/v1/auth/refresh" || path === "/api/v1/auth/login") {
        return {
          data: { access_token: "tok-switch", token_type: "bearer", expires_in: 900, user: activeUser },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/auth/logout") {
        return { data: { message: "Signed out." }, response: new Response(null, { status: 200 }) } as never;
      }
      return { data: undefined, response: new Response(null, { status: 404 }) } as never;
    });

    vi.spyOn(apiClient, "GET").mockImplementation(async (path) => {
      if (path === "/api/v1/farms") {
        return {
          data: { items: activeFarms, total: activeFarms.length, limit: 100, offset: 0 },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return { data: undefined, response: new Response(null, { status: 404 }) } as never;
    });

    function IsolationProbe() {
      const { login, logout } = useAuth();
      const { activeFarmId, farms } = useFarms();
      return (
        <div>
          <span data-testid="probe-active-farm">{activeFarmId ?? "none"}</span>
          <span data-testid="probe-farm-count">{farms.length}</span>
          <button type="button" onClick={() => void logout()}>
            Sign out probe
          </button>
          <button type="button" onClick={() => void login("agro@example.org", "Password123!")}>
            Sign in user B
          </button>
        </div>
      );
    }

    renderWithProviders(<IsolationProbe />);

    await waitFor(() => {
      expect(screen.getByTestId("probe-active-farm")).toHaveTextContent(FARM_A_ID);
    });
    expect(window.sessionStorage.getItem("loamgrid_active_farm_id")).toBe(FARM_A_ID);

    // Sign out clears persisted activeFarmId immediately
    await user.click(screen.getByRole("button", { name: "Sign out probe" }));
    await waitFor(() => {
      expect(screen.getByTestId("probe-active-farm")).toHaveTextContent("none");
      expect(window.sessionStorage.getItem("loamgrid_active_farm_id")).toBeNull();
    });

    // User B signs in and receives only User B's farms without leaking Farm A
    activeUser = SECOND_USER;
    activeFarms = [SAMPLE_FARM_B];
    await user.click(screen.getByRole("button", { name: "Sign in user B" }));

    await waitFor(() => {
      expect(screen.getByTestId("probe-active-farm")).toHaveTextContent(FARM_B_ID);
    });
    expect(window.sessionStorage.getItem("loamgrid_active_farm_id")).not.toBe(FARM_A_ID);
  });

  it("preserves sanitized invitation next path across signup -> verify-email -> login", async () => {
    const user = userEvent.setup();
    const inviteNext = "/invitations/accept?token=invite-next-preserve-1234";
    mockPathname = "/signup";
    mockSearchParams = new URLSearchParams(`next=${encodeURIComponent(inviteNext)}`);

    vi.spyOn(apiClient, "POST").mockImplementation(async (path) => {
      if (path === "/api/v1/auth/register") {
        return {
          data: {
            id: AGRO_USER_ID,
            email: "agro@example.org",
            display_name: "Asha Patel",
            email_verified_at: null,
            preferred_units: "metric",
            currency_code: "USD",
            locale: "en",
            created_at: "2026-12-20T04:00:00Z",
          },
          response: new Response(null, { status: 201 }),
        } as never;
      }
      if (path === "/api/v1/auth/verify") {
        return {
          data: { message: "Email verified." },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return { data: undefined, response: new Response(null, { status: 404 }) } as never;
    });

    const signupView = renderWithProviders(<SignupPage />, { withFarms: false });
    await user.type(screen.getByLabelText(/Display name/i), "Asha Patel");
    await user.type(screen.getByLabelText(/Email address/i), "agro@example.org");
    await user.type(screen.getByLabelText(/^Password/i), "InviteFlowPassword2026!");
    await user.click(screen.getByRole("button", { name: "Create free workspace" }));

    const verifyLink = await screen.findByRole("link", { name: /Need to resend verification/i });
    expect(verifyLink).toHaveAttribute(
      "href",
      expect.stringContaining(`/verify-email?next=${encodeURIComponent(inviteNext)}`),
    );
    signupView.unmount();

    // Simulate user clicking verification email link without ?next= in URL
    mockPathname = "/verify-email";
    mockSearchParams = new URLSearchParams("token=email-verify-token-999");

    renderWithProviders(<VerifyEmailPage />, { withFarms: false });
    await user.click(screen.getByRole("button", { name: "Verify email address" }));
    const continueToSignIn = await screen.findByRole("link", { name: "Continue to sign in" });
    expect(continueToSignIn).toHaveAttribute(
      "href",
      `/login?next=${encodeURIComponent(inviteNext)}`,
    );
  });

  it("AppLeftRail renders navigation slots and opens MethodologyDrawer", async () => {
    const user = userEvent.setup();
    document.cookie = "loamgrid_session_hint=1; Path=/";
    mockPathname = `/app/farms/${FARM_A_ID}`;

    vi.spyOn(apiClient, "POST").mockResolvedValue({
      data: { access_token: "tok-rail", token_type: "bearer", expires_in: 900, user: SAMPLE_OWNER_USER },
      response: new Response(null, { status: 200 }),
    } as never);

    vi.spyOn(apiClient, "GET").mockImplementation(async (path) => {
      if (path === "/api/v1/farms") {
        return {
          data: { items: [SAMPLE_FARM_A], total: 1, limit: 100, offset: 0 },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      if (path === "/api/v1/methodology") {
        return {
          data: {
            version: "0.2.0",
            request_id: "req-meth",
            timestamp_utc: "2026-12-20T04:00:00Z",
            formulas: [],
            attributions: [],
            advisory_boundary: "Decision-support only.",
          },
          response: new Response(null, { status: 200 }),
        } as never;
      }
      return { data: undefined, response: new Response(null, { status: 404 }) } as never;
    });

    render(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <AuthProvider>
          <MethodologyProvider>
            <FarmProvider>
              <AppLeftRail />
            </FarmProvider>
          </MethodologyProvider>
        </AuthProvider>
      </NextIntlClientProvider>,
    );

    const mapLinks = await screen.findAllByRole("link", { name: "Map & Parcels" });
    await waitFor(() => {
      expect(mapLinks[0]).toHaveAttribute("href", `/app/farms/${FARM_A_ID}`);
    });
    expect(mapLinks[0]).toHaveAttribute("aria-current", "page");

    const methButtons = screen.getAllByRole("button", { name: "Methodology (M)" });
    await user.click(methButtons[0]!);
    expect(await screen.findByRole("dialog")).toHaveTextContent(
      "Methodology & Provenance Registry",
    );
  });
});
