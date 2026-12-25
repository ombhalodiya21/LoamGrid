// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import type {
  DeviceItem,
  ParcelSensorsResponse,
  ParcelSummary,
} from "@/lib/api/client";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import { apiClient } from "@/lib/api/client";
import { setInMemoryAccessToken } from "@/lib/auth/token-store";
import { DeviceListCard } from "@/components/telemetry/DeviceListCard";
import { VirtualSimulatorPanel } from "@/components/telemetry/VirtualSimulatorPanel";
import { TelemetryChartCard } from "@/components/telemetry/TelemetryChartCard";
import { ParcelSensorsTab } from "@/components/telemetry/ParcelSensorsTab";
import {
  enforceMapLayerOrder,
  type MapLayerOrderingTarget,
} from "@/lib/map/cartography";

const { chartMockSpy } = vi.hoisted(() => ({
  chartMockSpy: vi.fn(),
}));

vi.mock("@/components/charts/LoamGridChart", () => ({
  LoamGridChart: (props: { option: unknown; ariaLabel: string }) => {
    chartMockSpy(props.option);
    return (
      <div data-testid="mock-telemetry-chart" aria-label={props.ariaLabel} />
    );
  },
}));

const PARCEL_ID = "11111111-1111-4111-8111-111111111111";
const FARM_ID = "22222222-2222-4222-8222-222222222222";
const HW_DEVICE_ID = "33333333-3333-4333-8333-333333333333";
const VSIM_DEVICE_ID = "44444444-4444-4444-8444-444444444444";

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
  area_ha: 4.2,
  perimeter_m: 820,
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

const HW_DEVICE: DeviceItem = {
  id: HW_DEVICE_ID,
  farm_id: FARM_ID,
  parcel_id: PARCEL_ID,
  device_code: "SENS-001",
  name: "Soil Probe East",
  device_type: "soil_probe",
  longitude: 70.805,
  latitude: 22.305,
  within_parcel_boundary: true,
  is_virtual: false,
  status: "active",
  credential_prefix: "lgd_abcd1234",
  last_seen_at: "2026-12-25T09:00:00Z",
  notes: null,
  created_at: "2026-12-25T08:00:00Z",
  updated_at: "2026-12-25T09:00:00Z",
};

const VSIM_DEVICE: DeviceItem = {
  id: VSIM_DEVICE_ID,
  farm_id: FARM_ID,
  parcel_id: PARCEL_ID,
  device_code: "VSIM-001",
  name: "Virtual Node North",
  device_type: "virtual_node",
  longitude: 70.805,
  latitude: 22.305,
  within_parcel_boundary: true,
  is_virtual: true,
  status: "active",
  credential_prefix: null,
  last_seen_at: "2026-12-25T09:30:00Z",
  notes: null,
  created_at: "2026-12-25T08:00:00Z",
  updated_at: "2026-12-25T09:30:00Z",
};

function makeTelemetryProvenance(
  kind: "observed" | "simulated",
): ProvenanceEnvelope {
  return {
    data_kind: kind,
    epistemic_badge: kind === "simulated" ? "SYNTHETIC" : "MEASURED",
    source_name:
      kind === "simulated"
        ? "LoamGrid Deterministic Virtual Telemetry Simulator"
        : "Field Telemetry Sensor / Manual Gauge Log",
    source_identifier: kind === "simulated" ? "virtual:P-001" : "parcel:P-001:observed",
    source_citation: "LoamGrid Test",
    retrieved_at: "2026-12-25T09:35:00Z",
    observed_at: "2026-12-25T09:30:00Z",
    method_name: kind === "simulated" ? "Virtual simulator" : "Telemetry ingest",
    method_version: kind === "simulated" ? "virtual-sensor-sim-v1.0" : "telemetry-ingest-v1.0",
    spatial_resolution_m: null,
    resampling_method: null,
    uncertainty: {
      metric: null,
      value: null,
      unit: null,
      valid_pixel_fraction: null,
      missing_days: null,
      notes: null,
    },
    assumptions: [],
    missing_inputs: [],
    advisory_boundary_note:
      kind === "simulated" ? "SYNTHETIC DATA ONLY." : "Field sensor observation.",
  };
}

