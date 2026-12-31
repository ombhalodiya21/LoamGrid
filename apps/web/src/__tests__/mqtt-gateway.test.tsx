// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import {
  apiClient,
  type DeviceItem,
  type DeviceMqttConfigResponse,
  type FarmMqttLogsResponse,
  type ParcelSummary,
} from "@/lib/api/client";
import { DeviceListCard } from "@/components/telemetry/DeviceListCard";
import { MqttSetupDialog } from "@/components/telemetry/MqttSetupDialog";
import { MqttIngestLogsPanel } from "@/components/telemetry/MqttIngestLogsPanel";
import { FALLBACK_METHODOLOGY_DATA } from "@/components/methodology/MethodologyPublicPage";

const FARM_ID = "22222222-2222-4222-8222-222222222222";
const PARCEL_ID = "11111111-1111-4111-8111-111111111111";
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
  last_seen_at: "2026-12-31T08:00:00Z",
  mqtt_enabled: true,
  mqtt_topic_prefix: `loamgrid/${FARM_ID}/SENS-001/telemetry`,
  mqtt_payload_profile: "loamgrid_v1",
  min_ingest_interval_seconds: 900,
  last_mqtt_ingest_at: "2026-12-31T08:00:00Z",
  notes: null,
  created_at: "2026-12-25T08:00:00Z",
  updated_at: "2026-12-31T08:00:00Z",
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
  last_seen_at: "2026-12-31T08:30:00Z",
  mqtt_enabled: false,
  mqtt_topic_prefix: null,
  mqtt_payload_profile: "loamgrid_v1",
  min_ingest_interval_seconds: 300,
  last_mqtt_ingest_at: null,
  notes: null,
  created_at: "2026-12-25T08:00:00Z",
  updated_at: "2026-12-31T08:30:00Z",
};

const SAMPLE_MQTT_CONFIG: DeviceMqttConfigResponse = {
  device_id: HW_DEVICE_ID,
  farm_id: FARM_ID,
  device_code: "SENS-001",
  mqtt_enabled: true,
  mqtt_payload_profile: "loamgrid_v1",
  min_ingest_interval_seconds: 900,
  last_mqtt_ingest_at: "2026-12-31T08:00:00Z",
  canonical_topic: `loamgrid/${FARM_ID}/SENS-001/telemetry`,
  webhook_url_hint: "http://localhost:8000/api/v1/telemetry/mqtt-webhook",
  credential_prefix: "lgd_abcd1234",
  emqx_rule_sql: `SELECT timestamp, clientid, topic, payload FROM "loamgrid/${FARM_ID}/SENS-001/telemetry"`,
  sample_payload_json: {
    device_secret: "<YOUR_DEVICE_SECRET>",
    readings: [{ metric_code: "soil_moisture_pct", value: 31.4, unit: "%" }],
  },
  mosquitto_pub_example: `mosquitto_pub -h localhost -p 1883 -t "loamgrid/${FARM_ID}/SENS-001/telemetry" -m '{}'`,
};

const SAMPLE_MQTT_LOGS: FarmMqttLogsResponse = {
  farm_id: FARM_ID,
  total: 2,
  limit: 50,
  offset: 0,
  summary_24h: {
    accepted_24h: 4,
    throttled_24h: 2,
    rejected_24h: 1,
    retention_days: 7,
  },
  items: [
    {
      id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
      farm_id: FARM_ID,
      device_id: HW_DEVICE_ID,
      broker_source: "emqx_serverless",
      mqtt_topic: `loamgrid/${FARM_ID}/SENS-001/telemetry`,
      mqtt_client_id: "probe-east-01",
      device_code_claimed: "SENS-001",
      status: "accepted",
      readings_received: 2,
      readings_ingested: 2,
      error_code: null,
      error_detail: null,
      payload_bytes: 214,
      received_at: "2026-12-31T08:00:00Z",
    },
    {
      id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2",
      farm_id: FARM_ID,
      device_id: HW_DEVICE_ID,
      broker_source: "cf_relay",
      mqtt_topic: `loamgrid/${FARM_ID}/SENS-001/telemetry`,
      mqtt_client_id: "probe-east-01",
      device_code_claimed: "SENS-001",
      status: "rejected_interval",
      readings_received: 0,
      readings_ingested: 0,
      error_code: "min_interval_throttled",
      error_detail: "Throttled under min_ingest_interval_seconds=900s.",
      payload_bytes: 214,
      received_at: "2026-12-31T07:55:00Z",
    },
  ],
};

function renderWithIntl(ui: React.ReactElement) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      {ui}
    </NextIntlClientProvider>,
  );
}

