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

test.describe("Full-stack live Living-Map, GeoJSON import, seasons & quota E2E flow", () => {
  test("Sign up -> create farm -> reject bowtie -> import 2 parcels -> Map/Satellite -> seasons -> quota & archive", async ({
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
    const email = `parcels-${uniqueId}@example.org`;
    const password = "ParcelsE2EPassword2026!";
    const farmName = `Living Map Bench ${uniqueId}`;

    // 1. Sign up & verify user via Mailpit -> create a farm -> confirm under-60s onboarding overlay appears
    await registerVerifyAndLogin(page, {
      email,
      displayName: "Field Mapper",
      password,
    });

    await page.getByRole("button", { name: "Create farm" }).click();
    const createDialog = page.getByRole("dialog");
    await expect(createDialog).toBeVisible();
    await createDialog.getByLabel(/Farm name/i).fill(farmName);
    await createDialog.getByRole("button", { name: "Create farm" }).click();

    await page.waitForURL(/\/app\/farms\/[0-9a-f-]{36}$/i);
    const farmId = page.url().split("/").pop() ?? "";
    expect(farmId).toMatch(/^[0-9a-f-]{36}$/i);

    await expect(page.getByText("Under-60s Parcel Setup")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("Map your first parcel boundary")).toBeVisible();

    // 2. Open Import GeoJSON -> submit self-intersecting bowtie polygon -> confirm error alert & 0 parcels created
    await page.getByRole("button", { name: /Import GeoJSON/i }).first().click();
    const importDialog = page.getByRole("dialog");
    await expect(importDialog).toBeVisible();

    const bowtieGeoJson = JSON.stringify({
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          properties: { name: "Bowtie Failure Block" },
          geometry: {
            type: "Polygon",
            coordinates: [
              [
                [2.995, 44.995],
                [3.005, 45.005],
                [3.005, 44.995],
                [2.995, 45.005],
                [2.995, 44.995],
              ],
            ],
          },
        },
      ],
    });
    await importDialog.getByLabel(/Or paste GeoJSON JSON/i).fill(bowtieGeoJson);
    await importDialog.getByRole("button", { name: /Validate & import/i }).click();

    const errorAlert = importDialog.getByRole("alert");
    await expect(errorAlert).toBeVisible();
    await expect(errorAlert).toContainText("Bowtie Failure Block");
    await expect(errorAlert).toContainText(/Self-intersection/i);
    await expect(page.getByText("0 parcels").filter({ visible: true }).first()).toBeVisible();

    // 3. Submit valid 2-parcel GeoJSON FeatureCollection -> confirm both parcels appear in sidebar with geodesic areas
    const validTwoParcelGeoJson = JSON.stringify({
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          properties: { name: "Alpha Bench", parcel_code: "P-101" },
          geometry: {
            type: "Polygon",
            coordinates: [
              [
                [2.995, 44.995],
                [3.005, 44.995],
                [3.005, 45.005],
                [2.995, 45.005],
                [2.995, 44.995],
              ],
            ],
          },
        },
        {
          type: "Feature",
          properties: { name: "Beta Bench", parcel_code: "P-102" },
          geometry: {
            type: "Polygon",
            coordinates: [
              [
                [3.01, 44.995],
                [3.014, 44.995],
                [3.014, 44.999],
                [3.01, 44.999],
                [3.01, 44.995],
              ],
            ],
          },
        },
      ],
    });

    await importDialog.getByLabel(/Or paste GeoJSON JSON/i).fill(validTwoParcelGeoJson);
    await importDialog.getByRole("button", { name: /Validate & import/i }).click();
    await expect(importDialog).toBeHidden({ timeout: 15_000 });

    await expect(page.getByText("2 parcels").filter({ visible: true }).first()).toBeVisible();
    await expect(page.getByText("Alpha Bench").filter({ visible: true }).first()).toBeVisible();
    await expect(page.getByText("Beta Bench").filter({ visible: true }).first()).toBeVisible();
    await expect(page.getByText("87.62 ha").filter({ visible: true }).first()).toBeVisible();

    // 4. Toggle Map | Satellite back and forth 3 times -> confirm zero console errors and parcels remain rendered
    const mapBtn = page.getByRole("button", { name: "Map", exact: true }).filter({ visible: true }).first();
    const satBtn = page.getByRole("button", { name: "Satellite", exact: true }).filter({ visible: true }).first();
    await satBtn.click();
    await expect(satBtn).toHaveAttribute("aria-pressed", "true");
    await mapBtn.click();
    await expect(mapBtn).toHaveAttribute("aria-pressed", "true");
    await satBtn.click();
    await expect(satBtn).toHaveAttribute("aria-pressed", "true");
    await mapBtn.click();
    await expect(page.getByText("Alpha Bench").filter({ visible: true }).first()).toBeVisible();

    // 5. Add a 2025 Soybean season and 2026 Winter Wheat season -> confirm Prev: Soybean renders in rail
    await page.getByText("Alpha Bench").filter({ visible: true }).first().click();
    const seasonsTab = page.getByRole("tab", { name: "Seasons" }).filter({ visible: true }).first();
    await seasonsTab.click();

    await page.getByRole("button", { name: /Add season/i }).filter({ visible: true }).first().click();
    let seasonDialog = page.getByRole("dialog");
    await expect(seasonDialog).toBeVisible();
    await seasonDialog.getByLabel(/Season year/i).fill("2025");
    await seasonDialog.getByLabel(/FAO-56 crop preset/i).selectOption({ label: "Soybean" });
    await seasonDialog.getByLabel(/Sowing date/i).fill("2025-05-10");
    await seasonDialog.getByRole("button", { name: /Save season/i }).click();
    await expect(seasonDialog).toBeHidden();

    await page.getByRole("button", { name: /Add season/i }).filter({ visible: true }).first().click();
    seasonDialog = page.getByRole("dialog");
    await expect(seasonDialog).toBeVisible();
    await seasonDialog.getByLabel(/Season year/i).fill("2026");
    await seasonDialog.getByLabel(/FAO-56 crop preset/i).selectOption({ label: "Winter Wheat" });
    await seasonDialog.getByLabel(/Sowing date/i).fill("2025-10-15");
    await seasonDialog.getByRole("button", { name: /Save season/i }).click();
    await expect(seasonDialog).toBeHidden();

    await expect(page.getByText(/Prev:\s*Soybean/i).filter({ visible: true }).first()).toBeVisible({
      timeout: 15_000,
    });

    // 6. Verify QuotaUsageCard reflects 2 parcels used, then soft-archive 1 parcel via ConfirmDialog and confirm count drops to 1
    await page.goto(`${WEB_URL}/app/settings/members?farmId=${farmId}`, {
      waitUntil: "networkidle",
    });
    await expect(page.getByText("2 / 25")).toBeVisible();

    await page.goto(`${WEB_URL}/app/farms/${farmId}`, { waitUntil: "networkidle" });
    await page.getByText("Beta Bench").filter({ visible: true }).first().click();
    await page.getByRole("button", { name: /Archive parcel/i }).filter({ visible: true }).first().click();

    const confirmDialog = page.getByRole("dialog");
    await expect(confirmDialog).toBeVisible();
    await confirmDialog.getByRole("button", { name: /Archive parcel/i }).click();
    await expect(confirmDialog).toBeHidden();

    await expect(page.getByText("1 parcels").filter({ visible: true }).first()).toBeVisible({
      timeout: 15_000,
    });

    await page.goto(`${WEB_URL}/app/settings/members?farmId=${farmId}`, {
      waitUntil: "networkidle",
    });
    await expect(page.getByText("1 / 25")).toBeVisible();

    expect(pageErrors, "uncaught page errors").toEqual([]);
    expect(consoleErrors, "console.error calls").toEqual([]);
  });
});
