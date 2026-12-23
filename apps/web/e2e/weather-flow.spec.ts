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

function isoDaysAgo(daysAgo: number): string {
  const dt = new Date(Date.now() - daysAgo * 86_400_000);
  return dt.toISOString().slice(0, 10);
}

test.describe("Live Weather, Season Recalculation & Unit-Switch E2E flow", () => {
  test("Import parcel (no season) -> INSUFFICIENT_INPUTS -> add Wheat season -> instant recompute -> Imperial units", async ({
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
    const email = `weather-e2e-${uniqueId}@example.org`;
    const password = "WeatherE2EPassword2026!";
    const farmName = `Weather Bench ${uniqueId}`;

    // 1. Register & verify user via Mailpit -> create farm -> import valid GeoJSON parcel (no initial season)
    await registerVerifyAndLogin(page, {
      email,
      displayName: "Agromet Auditor",
      password,
    });

    await page.getByRole("button", { name: "Create farm" }).click();
    const createDialog = page.getByRole("dialog");
    await expect(createDialog).toBeVisible();
    await createDialog.getByLabel(/Farm name/i).fill(farmName);
    await createDialog.getByRole("button", { name: "Create farm" }).click();
    await page.waitForURL(/\/app\/farms\/[0-9a-f-]{36}$/i);
    const farmUrl = page.url();

    await page.getByRole("button", { name: /Import GeoJSON/i }).first().click();
    const importDialog = page.getByRole("dialog");
    await expect(importDialog).toBeVisible();

    const validGeoJson = JSON.stringify({
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          properties: { name: "Agromet Test Block", parcel_code: "AG-01" },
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

    // Select parcel and wait for initial weather_sync job to succeed on the worker
    await page.getByText("Agromet Test Block").filter({ visible: true }).first().click();
    const enrichmentTab = page.getByRole("tab", { name: "Enrichment" }).filter({ visible: true }).first();
    await enrichmentTab.click();
    const weatherRow = page
      .getByTestId("enrichment-row-enrichment.weather_sync")
      .filter({ visible: true })
      .first();
    await expect(weatherRow.getByText("Succeeded")).toBeVisible({ timeout: 30_000 });

    // 2. Open Weather tab -> confirm honest INSUFFICIENT_INPUTS state with 1-click Season CTA
    const weatherTab = page.getByRole("tab", { name: "Weather" }).filter({ visible: true }).first();
    await weatherTab.click();

    await expect(
      page.getByText(/Water balance paused — add sowing date and FAO-56 crop preset/i).filter({ visible: true }).first(),
    ).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("INSUFFICIENT INPUTS").filter({ visible: true }).first()).toBeVisible();

    // 3. Click Configure in Seasons CTA -> add 2026 Winter Wheat season (25 days ago)
    await page.getByRole("button", { name: /Configure in Seasons/i }).filter({ visible: true }).first().click();
    await page.getByRole("button", { name: /Add season/i }).filter({ visible: true }).first().click();

    const seasonDialog = page.getByRole("dialog");
    await expect(seasonDialog).toBeVisible();
    await seasonDialog.getByLabel(/Season year/i).fill(String(new Date().getUTCFullYear()));
    await seasonDialog.getByLabel(/FAO-56 crop preset/i).selectOption({ label: "Winter Wheat" });
    await seasonDialog.getByLabel(/Sowing date/i).fill(isoDaysAgo(25));
    await seasonDialog.getByRole("button", { name: /Save season/i }).click();
    await expect(seasonDialog).toBeHidden({ timeout: 15_000 });

    // Return to Weather tab -> confirm instant recompute + Spray Windows + GDD + ProvenancePopover
    await weatherTab.click();
    await expect(page.getByText("Total ET0").filter({ visible: true }).first()).toBeVisible({
      timeout: 20_000,
    });
    await expect(page.getByText(/mm$/).filter({ visible: true }).first()).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByText(/°C-d/).filter({ visible: true }).first()).toBeVisible();
    await expect(page.getByText(/km\/h/).filter({ visible: true }).first()).toBeVisible();

    // Open ProvenancePopover cleanly
    const methodBtn = page.getByRole("button", { name: "Method", exact: true }).filter({ visible: true }).first();
    await methodBtn.click();
    const popover = page.getByRole("dialog");
    await expect(popover).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(popover).toBeHidden();

    // 4. Switch preferred_units to imperial in /app/settings/profile -> return to parcel -> verify °F, in, mph
    await page.goto(`${WEB_URL}/app/settings/profile`, { waitUntil: "networkidle" });
    await page.getByLabel(/Measurement Units/i).selectOption("imperial");
    await page.getByRole("button", { name: /Save preferences/i }).click();
    await expect(page.getByText("Profile preferences updated")).toBeVisible({ timeout: 10_000 });

    await page.goto(farmUrl, { waitUntil: "networkidle" });
    await page.getByText("Agromet Test Block").filter({ visible: true }).first().click();
    await page.getByRole("tab", { name: "Weather" }).filter({ visible: true }).first().click();

    await expect(page.getByText(/°F/).filter({ visible: true }).first()).toBeVisible({
      timeout: 20_000,
    });
    await expect(page.getByText(/\bin\b/).filter({ visible: true }).first()).toBeVisible();
    await expect(page.getByText(/mph/).filter({ visible: true }).first()).toBeVisible();

    expect(pageErrors, "uncaught page errors").toEqual([]);
    expect(consoleErrors, "console.error calls").toEqual([]);
  });
});
