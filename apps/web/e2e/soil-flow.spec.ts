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

test.describe("Live Soil Intelligence, Dry-Run CSV, Nutrient Balance & Archive E2E flow", () => {
  test("Import parcel + Wheat season -> SoilGrids disclosure -> CSV dry-run & commit -> Map/Satellite pins -> Nutrient balance -> Archive & reuse sample_code", async ({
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
    const email = `soil-e2e-${uniqueId}@example.org`;
    const password = "SoilE2EPassword2026!";
    const farmName = `Soil Audit Bench ${uniqueId}`;

    // 1. Register & verify user via Mailpit -> create farm -> import valid GeoJSON parcel + Winter Wheat season
    await registerVerifyAndLogin(page, {
      email,
      displayName: "Soil Auditor",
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
          properties: { name: "Soil Audit Block", parcel_code: "SL-01" },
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

    // Select parcel and add a Winter Wheat season
    await page.getByText("Soil Audit Block").filter({ visible: true }).first().click();
    await page.getByRole("tab", { name: "Seasons" }).filter({ visible: true }).first().click();
    await page.getByRole("button", { name: /Add season/i }).filter({ visible: true }).first().click();

    const seasonDialog = page.getByRole("dialog");
    await expect(seasonDialog).toBeVisible();
    await seasonDialog.getByLabel(/Season year/i).fill(String(new Date().getUTCFullYear()));
    await seasonDialog.getByLabel(/FAO-56 crop preset/i).selectOption({ label: "Winter Wheat" });
    await seasonDialog.getByLabel(/Sowing date/i).fill(isoDaysAgo(30));
    await seasonDialog.getByRole("button", { name: /Save season/i }).click();
    await expect(seasonDialog).toBeHidden({ timeout: 15_000 });

    // 2. Open Soil tab -> verify non-moisture 250 m SoilGrids disclosure renders cleanly
    const soilTab = page.getByRole("tab", { name: "Soil" }).filter({ visible: true }).first();
    await soilTab.click();

    await expect(
      page
        .getByText(/250 m global modeled baseline \(ISRIC SoilGrids v2\.0\)/i)
        .filter({ visible: true })
        .first(),
    ).toBeVisible({ timeout: 15_000 });
    await expect(
      page.getByText(/does not indicate live soil moisture/i).filter({ visible: true }).first(),
    ).toBeVisible();

    // 3. Open Import CSV dialog -> paste malformed CSV (bad pH 16.0 + out-of-parcel GPS) -> Dry Run
    await page.getByRole("button", { name: /Import CSV/i }).filter({ visible: true }).first().click();
    const csvDialog = page.getByRole("dialog");
    await expect(csvDialog).toBeVisible();

    const malformedCsv = [
      "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph",
      "BAD-PH,2026-03-10,70.805,22.305,0,15,16.0",
      "BAD-GPS,2026-03-10,70.900,22.400,0,15,7.2",
    ].join("\n");

    const csvTextarea = csvDialog.getByLabel(/Or paste CSV content/i);
    await csvTextarea.fill(malformedCsv);
    await csvDialog.getByRole("button", { name: /Validate CSV \(Dry Run\)/i }).click();

    await expect(csvDialog.getByText(/Validation found 2 error\(s\)/i)).toBeVisible({
      timeout: 10_000,
    });
    await expect(csvDialog.getByText(/16\.0.*must be/i)).toBeVisible();
    await expect(csvDialog.getByText(/more than 50 m outside parcel boundary/i)).toBeVisible();
    await expect(
      csvDialog.getByRole("button", { name: /Import verified samples/i }),
    ).toBeDisabled();

    // 4. Paste valid 2-sample CSV -> Dry Run passes -> commit -> verify both MEASURED samples + chart + Map/Satellite pins
    const validCsv = [
      "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph,organic_carbon_pct",
      "SOIL-01,2026-03-10,70.804,22.304,0,15,7.4,0.92",
      "SOIL-02,2026-03-11,70.806,22.306,15,30,7.6,0.75",
    ].join("\n");

    await csvTextarea.fill(validCsv);
    await csvDialog.getByRole("button", { name: /Validate CSV \(Dry Run\)/i }).click();
    await expect(csvDialog.getByText(/2 sample\(s\) validated and ready to import/i)).toBeVisible({
      timeout: 10_000,
    });

    const commitBtn = csvDialog.getByRole("button", { name: /Import verified samples/i });
    await expect(commitBtn).toBeEnabled();
    await commitBtn.click();
    await expect(csvDialog).toBeHidden({ timeout: 15_000 });

    await expect(page.getByText("SOIL-01").filter({ visible: true }).first()).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByText("SOIL-02").filter({ visible: true }).first()).toBeVisible();
    await expect(
      page
        .getByRole("img", { name: /Depth-Profile Comparison \(Non-Blended\)/i })
        .filter({ visible: true })
        .first(),
    ).toBeVisible();

    // Toggle Map <-> Satellite and confirm Soil samples layer visibility stays intact
    await page.getByRole("button", { name: "Satellite", exact: true }).click();
    await page.getByRole("button", { name: "Layers" }).click();
    const soilLayerCheckbox = page.getByRole("checkbox", { name: "Soil samples" });
    await expect(soilLayerCheckbox).toBeChecked();
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Map", exact: true }).click();

    // 5. NutrientBalanceCard: honest INSUFFICIENT_INPUTS before yield -> enter 5.0 t/ha -> verify IPNI/FAO + boundary note
    const calcBtn = page.getByRole("button", { name: /Calculate balance/i }).filter({ visible: true }).first();
    await calcBtn.click();
    await expect(
      page.getByText(/Nutrient balance paused — missing required inputs/i).filter({ visible: true }).first(),
    ).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText("INSUFFICIENT INPUTS").filter({ visible: true }).first()).toBeVisible();

    await page.getByLabel(/Target yield/i).filter({ visible: true }).first().fill("5.0");
    await calcBtn.click();

    await expect(page.getByText("105.0 kg/ha").filter({ visible: true }).first()).toBeVisible({
      timeout: 10_000,
    });
    const nbSection = page
      .getByRole("region", { name: /Partial Crop Nutrient Balance/i })
      .filter({ visible: true })
      .first();
    await expect(nbSection.getByText(/IPNI & FAO Crop Nutrient Removal Baselines/i)).toBeVisible();
    await nbSection.getByRole("button", { name: "Method", exact: true }).click();
    const nbPopover = page.getByRole("dialog");
    await expect(nbPopover).toBeVisible();
    await expect(nbPopover.getByText(/IPNI Nutrient Removal Calculator/i)).toBeVisible();
    await expect(nbPopover.getByText(/not a calibrated fertilizer prescription/i)).toBeVisible();
    await nbSection.getByRole("button", { name: "Method", exact: true }).click();
    await expect(nbPopover).toBeHidden();

    // 6. Soft-archive SOIL-01 via ConfirmDialog -> confirm disappears -> re-add SOIL-01 cleanly
    const soilSamplesSection = page.getByRole("region", { name: /Verified Laboratory Soil Samples/i }).filter({ visible: true }).first();
    const soil01Card = soilSamplesSection
      .locator("div")
      .filter({ hasText: "SOIL-01" })
      .filter({ has: page.getByRole("button", { name: /^Archive$/i }) })
      .last();
    await soil01Card.getByRole("button", { name: /^Archive$/i }).click();

    const confirmDialog = page.getByRole("dialog");
    await expect(confirmDialog).toBeVisible();
    await confirmDialog.getByRole("button", { name: /Archive sample/i }).click();
    await expect(confirmDialog).toBeHidden({ timeout: 10_000 });
    await expect(soilSamplesSection.getByText("SOIL-01")).toBeHidden({ timeout: 10_000 });

    // Re-adding the same archived sample_code succeeds without conflict
    await page.getByRole("button", { name: /Add lab sample/i }).filter({ visible: true }).first().click();
    const addDialog = page.getByRole("dialog");
    await expect(addDialog).toBeVisible();
    await addDialog.getByLabel(/Sample code/i).fill("SOIL-01");
    await addDialog.getByLabel(/Soil pH/i).fill("7.5");
    await addDialog.getByRole("button", { name: /Save lab sample/i }).click();
    await expect(addDialog).toBeHidden({ timeout: 15_000 });
    await expect(soilSamplesSection.getByText("SOIL-01")).toBeVisible({
      timeout: 10_000,
    });

    expect(pageErrors, "uncaught page errors").toEqual([]);
    expect(consoleErrors, "console.error calls").toEqual([]);
  });
});