describe("Phase 18 MQTT Hardware Gateway UI & Methodology Parity", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows MQTT setup button ONLY on physical devices for farmer/admin and hides it for researcher/agronomist & virtual nodes", () => {
    const { rerender } = renderWithIntl(
      <DeviceListCard
        parcel={SAMPLE_PARCEL}
        devices={[HW_DEVICE, VSIM_DEVICE]}
        canWriteParcels={true}
        canWriteOperations={true}
        onDevicesChanged={() => {}}
        onOpenLogReading={() => {}}
      />,
    );

    const setupButtons = screen.getAllByRole("button", { name: /MQTT setup/i });
    expect(setupButtons).toHaveLength(1);
    expect(screen.getByText("MQTT active")).toBeInTheDocument();

    // Agronomist / Researcher cannot write parcels -> hidden
    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <DeviceListCard
          parcel={SAMPLE_PARCEL}
          devices={[HW_DEVICE, VSIM_DEVICE]}
          canWriteParcels={false}
          canWriteOperations={true}
          onDevicesChanged={() => {}}
          onOpenLogReading={() => {}}
        />
      </NextIntlClientProvider>,
    );
    expect(screen.queryByRole("button", { name: /MQTT setup/i })).not.toBeInTheDocument();
  });

  it("never renders MqttSetupDialog for a virtual device and updates physical MQTT config with 15-min cadence hint", async () => {
    const user = userEvent.setup();
    const getSpy = vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: SAMPLE_MQTT_CONFIG,
      response: new Response(null, { status: 200 }),
    } as never);
    const patchSpy = vi.spyOn(apiClient, "PATCH").mockResolvedValue({
      data: HW_DEVICE,
      response: new Response(null, { status: 200 }),
    } as never);
    const onSaved = vi.fn();

    const { rerender } = renderWithIntl(
      <MqttSetupDialog device={VSIM_DEVICE} onOpenChange={() => {}} onSaved={onSaved} />,
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(getSpy).not.toHaveBeenCalled();

    rerender(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <MqttSetupDialog device={HW_DEVICE} onOpenChange={() => {}} onSaved={onSaved} />
      </NextIntlClientProvider>,
    );

    await waitFor(() => expect(screen.getByTestId("mqtt-canonical-topic")).toBeInTheDocument());
    expect(screen.getByText(/15–60 min publish intervals protect free hosting sleep budgets/i)).toBeInTheDocument();
    expect(screen.getByTestId("mqtt-emqx-sql")).toHaveTextContent(
      `SELECT timestamp, clientid, topic, payload FROM "loamgrid/${FARM_ID}/SENS-001/telemetry"`,
    );
    expect(screen.getByTestId("mqtt-sample-payload")).toHaveTextContent("<YOUR_DEVICE_SECRET>");

    // Mobile 390px overflow safety: copyable <pre> blocks stay constrained inside overflow-x-auto containers
    for (const tid of [
      "mqtt-canonical-topic",
      "mqtt-emqx-sql",
      "mqtt-sample-payload",
      "mqtt-mosquitto-cmd",
    ]) {
      const pre = screen.getByTestId(tid);
      expect(pre).toHaveClass("min-w-0", "max-w-full", "overflow-x-auto");
    }

    await user.selectOptions(screen.getByLabelText(/Hardware payload profile/i), "flat_kv_json");
    await user.selectOptions(screen.getByLabelText(/Minimum ingest interval/i), "1800");
    await user.click(screen.getByRole("button", { name: "Save MQTT settings" }));

    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1));
    expect(patchSpy).toHaveBeenCalledWith(
      "/api/v1/devices/{device_id}/mqtt",
      expect.objectContaining({
        params: { path: { device_id: HW_DEVICE_ID } },
        body: {
          mqtt_enabled: true,
          mqtt_payload_profile: "flat_kv_json",
          min_ingest_interval_seconds: 1800,
        },
      }),
    );
  });

  it("renders MqttIngestLogsPanel 24h KPI pills, sanitized table rows, and MEASURED provenance strip", async () => {
    vi.spyOn(apiClient, "GET").mockResolvedValue({
      data: SAMPLE_MQTT_LOGS,
      response: new Response(null, { status: 200 }),
    } as never);

    renderWithIntl(<MqttIngestLogsPanel farmId={FARM_ID} />);

    await waitFor(() => expect(screen.getByTestId("mqtt-kpi-accepted")).toBeInTheDocument());
    expect(screen.getByTestId("mqtt-kpi-accepted")).toHaveTextContent("Accepted (24h): 4");
    expect(screen.getByTestId("mqtt-kpi-throttled")).toHaveTextContent("Throttled (24h): 2");
    expect(screen.getByTestId("mqtt-kpi-rejected")).toHaveTextContent("Rejected (24h): 1");
    expect(screen.getByText("emqx_serverless")).toBeInTheDocument();
    expect(screen.getByText("cf_relay")).toBeInTheDocument();
    expect(screen.getByText("min_interval_throttled")).toBeInTheDocument();
    expect(screen.getByText("MEASURED")).toBeInTheDocument();
  });

  it("keeps static /methodology fallback synced with mqtt-webhook-v1.0", () => {
    const entry = FALLBACK_METHODOLOGY_DATA.formulas.find(
      (f) => f.id === "mqtt_hardware_gateway",
    );
    expect(entry).toBeDefined();
    expect(entry?.method_version).toBe("mqtt-webhook-v1.0");
    expect(entry?.data_kind).toBe("observed");
  });
});
