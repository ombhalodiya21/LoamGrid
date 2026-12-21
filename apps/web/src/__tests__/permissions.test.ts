// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import { apiClient, type FarmRole, type FarmSummary } from "@/lib/api/client";
import { AuthProvider } from "@/lib/auth/auth-context";
import { setInMemoryAccessToken } from "@/lib/auth/token-store";
import { FarmProvider } from "@/lib/workspace/farm-context";
import { getFarmPermissions, useFarmPermissions } from "@/lib/workspace/permissions";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/app",
  useSearchParams: () => new URLSearchParams(),
}));

const SAMPLE_FARM: FarmSummary = {
  id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  name: "Permission Test Farm",
  country_code: "US",
  timezone: "UTC",
  default_location: null,
  owner_user_id: "11111111-1111-4111-8111-111111111111",
  my_role: "agronomist",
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

describe("Frontend role capability matrix (useFarmPermissions)", () => {
  beforeEach(() => {
    setInMemoryAccessToken(null);
    document.cookie = "loamgrid_session_hint=; Path=/; Max-Age=0";
  });

  afterEach(() => {
    vi.restoreAllMocks();
    setInMemoryAccessToken(null);
    document.cookie = "loamgrid_session_hint=; Path=/; Max-Age=0";
  });

  it.each<{
    role: FarmRole | null;
    expected: ReturnType<typeof getFarmPermissions>;
  }>([
    {
      role: "admin",
      expected: {
        canRead: true,
        canTriggerAnalysis: true,
        canExport: true,
        canWriteOperations: true,
        canWriteParcels: true,
        canManageFarm: true,
      },
    },
    {
      role: "farmer",
      expected: {
        canRead: true,
        canTriggerAnalysis: true,
        canExport: true,
        canWriteOperations: true,
        canWriteParcels: true,
        canManageFarm: false,
      },
    },
    {
      role: "agronomist",
      expected: {
        canRead: true,
        canTriggerAnalysis: true,
        canExport: true,
        canWriteOperations: true,
        canWriteParcels: false,
        canManageFarm: false,
      },
    },
    {
      role: "researcher",
      expected: {
        canRead: true,
        canTriggerAnalysis: true,
        canExport: true,
        canWriteOperations: false,
        canWriteParcels: false,
        canManageFarm: false,
      },
    },
    {
      role: null,
      expected: {
        canRead: false,
        canTriggerAnalysis: false,
        canExport: false,
        canWriteOperations: false,
        canWriteParcels: false,
        canManageFarm: false,
      },
    },
  ])("maps role=$role 1-to-1 with backend FarmPermission matrix", ({ role, expected }) => {
    expect(getFarmPermissions(role)).toEqual(expected);
  });

  it("useFarmPermissions reads activeFarm role from FarmProvider and supports explicit override", async () => {
    document.cookie = "loamgrid_session_hint=1; Path=/";

    vi.spyOn(apiClient, "POST").mockResolvedValue({
      data: {
        access_token: "tok-perm",
        token_type: "bearer",
        expires_in: 900,
        user: {
          id: "22222222-2222-4222-8222-222222222222",
          email: "agro@example.org",
          display_name: "Agronomist",
          email_verified_at: "2026-12-20T04:00:00Z",
          preferred_units: "metric",
          currency_code: "USD",
          locale: "en",
          created_at: "2026-12-20T04:00:00Z",
        },
      },
      response: new Response(null, { status: 200 }),
    } as never);

    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: { items: [SAMPLE_FARM], total: 1, limit: 100, offset: 0 },
      response: new Response(null, { status: 200 }),
    } as never);

    function Probe() {
      const fromContext = useFarmPermissions();
      const explicitAdmin = useFarmPermissions("admin");
      return React.createElement(
        "div",
        null,
        React.createElement("span", { "data-testid": "ctx-perms" }, JSON.stringify(fromContext)),
        React.createElement("span", { "data-testid": "override-perms" }, JSON.stringify(explicitAdmin)),
      );
    }

    const probeEl = React.createElement(Probe);
    const farmEl = React.createElement(FarmProvider, null, probeEl);
    const authEl = React.createElement(AuthProvider, null, farmEl);
    const intlProps = {
      locale: "en",
      messages: enMessages,
    } as unknown as React.ComponentProps<typeof NextIntlClientProvider>;
    render(React.createElement(NextIntlClientProvider, intlProps, authEl));

    await waitFor(() => {
      expect(screen.getByTestId("ctx-perms")).toHaveTextContent('"canWriteOperations":true');
    });
    expect(JSON.parse(screen.getByTestId("ctx-perms").textContent ?? "{}")).toEqual(
      getFarmPermissions("agronomist"),
    );
    expect(JSON.parse(screen.getByTestId("override-perms").textContent ?? "{}")).toEqual(
      getFarmPermissions("admin"),
    );
  });
});
