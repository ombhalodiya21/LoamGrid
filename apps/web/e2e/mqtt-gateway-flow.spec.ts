// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { execFileSync } from "node:child_process";
import crypto from "node:crypto";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const WEB_URL = (process.env.WEB_URL || "http://localhost:3000").replace(/\/+$/, "");
const API_URL = (process.env.API_URL || "http://localhost:8000").replace(/\/+$/, "");
const MAILPIT_URL = (process.env.MAILPIT_URL || "http://localhost:8025").replace(/\/+$/, "");
const MQTT_HMAC_SECRET =
  process.env.MQTT_HMAC_SECRET || "loamgrid-local-dev-mqtt-hmac-secret";

interface MailpitSummary {
  ID: string;
  Subject: string;
  To?: Array<{ Address?: string }>;
}

interface MailpitListResponse {
  messages?: MailpitSummary[];
}

interface MailpitMessageResponse {
  Text?: string;
  HTML?: string;
}

async function pollMailpitForLink(
  recipientEmail: string,
  subjectFragment: string,
  pathFragment: string,
  timeoutMs = 25_000,
): Promise<string> {
  const deadline = Date.now() + timeoutMs;
  const target = recipientEmail.toLowerCase();

  while (Date.now() < deadline) {
    const listResp = await fetch(`${MAILPIT_URL}/api/v1/messages`);
    if (listResp.ok) {
      const listData = (await listResp.json()) as MailpitListResponse;
      const match = (listData.messages ?? []).find((msg) => {
        const matchesRecipient = (msg.To ?? []).some(
          (addr) => addr.Address?.toLowerCase() === target,
        );
        const matchesSubject = msg.Subject.toLowerCase().includes(subjectFragment.toLowerCase());
        return matchesRecipient && matchesSubject;
      });

      if (match) {
        const detailResp = await fetch(`${MAILPIT_URL}/api/v1/message/${match.ID}`);
        if (detailResp.ok) {
          const detail = (await detailResp.json()) as MailpitMessageResponse;
          const body = detail.Text ?? detail.HTML ?? "";
          const regex = new RegExp(`https?://[^\\s"']+${pathFragment}\\?token=[A-Za-z0-9_-]+`);
          const urlMatch = body.match(regex);
          if (urlMatch) {
            return urlMatch[0];
          }
        }
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 400));
  }

  throw new Error(
    `Timed out waiting for Mailpit email to ${recipientEmail} (${subjectFragment})`,
  );
}

