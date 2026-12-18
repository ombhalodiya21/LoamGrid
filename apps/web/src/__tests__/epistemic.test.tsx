// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import type { EpistemicBadgeVariant, ProvenanceEnvelope } from "@/lib/api/provenance";
import { DataPanel } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";

function renderWithIntl(ui: React.ReactNode) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      {ui}
    </NextIntlClientProvider>,
  );
}

const SAMPLE_PROVENANCE: ProvenanceEnvelope = {
  data_kind: "reanalysis",
  epistemic_badge: "INSUFFICIENT_INPUTS",
  source_name: "NASA POWER Daily Agroclimatology",
  source_identifier: "POWER_REGIONAL_20260701_20260714",
  source_citation: "NASA LaRC POWER Project.",
  retrieved_at: "2026-07-15T06:00:12Z",
  observed_at: { start: "2026-07-01T00:00:00Z", end: "2026-07-14T23:59:59Z" },
  method_name: "FAO-56 Penman-Monteith Water Balance",
  method_version: "fao56-wb-v1.0.0",
  spatial_resolution_m: 50000,
  resampling_method: "nearest_grid_cell",
  uncertainty: {
    metric: "missing_days",
    value: 0,
    unit: "days",
    valid_pixel_fraction: null,
    missing_days: 0,
    notes: "Missing sowing date and soil AWC.",
  },
  assumptions: ["Zero silent substitution rule enforced."],
  missing_inputs: ["season.sowing_date", "soil.available_water_capacity_mm_per_m"],
  advisory_boundary_note: "Provide missing inputs to calculate estimated root-zone depletion.",
};

describe("Epistemic & provenance primitives", () => {
  it("renders accessible label and icon SVG for every EpistemicBadge state", () => {
    const cases: Array<{ variant: EpistemicBadgeVariant; text: string }> = [
      { variant: "ESTIMATED", text: "ESTIMATED" },
      { variant: "MEASURED", text: "MEASURED" },
      { variant: "SYNTHETIC", text: "SYNTHETIC" },
      { variant: "PROVISIONAL", text: "PROVISIONAL" },
      { variant: "INSUFFICIENT_INPUTS", text: "INSUFFICIENT INPUTS" },
      { variant: "UNAVAILABLE", text: "UNAVAILABLE" },
      { variant: "INSPECT", text: "INSPECT" },
    ];

    const { container } = renderWithIntl(
      <div>
        {cases.map((c) => (
          <EpistemicBadge key={c.variant} badge={c.variant} />
        ))}
      </div>,
    );

    for (const c of cases) {
      expect(screen.getByText(c.text)).toBeInTheDocument();
    }
    expect(container.querySelectorAll("svg")).toHaveLength(cases.length);
  });

  it("opens ProvenancePopover showing Source, Timestamps, Method, Uncertainty, Missing Inputs & Boundary", async () => {
    const user = userEvent.setup();
    renderWithIntl(<ProvenanceStrip provenance={SAMPLE_PROVENANCE} />);

    const methodBtn = screen.getByRole("button", { name: "Method" });
    await user.click(methodBtn);

    expect(screen.getByText(/POWER_REGIONAL_20260701_20260714/)).toBeInTheDocument();
    expect(screen.getByText("fao56-wb-v1.0.0")).toBeInTheDocument();
    expect(screen.getByText("season.sowing_date")).toBeInTheDocument();
    expect(screen.getByText("soil.available_water_capacity_mm_per_m")).toBeInTheDocument();
    expect(
      screen.getByText("Provide missing inputs to calculate estimated root-zone depletion."),
    ).toBeInTheDocument();
  });

  it("renders all 5 DataPanel states distinctly and fires onRetry", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();

    const { rerender } = renderWithIntl(<DataPanel status="loading" />);
    expect(screen.getByText(/Loading parcel records/i)).toBeInTheDocument();

    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <DataPanel
          status="empty"
          emptyTitle="Empty field list"
          emptyDescription="Add a record first."
        />
      </NextIntlClientProvider>,
    );
    expect(screen.getByText("Empty field list")).toBeInTheDocument();

    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <DataPanel status="stale" staleUpdatedAt="2026-07-14T06:00:00Z">
          <div>Cached payload</div>
        </DataPanel>
      </NextIntlClientProvider>,
    );
    expect(screen.getByText("2026-07-14T06:00:00Z")).toBeInTheDocument();
    expect(screen.getByText("Cached payload")).toBeInTheDocument();

    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <DataPanel status="provider_unavailable" onRetry={onRetry} />
      </NextIntlClientProvider>,
    );
    expect(screen.getByText("Upstream provider temporarily unavailable")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);

    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <DataPanel
          status="error"
          errorMessage="Database query timed out"
          requestId="req_test_42"
          onRetry={onRetry}
        />
      </NextIntlClientProvider>,
    );
    expect(screen.getByText("Database query timed out")).toBeInTheDocument();
    expect(screen.getByText("request_id: req_test_42")).toBeInTheDocument();
  });
});
