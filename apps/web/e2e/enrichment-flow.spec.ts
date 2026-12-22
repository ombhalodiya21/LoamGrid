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

test.describe("Live parcel-to-worker async enrichment E2E flow", () => {
  test("Import parcel -> worker drains jobs to Succeeded -> Refresh data re-queues -> /status shows all 4 providers", async ({
    page,
  }) => {
    test.setTimeout(90_000);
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
    const email = `enrich-${uniqueId}@example.org`;
    const password = "EnrichE2EPassword2026!";
    const farmName = `Enrichment Worker Bench ${uniqueId}`;

    // 1. Register & verify fresh user via Mailpit -> create a farm -> import a valid GeoJSON parcel
    await registerVerifyAndLogin(page, {
      email,
      displayName: "Enrichment Auditor",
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
          properties: { name: "Worker Enrichment Block", parcel_code: "WE-01" },
          geometry: {
            type: "Polygon",
            coordinates: [
              [
                [-93.626, 41.586],
                [-93.624, 41.586],
                [-93.624, 41.588],
                [-93.626, 41.588],
                [-93.626, 41.586],
              ],
            ],
          },
        },
      ],
    });

    await importDialog.getByLabel(/Or paste GeoJSON JSON/i).fill(validGeoJson);
    await importDialog.getByRole("button", { name: /Validate & import/i }).click();
    await expect(importDialog).toBeHidden({ timeout: 15_000 });

    // 2. Open ParcelInspectorDrawer Enrichment tab and confirm live worker settles all 3 pills to Succeeded
    await page.getByText("Worker Enrichment Block").filter({ visible: true }).first().click();
    const enrichmentTab = page.getByRole("tab", { name: "Enrichment" }).filter({ visible: true }).first();
    await enrichmentTab.click();

    const weatherRow = page.getByTestId("enrichment-row-enrichment.weather_sync").filter({ visible: true }).first();
    const soilRow = page.getByTestId("enrichment-row-enrichment.soil_baseline").filter({ visible: true }).first();
    const stacRow = page.getByTestId("enrichment-row-enrichment.satellite_discovery").filter({ visible: true }).first();

    await expect(weatherRow).toBeVisible();
    await expect(soilRow).toBeVisible();
    await expect(stacRow).toBeVisible();

    await expect(weatherRow.getByText("Succeeded")).toBeVisible({ timeout: 25_000 });
    await expect(soilRow.getByText("Succeeded")).toBeVisible({ timeout: 25_000 });
    await expect(stacRow.getByText("Succeeded")).toBeVisible({ timeout: 25_000 });

    // 3. Click Refresh data -> confirm jobs re-queue cleanly and settle back to Succeeded
    const refreshRespPromise = page.waitForResponse(
      (resp) =>
        resp.url().includes("/enrichment/refresh") &&
        resp.request().method() === "POST",
    );
    await page.getByRole("button", { name: /Refresh data/i }).filter({ visible: true }).first().click();
    const refreshResp = await refreshRespPromise;
    expect(refreshResp.status()).toBe(200);
    const refreshBody = (await refreshResp.json()) as {
      enrichment_summary: Array<{ status: string }>;
    };
    expect(refreshBody.enrichment_summary).toHaveLength(3);
    expect(refreshBody.enrichment_summary.every((s) => s.status === "queued")).toBe(true);

    await expect(weatherRow.getByText("Succeeded")).toBeVisible({ timeout: 25_000 });
    await expect(soilRow.getByText("Succeeded")).toBeVisible({ timeout: 25_000 });
    await expect(stacRow.getByText("Succeeded")).toBeVisible({ timeout: 25_000 });

    // 4. Open /status while signed in -> confirm all 4 providers render cleanly with zero console errors
    await page.goto(`${WEB_URL}/status`, { waitUntil: "networkidle" });
    await expect(page.getByText("External Provider Circuit Health")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("Open-Meteo", { exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("NASA POWER", { exact: true })).toBeVisible();
    await expect(page.getByText("ISRIC SoilGrids v2.0", { exact: true })).toBeVisible();
    await expect(page.getByText("Planetary Computer STAC", { exact: true })).toBeVisible();

    expect(pageErrors, "uncaught page errors").toEqual([]);
    expect(consoleErrors, "console.error calls").toEqual([]);
  });
});
