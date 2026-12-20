// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { useState } from "react";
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
          <textarea aria-label="Sample textarea" />
          <select aria-label="Sample select">
            <option value="a">A</option>
          </select>
          <div role="textbox" contentEditable suppressContentEditableWarning aria-label="Editable div">
            Edit me
          </div>
        </div>
      </MethodologyProvider>
    </NextIntlClientProvider>,
  );
}

function ModalHost() {
  const [modalOpen, setModalOpen] = useState(true);
  return (
    <NextIntlClientProvider locale="en" messages={enMessages}>
      <MethodologyProvider>
        <div>
          {modalOpen ? (
            <div role="dialog" aria-modal="true" aria-label="Confirmation modal">
              <button type="button" onClick={() => setModalOpen(false)}>
                Close modal
              </button>
            </div>
          ) : null}
        </div>
      </MethodologyProvider>
    </NextIntlClientProvider>
  );
}

const SAMPLE_METHODOLOGY = {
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
};

describe("MethodologyDrawer keyboard, caching & API resilience", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("opens on 'M', ignores modifiers & editable controls, closes on Escape, and caches across reopens", async () => {
    const user = userEvent.setup();

    const getSpy = vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: SAMPLE_METHODOLOGY,
      response: new Response(null, { status: 200 }),
    } as never);

    renderDrawerHost();

    // Typing 'm' inside input, textarea, select, or contentEditable must NOT open drawer.
    for (const label of ["Sample text input", "Sample textarea", "Sample select", "Editable div"]) {
      const el = screen.getByLabelText(label);
      await user.click(el);
      await user.keyboard("m");
      expect(screen.queryByText("Methodology & Provenance Registry")).not.toBeInTheDocument();
      el.blur();
    }

    // Modifier chords must NOT open drawer.
    await user.keyboard("{Control>}m{/Control}");
    await user.keyboard("{Alt>}m{/Alt}");
    await user.keyboard("{Meta>}m{/Meta}");
    expect(screen.queryByText("Methodology & Provenance Registry")).not.toBeInTheDocument();

    // Plain 'm' opens the drawer and fetches once.
    await user.keyboard("m");

    await waitFor(() => {
      expect(screen.getByText("Methodology & Provenance Registry")).toBeInTheDocument();
    });
    expect(
      await screen.findByText("Normalized Difference Moisture Index (NDMI)"),
    ).toBeInTheDocument();
    expect(screen.getByText("Copernicus Sentinel-2 L2A")).toBeInTheDocument();
    expect(getSpy).toHaveBeenCalledTimes(1);

    // Pressing Escape closes the drawer.
    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(screen.queryByText("Methodology & Provenance Registry")).not.toBeInTheDocument();
    });

    // Reopening uses cached MethodologyProvider state without redundant GET.
    await user.keyboard("m");
    await waitFor(() => {
      expect(screen.getByText("Methodology & Provenance Registry")).toBeInTheDocument();
    });
    expect(getSpy).toHaveBeenCalledTimes(1);

    // Explicit Refresh action triggers a fresh fetch.
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledTimes(2);
    });
  });

  it("ignores 'M' shortcut while another modal dialog is open", async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: SAMPLE_METHODOLOGY,
      response: new Response(null, { status: 200 }),
    } as never);

    render(<ModalHost />);

    const closeModalBtn = screen.getByRole("button", { name: "Close modal" });
    closeModalBtn.focus();
    await user.keyboard("m");
    expect(screen.queryByText("Methodology & Provenance Registry")).not.toBeInTheDocument();

    await user.click(closeModalBtn);
    await user.keyboard("m");
    expect(
      await screen.findByText("Methodology & Provenance Registry"),
    ).toBeInTheDocument();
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
