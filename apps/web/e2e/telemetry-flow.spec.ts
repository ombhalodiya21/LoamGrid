// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { expect, test, type Page } from "@playwright/test";

const WEB_URL = (process.env.WEB_URL || "http://localhost:3000").replace(/\/+$/, "");
const API_URL = (process.env.API_URL || "http://localhost:8000").replace(/\/+$/, "");
const MAILPIT_URL = (process.env.MAILPIT_URL || "http://localhost:8025").replace(/\/+$/, "");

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

test.describe("Live Telemetry, WebSocket Stream & Epistemic Isolation E2E flow", () => {
  test("Register & verify -> Import parcel -> Live WS stream -> Virtual simulator -> Physical probe + manual observed reading -> Basemap toggle -> Visibility sleep/wake -> Archive & code reuse", async ({
    page,
  }) => {
    test.setTimeout(120_000);
    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    const pageErrors: string[] = [];
    const consoleErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));
    page.on("console", (msg) => {
      if (msg.type() === "error") {
        consoleErrors.push(msg.text());
      }
    });

    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const email = `telemetry-e2e-${uniqueId}@example.org`;
    const password = "TelemetryE2EPassword2026!";
    const farmName = `Telemetry Bench ${uniqueId}`;

    // 1. Register & verify fresh user via Mailpit -> create farm -> import GeoJSON parcel
    await registerVerifyAndLogin(page, {
      email,
      displayName: "Telemetry Auditor",
      password,
    });

    await page.getByRole("button", { name: "Create farm" }).click();
    const createDialog = page.getByRole("dialog");
    await expect(createDialog).toBeVisible();
    await createDialog.getByLabel(/Farm name/i).fill(farmName);
    await createDialog.getByRole("button", { name: "Create farm" }).click();
    await page.waitForURL(/\/app\/farms\/[0-9a-f-]{36}$/i);

    await page.getByRole("button", { name: /Import GeoJSON/i }).first().click();
    const importDialog = page.getByRole("dialog");
    await expect(importDialog).toBeVisible();

    const validGeoJson = JSON.stringify({
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          properties: { name: "Telemetry Audit Block", parcel_code: "TEL-01" },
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

    const importRespPromise = page.waitForResponse(
      (res) => res.url().includes("/parcels/import") && res.request().method() === "POST",
    );
    await importDialog.getByLabel(/Or paste GeoJSON JSON/i).fill(validGeoJson);
    await importDialog.getByRole("button", { name: /Validate & import/i }).click();
    const importResp = await importRespPromise;
    expect(importResp.status()).toBe(200);
    await expect(importDialog).toBeHidden({ timeout: 15_000 });

    // 2. Select parcel -> open Sensors & IoT tab -> verify Live stream WS handshake
    await page.getByText("Telemetry Audit Block").filter({ visible: true }).first().click();
    const sensorsTab = page
      .getByRole("tab", { name: "Sensors & IoT" })
      .filter({ visible: true })
      .first();
    await sensorsTab.click();

    const connPill = page
      .getByTestId("telemetry-connection-pill")
      .filter({ visible: true })
      .first();
    await expect(connPill).toHaveAttribute("data-connection-state", "live", {
      timeout: 15_000,
    });
    await expect(connPill).toContainText("Live stream");

    // 3. Create a Virtual Sensor Node via Add device dialog (pre-filled from label_point)
    await page.getByRole("button", { name: "Add device" }).filter({ visible: true }).first().click();
    const addDeviceDialog = page.getByRole("dialog");
    await expect(addDeviceDialog).toBeVisible();
    await addDeviceDialog
      .getByRole("button", { name: /Virtual Simulator Node/i })
      .click();
    await addDeviceDialog.getByLabel(/Device code/i).fill("VSIM-E2E-1");
    await addDeviceDialog.getByLabel(/Device name/i).fill("Virtual E2E Node");
    await addDeviceDialog.getByRole("button", { name: "Register device" }).click();
    await expect(addDeviceDialog).toBeHidden({ timeout: 15_000 });

    await expect(page.getByText("VSIM-E2E-1").filter({ visible: true }).first()).toBeVisible();
    await expect(
      page.getByTestId("virtual-simulator-banner").filter({ visible: true }).first(),
    ).toBeVisible();

    // 4. Run Drought stress simulation -> confirm SYNTHETIC banner & chart renders without full page reload
    await page
      .getByRole("button", { name: "Drought stress" })
      .filter({ visible: true })
      .first()
      .click();
    await page
      .getByRole("button", { name: "Run scenario" })
      .filter({ visible: true })
      .first()
      .click();

    await expect(
      page
        .getByLabel("Parcel sensor telemetry time-series chart")
        .filter({ visible: true })
        .first(),
    ).toBeVisible({ timeout: 15_000 });

    // 5. Create Physical Soil Probe -> confirm one-time secret banner -> log manual observed reading
    await page.getByRole("button", { name: "Add device" }).filter({ visible: true }).first().click();
    const addHwDialog = page.getByRole("dialog");
    await expect(addHwDialog).toBeVisible();
    await addHwDialog.getByLabel(/Device code/i).fill("SENS-E2E-1");
    await addHwDialog.getByLabel(/Device name/i).fill("Physical Probe E2E");
    await addHwDialog.getByRole("button", { name: "Register device" }).click();
    await expect(addHwDialog).toBeHidden({ timeout: 15_000 });

    const secretBanner = page
      .getByTestId("device-ingest-secret-banner")
      .filter({ visible: true })
      .first();
    await expect(secretBanner).toBeVisible({ timeout: 10_000 });
    await expect(secretBanner).toContainText("lgd_");

    await page.getByRole("button", { name: "Log reading" }).filter({ visible: true }).first().click();
    const addReadingDialog = page.getByRole("dialog");
    await expect(addReadingDialog).toBeVisible();
    await addReadingDialog.getByLabel(/Measured value/i).fill("31.5");
    await addReadingDialog.getByRole("button", { name: "Save observed reading" }).click();
    await expect(addReadingDialog).toBeHidden({ timeout: 15_000 });

    // Confirm both MEASURED and SYNTHETIC ProvenanceStrip footers appear separately
    await expect(page.getByText("MEASURED").filter({ visible: true }).first()).toBeVisible();
    await expect(page.getByText("SYNTHETIC").filter({ visible: true }).first()).toBeVisible();

    // 6. Toggle Map | Satellite basemap twice -> zero errors
    const mapBtn = page.getByRole("button", { name: "Map", exact: true }).filter({ visible: true }).first();
    const satBtn = page
      .getByRole("button", { name: "Satellite", exact: true })
      .filter({ visible: true })
      .first();
    await satBtn.click();
    await mapBtn.click();
    await satBtn.click();
    await mapBtn.click();

    // 7. Simulated visibilitychange to hidden and back to visible -> clean pause & reconnect
    await page.evaluate(() => {
      Object.defineProperty(document, "visibilityState", {
        configurable: true,
        get: () => "hidden",
      });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await expect(connPill).toHaveAttribute("data-connection-state", "paused", {
      timeout: 5_000,
    });

    await page.evaluate(() => {
      Object.defineProperty(document, "visibilityState", {
        configurable: true,
        get: () => "visible",
      });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await expect(connPill).toHaveAttribute("data-connection-state", "live", {
      timeout: 15_000,
    });

    // 8. Soft-archive virtual device via ConfirmDialog and reuse its device_code
    const archiveBtns = page.getByRole("button", { name: "Archive" }).filter({ visible: true });
    await archiveBtns.last().click();
    const confirmArchive = page.getByRole("dialog");
    await expect(confirmArchive).toBeVisible();
    await expect(confirmArchive).toContainText("VSIM-E2E-1");
    await confirmArchive.getByRole("button", { name: "Archive device" }).click();
    await expect(confirmArchive).toBeHidden({ timeout: 15_000 });
    await expect(page.getByText("VSIM-E2E-1")).toHaveCount(0);

    // Reuse VSIM-E2E-1 code
    await page.getByRole("button", { name: "Add device" }).filter({ visible: true }).first().click();
    const reuseDialog = page.getByRole("dialog");
    await expect(reuseDialog).toBeVisible();
    await reuseDialog.getByRole("button", { name: /Virtual Simulator Node/i }).click();
    await reuseDialog.getByLabel(/Device code/i).fill("VSIM-E2E-1");
    await reuseDialog.getByLabel(/Device name/i).fill("Reused Virtual Node");
    await reuseDialog.getByRole("button", { name: "Register device" }).click();
    await expect(reuseDialog).toBeHidden({ timeout: 15_000 });
    await expect(page.getByText("Reused Virtual Node").filter({ visible: true }).first()).toBeVisible();

    expect(pageErrors, "uncaught page errors").toEqual([]);
    expect(consoleErrors, "console.error calls").toEqual([]);
  });
});
