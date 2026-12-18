// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import { apiClient } from "@/lib/api/client";
import { MethodologyProvider } from "@/components/methodology/MethodologyDrawer";

function renderDrawerHost() {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      <MethodologyProvider>
        <div>
          <input aria-label="Sample text input" />
        </div>
      </MethodologyProvider>
    </NextIntlClientProvider>,
  );
}

describe("MethodologyDrawer keyboard & API resilience", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("opens on 'M', ignores 'm' inside inputs, closes on Escape, and renders methodology data", async () => {
    const user = userEvent.setup();

    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: {
        version: "0.2.0",
        request_id: "req-meth-test",
        timestamp_utc: "2026-12-18T00:00:00Z",
        formulas: [
          {
            id: "ndmi",
            name: "Normalized Difference Moisture Index (NDMI)",
            category: "remote_sensing",
            formula: "(B08 - B11) / (B08 + B11)",
            method_version: "ndmi-scl-v1.0.0",
            data_kind: "satellite_derived",
            native_resolution_m: 20,
            resampling_method: "bilinear",
            resampling_note: "20 m SWIR band resampled to 10 m.",
            assumptions: ["SCL masked"],
            limitations: ["Canopy indicator only"],
          },
        ],
        attributions: [
          {
            provider: "Copernicus Sentinel-2 L2A",
            attribution: "Contains modified Copernicus Sentinel data [2026].",
            license: "Open Access",
            terms_note: "Non-endorsement required.",
          },
        ],
        advisory_boundary: "Decision-support only.",
      },
      response: new Response(null, { status: 200 }),
    } as never);

    renderDrawerHost();

    // Typing 'm' inside an input must NOT open the drawer.
    const input = screen.getByLabelText("Sample text input");
    await user.click(input);
    await user.keyboard("m");
    expect(screen.queryByText("Methodology & Provenance Registry")).not.toBeInTheDocument();

    // Blurring input and pressing 'm' opens the drawer.
    input.blur();
    await user.keyboard("m");

    await waitFor(() => {
      expect(screen.getByText("Methodology & Provenance Registry")).toBeInTheDocument();
    });
    expect(
      await screen.findByText("Normalized Difference Moisture Index (NDMI)"),
    ).toBeInTheDocument();
    expect(screen.getByText("Copernicus Sentinel-2 L2A")).toBeInTheDocument();

    // Pressing Escape closes the drawer.
    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(screen.queryByText("Methodology & Provenance Registry")).not.toBeInTheDocument();
    });
  });

  it("renders calm provider_unavailable state with Retry on HTTP 503", async () => {
    const user = userEvent.setup();
    const getSpy = vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: undefined,
      error: {
        error: {
          code: "provider_unavailable",
          message: "Service unavailable",
          request_id: "req-503",
          details: {},
        },
      },
      response: new Response(null, { status: 503 }),
    } as never);

    renderDrawerHost();
    await user.keyboard("m");

    expect(
      await screen.findByText("Upstream provider temporarily unavailable"),
    ).toBeInTheDocument();

    const retryBtn = screen.getByRole("button", { name: "Retry" });
    await user.click(retryBtn);
    expect(getSpy).toHaveBeenCalledTimes(2);
  });
});