const SAMPLE_SENSORS_RESPONSE: ParcelSensorsResponse = {
  parcel_id: PARCEL_ID,
  farm_id: FARM_ID,
  hours: 72,
  metric_code: null,
  devices: [HW_DEVICE, VSIM_DEVICE],
  observed_series: {
    data: {
      parcel_id: PARCEL_ID,
      metric_code: null,
      hours: 72,
      readings: [
        {
          id: "55555555-5555-4555-8555-555555555555",
          device_id: HW_DEVICE_ID,
          farm_id: FARM_ID,
          parcel_id: PARCEL_ID,
          data_kind: "observed",
          metric_code: "soil_moisture_pct",
          value: 29.4,
          unit: "%",
          observed_at: "2026-12-25T09:00:00Z",
          ingested_at: "2026-12-25T09:00:05Z",
          source_tag: "manual_entry",
          scenario_name: null,
          quality_flag: "ok",
        },
      ],
    },
    provenance: makeTelemetryProvenance("observed"),
  },
  simulated_series: {
    data: {
      parcel_id: PARCEL_ID,
      metric_code: null,
      hours: 72,
      readings: [
        {
          id: "66666666-6666-4666-8666-666666666666",
          device_id: VSIM_DEVICE_ID,
          farm_id: FARM_ID,
          parcel_id: PARCEL_ID,
          data_kind: "simulated",
          metric_code: "soil_moisture_pct",
          value: 21.7,
          unit: "%",
          observed_at: "2026-12-25T09:30:00Z",
          ingested_at: "2026-12-25T09:30:01Z",
          source_tag: "virtual_simulator",
          scenario_name: "drought",
          quality_flag: "ok",
        },
      ],
    },
    provenance: makeTelemetryProvenance("simulated"),
  },
};

function renderWithIntl(ui: React.ReactElement) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      {ui}
    </NextIntlClientProvider>,
  );
}

class MockWebSocket {
  static instances: MockWebSocket[] = [];
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;

  readonly url: string;
  readyState = MockWebSocket.CONNECTING;
  sent: string[] = [];
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(data);
  }

  close() {
    this.readyState = MockWebSocket.CLOSED;
  }

  emitOpen() {
    this.readyState = MockWebSocket.OPEN;
    this.onopen?.(new Event("open"));
  }

  emitMessage(payload: unknown) {
    this.onmessage?.(new MessageEvent("message", { data: JSON.stringify(payload) }));
  }

  emitError() {
    this.onerror?.(new Event("error"));
  }
}