async function registerVerifyAndLogin(
  page: Page,
  {
    email,
    displayName,
    password,
  }: { email: string; displayName: string; password: string },
) {
  await page.goto(`${WEB_URL}/signup`, { waitUntil: "networkidle" });
  await page.getByLabel(/Display name/i).filter({ visible: true }).fill(displayName);
  await page.getByLabel(/Email address/i).filter({ visible: true }).fill(email);
  await page.getByLabel(/^Password/i).filter({ visible: true }).fill(password);
  await page.getByRole("button", { name: "Create free workspace" }).click();
  await expect(page.getByText("Check your inbox to verify your email")).toBeVisible();

  const verifyUrl = await pollMailpitForLink(email, "Verify your LoamGrid email", "/verify-email");
  const verifyToken = new URL(verifyUrl).searchParams.get("token");
  expect(verifyToken).toBeTruthy();

  await page.goto(`${WEB_URL}/verify-email?token=${verifyToken}`, { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Verify email address" }).click();
  await expect(page.getByText("Email verified")).toBeVisible();

  await page.goto(`${WEB_URL}/login`, { waitUntil: "networkidle" });
  await page.getByLabel(/Email address/i).filter({ visible: true }).fill(email);
  await page.getByLabel(/^Password/i).filter({ visible: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(`${WEB_URL}/app`);
}

async function publishMqttMessage(topic: string, payloadObj: Record<string, unknown>): Promise<"mosquitto" | "webhook"> {
  const payloadJson = JSON.stringify(payloadObj);
  const infraDir = path.resolve(__dirname, "../../../infra");

  try {
    execFileSync(
      "docker",
      [
        "compose",
        "--profile",
        "mqtt",
        "exec",
        "-T",
        "mosquitto",
        "mosquitto_pub",
        "-h",
        "localhost",
        "-p",
        "1883",
        "-q",
        "1",
        "-t",
        topic,
        "-m",
        payloadJson,
      ],
      { cwd: infraDir, stdio: "pipe", timeout: 10_000 },
    );
    return "mosquitto";
  } catch {
    // Fallback to HMAC-signed webhook delivery when Mosquitto container/CLI is unavailable in CI.
    const envelope = JSON.stringify({
      broker_source: "mosquitto_dev",
      topic,
      clientid: "playwright-ci-fallback",
      timestamp: Date.now(),
      payload: payloadObj,
    });
    const tsSec = Math.floor(Date.now() / 1000);
    const sigHex = crypto
      .createHmac("sha256", MQTT_HMAC_SECRET)
      .update(`${tsSec}.${envelope}`, "utf8")
      .digest("hex");

    const resp = await fetch(`${API_URL}/api/v1/telemetry/mqtt-webhook`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-LoamGrid-Timestamp": String(tsSec),
        "X-LoamGrid-Signature": `sha256=${sigHex}`,
        "X-MQTT-Topic": topic,
      },
      body: envelope,
    });
    expect(resp.ok, `Webhook fallback failed with HTTP ${resp.status}`).toBe(true);
    return "webhook";
  }
}

test.describe("Live MQTT Hardware Gateway -> WebSocket E2E flow", () => {
  test("Physical probe MQTT setup -> Mosquitto/HMAC live WS stream -> 60s cadence throttle -> sanitized 7d logs -> Researcher RBAC", async ({
    browser,
  }) => {
    test.setTimeout(120_000);
    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const emailA = `mqtt-admin-${uniqueId}@example.org`;
    const emailB = `mqtt-researcher-${uniqueId}@example.org`;
    const password = "MqttE2EPassword2026!";
    const farmName = `MQTT Gateway Farm ${uniqueId}`;

    const contextA = await browser.newContext();
    const contextB = await browser.newContext();
    const pageA = await contextA.newPage();
    const pageB = await contextB.newPage();

    const pageAErrors: string[] = [];
    const pageBErrors: string[] = [];
    pageA.on("pageerror", (err) => pageAErrors.push(err.message));
    pageB.on("pageerror", (err) => pageBErrors.push(err.message));

    const wsFrames: string[] = [];
    pageA.on("websocket", (ws) => {
      if (ws.url().includes("/api/v1/ws")) {
        ws.on("framereceived", (frame) => {
          wsFrames.push(String(frame.payload));
        });
      }
    });

    try {
      // 1. Register & verify User A (Admin) -> create farm -> import valid GeoJSON parcel
      await registerVerifyAndLogin(pageA, {
        email: emailA,
        displayName: "Gateway Admin",
        password,
      });

      await pageA.getByRole("button", { name: "Create farm" }).click();
      const createDialog = pageA.getByRole("dialog");
      await expect(createDialog).toBeVisible();
      await createDialog.getByLabel(/Farm name/i).fill(farmName);
      await createDialog.getByRole("button", { name: "Create farm" }).click();
      await pageA.waitForURL(/\/app\/farms\/[0-9a-f-]{36}$/i);
      const farmId = pageA.url().split("/").pop() ?? "";
      expect(farmId).toMatch(/^[0-9a-f-]{36}$/i);

      await pageA.getByRole("button", { name: /Import GeoJSON/i }).first().click();
      const importDialog = pageA.getByRole("dialog");
      await expect(importDialog).toBeVisible();
      const validGeoJson = JSON.stringify({
        type: "FeatureCollection",
        features: [
          {
            type: "Feature",
            properties: { name: "MQTT Test Block", parcel_code: "MQ-01" },
            geometry: {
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
          },
        ],
      });
      await importDialog.getByLabel(/Or paste GeoJSON JSON/i).fill(validGeoJson);
      await importDialog.getByRole("button", { name: /Validate & import/i }).click();
      await expect(importDialog).toBeHidden({ timeout: 15_000 });

      // 2. Open parcel -> Sensors & IoT tab -> verify Live WS pill
      await pageA.getByText("MQTT Test Block").filter({ visible: true }).first().click();
      await pageA.getByRole("tab", { name: "Sensors & IoT" }).filter({ visible: true }).first().click();

      const connPill = pageA.getByTestId("telemetry-connection-pill").filter({ visible: true }).first();
      await expect(connPill).toHaveAttribute("data-connection-state", "live", { timeout: 15_000 });

      // Create Virtual Simulator Node -> assert MQTT setup button is NOT rendered for it
      await pageA.getByRole("button", { name: "Add device" }).filter({ visible: true }).first().click();
      const vsimDialog = pageA.getByRole("dialog");
      await expect(vsimDialog).toBeVisible();
      await vsimDialog.getByRole("button", { name: /Virtual Simulator Node/i }).click();
      await vsimDialog.getByLabel(/Device code/i).fill("VSIM-MQ-1");
      await vsimDialog.getByLabel(/Device name/i).fill("Virtual Block Node");
      await vsimDialog.getByRole("button", { name: "Register device" }).click();
      await expect(vsimDialog).toBeHidden({ timeout: 15_000 });
      await expect(pageA.getByRole("button", { name: /MQTT setup/i })).toHaveCount(0);

      // Create Physical Soil Probe -> capture one-time device_secret
      await pageA.getByRole("button", { name: "Add device" }).filter({ visible: true }).first().click();
      const hwDialog = pageA.getByRole("dialog");
      await expect(hwDialog).toBeVisible();
      await hwDialog.getByLabel(/Device code/i).fill("PROBE-MQ-1");
      await hwDialog.getByLabel(/Device name/i).fill("Physical Soil Probe 1");
      const createDevRespPromise = pageA.waitForResponse(
        (res) => res.url().includes("/devices") && res.request().method() === "POST",
      );
      await hwDialog.getByRole("button", { name: "Register device" }).click();
      const createDevResp = await createDevRespPromise;
      expect(createDevResp.status()).toBe(201);
      const createDevJson = (await createDevResp.json()) as {
        device: { id: string };
        ingest_secret: string | null;
      };
      const physicalDeviceId = createDevJson.device.id;
      await expect(hwDialog).toBeHidden({ timeout: 15_000 });

      const secretBanner = pageA.getByTestId("device-ingest-secret-banner").filter({ visible: true }).first();
      await expect(secretBanner).toBeVisible();
      const capturedSecret = (await secretBanner.locator("code").textContent())?.trim() ?? "";
      expect(capturedSecret).toMatch(/^lgd_/);
      expect(capturedSecret).toBe(createDevJson.ingest_secret);

      // Exactly 1 MQTT setup button (only physical probe)
      const mqttSetupButtons = pageA.getByRole("button", { name: /MQTT setup/i }).filter({ visible: true });
      await expect(mqttSetupButtons).toHaveCount(1);

      // 3. Configure MQTT Gateway: enable, Flat Key-Value JSON, 60s interval
      await mqttSetupButtons.first().click();
      const mqttDialog = pageA.getByRole("dialog");
      await expect(mqttDialog).toBeVisible();
      await mqttDialog.getByLabel(/Enable MQTT Webhook Ingestion/i).check();
      await mqttDialog.getByLabel(/Hardware payload profile/i).selectOption("flat_kv_json");
      await mqttDialog.getByLabel(/Minimum ingest interval/i).selectOption("60");
      await mqttDialog.getByRole("button", { name: "Save MQTT settings" }).click();
      await expect(mqttDialog.getByText("MQTT gateway settings saved.")).toBeVisible({
        timeout: 10_000,
      });

      const expectedTopic = `loamgrid/${farmId}/PROBE-MQ-1/telemetry`;
      await expect(mqttDialog.getByTestId("mqtt-canonical-topic")).toHaveText(expectedTopic);
      await expect(mqttDialog.getByTestId("mqtt-emqx-sql")).toContainText(
        `SELECT timestamp, clientid, topic, payload FROM "${expectedTopic}"`,
      );
      await expect(mqttDialog).not.toContainText(capturedSecret);
      await mqttDialog.getByRole("button", { name: "Close" }).first().click();
      await expect(mqttDialog).toBeHidden();

      // 4. Keep ParcelSensorsTab open -> publish Packet #1 & verify live WS delivery without reload
      let sensorsReloadCount = 0;
      pageA.on("request", (req) => {
        if (req.url().includes("/sensors") && req.method() === "GET") {
          sensorsReloadCount += 1;
        }
      });

      await publishMqttMessage(expectedTopic, {
        device_secret: capturedSecret,
        soil_moisture_pct: 31.2,
        soil_temp_c: 24.5,
        battery_pct: 95,
      });

      await expect
        .poll(
          () =>
            wsFrames.some(
              (f) =>
                f.includes('"sensor.reading"') &&
                f.includes('"MEASURED"') &&
                f.includes("31.2"),
            ),
          { timeout: 20_000, message: "Expected live sensor.reading WS frame with 31.2" },
        )
        .toBe(true);

      await expect(
        pageA
          .getByLabel("Parcel sensor telemetry time-series chart")
          .filter({ visible: true })
          .first(),
      ).toBeVisible({ timeout: 15_000 });
      await expect(pageA.getByText("MEASURED").filter({ visible: true }).first()).toBeVisible();
      expect(sensorsReloadCount).toBe(0);

      // Publish Packet #2 2 seconds later (inside 60s cadence window -> throttled)
      await pageA.waitForTimeout(2_000);
      await publishMqttMessage(expectedTopic, {
        device_secret: capturedSecret,
        soil_moisture_pct: 31.8,
      });

      // 5. Open Hardware Gateway Logs (7d) -> verify Accepted (3 / 3) & Throttled, and zero raw secret leaks
      const logsRespPromise = pageA.waitForResponse(
        (res) => res.url().includes("/mqtt-logs") && res.request().method() === "GET",
      );
      await pageA
        .getByRole("tab", { name: "Hardware Gateway Logs (7d)" })
        .filter({ visible: true })
        .first()
        .click();
      const logsResp = await logsRespPromise;
      expect(logsResp.status()).toBe(200);
      const logsPayloadText = await logsResp.text();
      expect(logsPayloadText).not.toContain(capturedSecret);

      await expect
        .poll(
          async () => {
            await pageA.getByRole("button", { name: "Refresh logs" }).click();
            const bodyText = (await pageA.locator("body").textContent()) ?? "";
            return (
              bodyText.includes("Accepted") &&
              bodyText.includes("3 / 3") &&
              bodyText.includes("Throttled") &&
              bodyText.includes("min_interval_throttled")
            );
          },
          { timeout: 15_000, intervals: [1000] },
        )
        .toBe(true);

      await expect(pageA.locator("body")).not.toContainText(capturedSecret);

      // 6. Invite User B as researcher via Mailpit -> verify read-only Sensors & Logs, 403 on MQTT config
      await pageA.goto(`${WEB_URL}/app/settings/members?farmId=${farmId}`, {
        waitUntil: "networkidle",
      });
      await pageA.getByLabel(/Collaborator email/i).fill(emailB);
      await pageA.getByLabel(/Assigned role/i).selectOption("researcher");
      await pageA.getByRole("button", { name: "Send invitation" }).click();
      await expect(pageA.getByText(`Invitation sent to ${emailB}`)).toBeVisible();

      const inviteUrl = await pollMailpitForLink(
        emailB,
        "Invitation to join",
        "/invitations/accept",
      );
      const inviteToken = new URL(inviteUrl).searchParams.get("token");
      expect(inviteToken).toBeTruthy();

      await registerVerifyAndLogin(pageB, {
        email: emailB,
        displayName: "Researcher Bob",
        password,
      });

      await pageB.goto(`${WEB_URL}/invitations/accept?token=${inviteToken}`, {
        waitUntil: "networkidle",
      });
      await pageB.getByRole("button", { name: "Accept invitation" }).click();
      await pageB.waitForURL(`${WEB_URL}/app/farms/${farmId}`);

      await pageB.getByText("MQTT Test Block").filter({ visible: true }).first().click();
      await pageB.getByRole("tab", { name: "Sensors & IoT" }).filter({ visible: true }).first().click();

      await expect(
        pageB
          .getByLabel("Parcel sensor telemetry time-series chart")
          .filter({ visible: true })
          .first(),
      ).toBeVisible({ timeout: 15_000 });
      // Researcher cannot see MQTT setup configuration button
      await expect(pageB.getByRole("button", { name: /MQTT setup/i })).toHaveCount(0);

      // Researcher CAN view Hardware Gateway Logs (7d) (200)
      const userBLogsRespPromise = pageB.waitForResponse(
        (res) => res.url().includes("/mqtt-logs") && res.request().method() === "GET",
      );
      await pageB
        .getByRole("tab", { name: "Hardware Gateway Logs (7d)" })
        .filter({ visible: true })
        .first()
        .click();
      const userBLogsResp = await userBLogsRespPromise;
      expect(userBLogsResp.status()).toBe(200);
      await expect(pageB.getByTestId("mqtt-kpi-accepted")).toBeVisible();
      await expect(pageB.locator("body")).not.toContainText(capturedSecret);

      // Direct API check with User B token returns 403 on MQTT config routes
      const loginRespB = await fetch(`${API_URL}/api/v1/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: emailB, password }),
      });
      expect(loginRespB.status).toBe(200);
      const tokenB = ((await loginRespB.json()) as { access_token: string }).access_token;

      const cfgForbidden = await fetch(
        `${API_URL}/api/v1/devices/${physicalDeviceId}/mqtt-config`,
        { headers: { Authorization: `Bearer ${tokenB}` } },
      );
      expect(cfgForbidden.status).toBe(403);

      const patchForbidden = await fetch(
        `${API_URL}/api/v1/devices/${physicalDeviceId}/mqtt`,
        {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${tokenB}`,
          },
          body: JSON.stringify({
            mqtt_enabled: false,
            mqtt_payload_profile: "loamgrid_v1",
            min_ingest_interval_seconds: 300,
          }),
        },
      );
      expect(patchForbidden.status).toBe(403);

      expect(pageAErrors, "User A page errors").toEqual([]);
      expect(pageBErrors, "User B page errors").toEqual([]);
    } finally {
      await contextA.close();
      await contextB.close();
    }
  });
});