describe("Phase 11 telemetry panels, WS fallback, and permission gating", () => {
  const originalWebSocket = globalThis.WebSocket;
  let visibilityStateValue: DocumentVisibilityState = "visible";

  beforeEach(() => {
    chartMockSpy.mockReset();
    MockWebSocket.instances = [];
    visibilityStateValue = "visible";
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => visibilityStateValue,
    });
    setInMemoryAccessToken("test-access-jwt");
    globalThis.WebSocket = MockWebSocket as unknown as typeof WebSocket;
  });

  afterEach(() => {
    globalThis.WebSocket = originalWebSocket;
    setInMemoryAccessToken(null);
    vi.restoreAllMocks();
  });

  it("renders prominent SYNTHETIC banner & separate MEASURED vs SYNTHETIC chart series", () => {
    renderWithIntl(
      <>
        <VirtualSimulatorPanel
          parcel={SAMPLE_PARCEL}
          devices={[HW_DEVICE, VSIM_DEVICE]}
          canWriteParcels={true}
          canWriteOperations={true}
          onSimulated={() => {}}
          onDevicesChanged={() => {}}
        />
        <TelemetryChartCard
          sensors={SAMPLE_SENSORS_RESPONSE}
          preferredUnits="metric"
        />
      </>,
    );

    const banner = screen.getByTestId("virtual-simulator-banner");
    expect(banner).toHaveTextContent(
      /Virtual Sensor Simulator — Generates deterministic SYNTHETIC telemetry/i,
    );
    expect(screen.getAllByText("SYNTHETIC").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("MEASURED")).toBeInTheDocument();

    expect(chartMockSpy).toHaveBeenCalled();
    const chartOption = chartMockSpy.mock.calls[0]?.[0] as {
      series: Array<{
        name: string;
        lineStyle: { color: string; type: string };
        data: Array<number | null>;
      }>;
    };
    expect(chartOption.series).toHaveLength(2);
    expect(chartOption.series[0]?.name).toContain("MEASURED");
    expect(chartOption.series[0]?.lineStyle).toMatchObject({ color: "#155734", type: "solid" });
    expect(chartOption.series[0]?.data).toEqual([29.4, null]);

    expect(chartOption.series[1]?.name).toContain("SYNTHETIC");
    expect(chartOption.series[1]?.lineStyle).toMatchObject({ color: "#6D4CAE", type: "dotted" });
    expect(chartOption.series[1]?.data).toEqual([null, 21.7]);
  });

  it("enforces researcher and agronomist role permission boundaries", () => {
    const { rerender } = renderWithIntl(
      <>
        <DeviceListCard
          parcel={SAMPLE_PARCEL}
          devices={[HW_DEVICE, VSIM_DEVICE]}
          canWriteParcels={false}
          canWriteOperations={false}
          onDevicesChanged={() => {}}
          onOpenLogReading={() => {}}
        />
        <VirtualSimulatorPanel
          parcel={SAMPLE_PARCEL}
          devices={[HW_DEVICE, VSIM_DEVICE]}
          canWriteParcels={false}
          canWriteOperations={false}
          onSimulated={() => {}}
          onDevicesChanged={() => {}}
        />
      </>,
    );

    // Researcher: read-only
    expect(screen.queryByRole("button", { name: /Add device/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Log reading/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Run scenario/i })).not.toBeInTheDocument();
    expect(screen.getByText(/Simulation triggers require/i)).toBeInTheDocument();

    // Agronomist: no device creation/archiving, YES log reading & run scenario
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <>
          <DeviceListCard
            parcel={SAMPLE_PARCEL}
            devices={[HW_DEVICE, VSIM_DEVICE]}
            canWriteParcels={false}
            canWriteOperations={true}
            onDevicesChanged={() => {}}
            onOpenLogReading={() => {}}
          />
          <VirtualSimulatorPanel
            parcel={SAMPLE_PARCEL}
            devices={[HW_DEVICE, VSIM_DEVICE]}
            canWriteParcels={false}
            canWriteOperations={true}
            onSimulated={() => {}}
            onDevicesChanged={() => {}}
          />
        </>
      </NextIntlClientProvider>,
    );

    expect(screen.queryByRole("button", { name: /Add device/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Archive/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Log reading/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Run scenario/i })).toBeInTheDocument();
  });

  it("connects via WS ticket, transitions to polling_fallback on WS error, and pauses when hidden", async () => {
    const getSpy = vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: SAMPLE_SENSORS_RESPONSE,
      response: new Response(null, { status: 200 }),
    } as never);
    const postSpy = vi.spyOn(apiClient, "POST").mockResolvedValue({
      data: { ticket: "ws-ticket-123", expires_in_seconds: 60 },
      response: new Response(null, { status: 200 }),
    } as never);

    renderWithIntl(
      <ParcelSensorsTab
        parcel={SAMPLE_PARCEL}
        preferredUnits="metric"
        canWriteParcels={true}
        canWriteOperations={true}
      />,
    );

    await waitFor(() => expect(getSpy).toHaveBeenCalled());
    await waitFor(() => expect(postSpy).toHaveBeenCalledWith("/api/v1/ws/ticket"));
    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(1));

    const ws = MockWebSocket.instances[0]!;
    expect(ws.url).toContain("/api/v1/ws?ticket=ws-ticket-123");

    act(() => {
      ws.emitOpen();
      ws.emitMessage({ type: "subscribed", topic: `farm:${FARM_ID}` });
    });

    await waitFor(() =>
      expect(screen.getByTestId("telemetry-connection-pill")).toHaveAttribute(
        "data-connection-state",
        "live",
      ),
    );

    // WS error triggers polling_fallback
    act(() => {
      ws.emitError();
    });

    await waitFor(() =>
      expect(screen.getByTestId("telemetry-connection-pill")).toHaveAttribute(
        "data-connection-state",
        "polling_fallback",
      ),
    );

    // Visibility hidden pauses stream immediately
    act(() => {
      visibilityStateValue = "hidden";
      document.dispatchEvent(new Event("visibilitychange"));
    });

    await waitFor(() =>
      expect(screen.getByTestId("telemetry-connection-pill")).toHaveAttribute(
        "data-connection-state",
        "paused",
      ),
    );
  });

  it("submits simulation via VirtualSimulatorPanel and invokes onSimulated", async () => {
    const user = userEvent.setup();
    const postSpy = vi.spyOn(apiClient, "POST").mockResolvedValue({
      data: {
        data: {
          device_id: VSIM_DEVICE_ID,
          scenario: "rain",
          generated_count: 120,
          steps: 24,
          interval_minutes: 60,
          readings: [],
        },
        provenance: makeTelemetryProvenance("simulated"),
      },
      response: new Response(null, { status: 201 }),
    } as never);
    const onSimulated = vi.fn();

    renderWithIntl(
      <VirtualSimulatorPanel
        parcel={SAMPLE_PARCEL}
        devices={[VSIM_DEVICE]}
        canWriteParcels={true}
        canWriteOperations={true}
        onSimulated={onSimulated}
        onDevicesChanged={() => {}}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Storm rain event" }));
    await user.click(screen.getByRole("button", { name: "Run scenario" }));

    await waitFor(() => expect(onSimulated).toHaveBeenCalledTimes(1));
    expect(postSpy).toHaveBeenCalledWith(
      "/api/v1/devices/{device_id}/simulate",
      expect.objectContaining({
        params: { path: { device_id: VSIM_DEVICE_ID } },
        body: expect.objectContaining({ scenario: "rain", steps: 24 }),
      }),
    );
  });

  it("keeps MapLibre sensor pins strictly above parcel outlines and below parcel labels", () => {
    const layerOrder = [
      "lg-satellite-bg",
      "lg-parcels-labels-name",
      "lg-sensor-pins-ring",
      "lg-sensor-pins-core",
      "lg-parcels-border",
      "lg-parcels-fill",
      "td-polygon",
    ];
    const mockMap: MapLayerOrderingTarget = {
      getStyle: () => ({ layers: layerOrder.map((id) => ({ id })) }),
      getLayer: (id) => (layerOrder.includes(id) ? { id } : undefined),
      moveLayer: (id) => {
        const idx = layerOrder.indexOf(id);
        if (idx !== -1) {
          layerOrder.splice(idx, 1);
          layerOrder.push(id);
        }
      },
    };

    enforceMapLayerOrder(mockMap);
    expect(layerOrder.indexOf("lg-parcels-border")).toBeLessThan(
      layerOrder.indexOf("lg-sensor-pins-ring"),
    );
    expect(layerOrder.indexOf("lg-sensor-pins-core")).toBeLessThan(
      layerOrder.indexOf("lg-parcels-labels-name"),
    );
    expect(layerOrder.indexOf("lg-parcels-labels-name")).toBeLessThan(
      layerOrder.indexOf("td-polygon"),
    );
  });
});
