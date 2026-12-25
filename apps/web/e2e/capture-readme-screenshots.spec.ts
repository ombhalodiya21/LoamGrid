// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const WEB_URL = (process.env.WEB_URL || "http://localhost:3000").replace(/\/+$/, "");
const API_URL = (process.env.API_URL || "http://localhost:8000").replace(/\/+$/, "");
const MAILPIT_URL = (process.env.MAILPIT_URL || "http://localhost:8025").replace(/\/+$/, "");
const SCREENSHOT_DIR = path.resolve(__dirname, "../../../docs/assets/screenshots");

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

function resolveWorkerPython(): string {
  const repoRoot = path.resolve(__dirname, "../../..");
  const winVenv = path.join(repoRoot, ".venv", "Scripts", "python.exe");
  const posixVenv = path.join(repoRoot, ".venv", "bin", "python");
  if (fs.existsSync(winVenv)) return winVenv;
  if (fs.existsSync(posixVenv)) return posixVenv;
  return "python";
}

function runSatelliteFixtureSeeder(parcelId: string): void {
  const repoRoot = path.resolve(__dirname, "../../..");
  const scriptPath = path.join(
    repoRoot,
    "apps",
    "worker",
    "scripts",
    "seed_e2e_satellite_fixture.py",
  );
  const pythonBin = resolveWorkerPython();
  const out = execFileSync(pythonBin, [scriptPath, "--parcel-id", parcelId], {
    cwd: repoRoot,
    env: {
      ...process.env,
      DATABASE_URL:
        process.env.DATABASE_URL ||
        "postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
      S3_INTERNAL_ENDPOINT_URL:
        process.env.S3_INTERNAL_ENDPOINT_URL || "http://localhost:8333",
      S3_PUBLIC_ENDPOINT_URL:
        process.env.S3_PUBLIC_ENDPOINT_URL || "http://localhost:8333",
      S3_BUCKET: process.env.S3_BUCKET || "loamgrid-local",
      S3_ACCESS_KEY_ID: process.env.S3_ACCESS_KEY_ID || "loamgrid_local_key",
      S3_SECRET_ACCESS_KEY: process.env.S3_SECRET_ACCESS_KEY || "loamgrid_local_secret",
    },
    encoding: "utf8",
  });
  expect(out).toContain("SEEDED_OK");
}

function isoDaysAgo(daysAgo: number): string {
  const dt = new Date(Date.now() - daysAgo * 86_400_000);
  return dt.toISOString().slice(0, 10);
}

test.describe("README Daylight Screenshot Capture", () => {
  test("Captures 1440x900 desktop and 390x844 mobile screenshots from live local stack", async ({
    page,
  }) => {
    test.setTimeout(240_000);
    fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    // 1. Desktop 1440x900: Landing page (/)
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`${WEB_URL}/`, { waitUntil: "networkidle" });
    await expect(page.getByRole("heading", { name: /Know what to inspect next/i })).toBeVisible();
    await page.waitForTimeout(600);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "01-landing-daylight.png"),
      fullPage: false,
    });

    // 2. Desktop 1440x900: Public Demo (/demo) with ProvenancePopover open
    await page.goto(`${WEB_URL}/demo`, { waitUntil: "networkidle" });
    await expect(
      page.getByText("Public Demo Workspace · Seeded Read-Only Data").first(),
    ).toBeVisible();
    await page.waitForTimeout(800);
    const demoMethodBtn = page.getByRole("button", { name: "Method", exact: true }).first();
    await demoMethodBtn.click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.waitForTimeout(300);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "02-public-demo-provenance.png"),
      fullPage: false,
    });
    await page.keyboard.press("Escape");

    // 3. Mobile 390x844: Public Demo (/demo)
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(400);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "07-mobile-demo-daylight.png"),
      fullPage: false,
    });

    // Restore desktop 1440x900 for authenticated workspace captures
    await page.setViewportSize({ width: 1440, height: 900 });

    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const email = `readme-shot-${uniqueId}@example.org`;
    const password = "ReadmeShotPassword2026!";

    await registerVerifyAndLogin(page, {
      email,
      displayName: "Dr. Elena Vance",
      password,
    });

    await page.getByRole("button", { name: "Create farm" }).click();
    const createDialog = page.getByRole("dialog");
    await expect(createDialog).toBeVisible();
    await createDialog.getByLabel(/Farm name/i).fill("Valley View Agronomy Bench");
    await createDialog.getByRole("button", { name: "Create farm" }).click();
    await page.waitForURL(/\/app\/farms\/[0-9a-f-]{36}$/i);
    const farmUrl = page.url();

    // Import 2 realistic adjacent parcels
    await page.getByRole("button", { name: /Import GeoJSON/i }).first().click();
    const importDialog = page.getByRole("dialog");
    await expect(importDialog).toBeVisible();

    const geoJson = JSON.stringify({
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          properties: { name: "North Wheat Block", parcel_code: "VV-N1" },
          geometry: {
            type: "Polygon",
            coordinates: [
              [
                [70.800, 22.300],
                [70.808, 22.300],
                [70.808, 22.308],
                [70.800, 22.308],
                [70.800, 22.300],
              ],
            ],
          },
        },
        {
          type: "Feature",
          properties: { name: "East Soybean Terrace", parcel_code: "VV-E2" },
          geometry: {
            type: "Polygon",
            coordinates: [
              [
                [70.809, 22.300],
                [70.816, 22.300],
                [70.816, 22.307],
                [70.809, 22.307],
                [70.809, 22.300],
              ],
            ],
          },
        },
      ],
    });

    const importRespPromise = page.waitForResponse(
      (res) => res.url().includes("/parcels/import") && res.request().method() === "POST",
    );
    await importDialog.getByLabel(/Or paste GeoJSON JSON/i).fill(geoJson);
    await importDialog.getByRole("button", { name: /Validate & import/i }).click();
    const importResp = await importRespPromise;
    expect(importResp.status()).toBe(200);
    const importBody = (await importResp.json()) as {
      created_parcel_ids?: string[];
    };
    const northParcelId = importBody.created_parcel_ids?.[0];
    expect(northParcelId).toBeTruthy();
    await expect(importDialog).toBeHidden({ timeout: 15_000 });

    // Seed real SeaweedFS RGBA WebP + COG satellite passes on North Wheat Block
    runSatelliteFixtureSeeder(northParcelId!);

    // Reload farm workspace, select North Wheat Block, add Winter Wheat season
    await page.goto(farmUrl, { waitUntil: "networkidle" });
    await page.getByText("North Wheat Block").filter({ visible: true }).first().click();

    await page.getByRole("tab", { name: "Seasons" }).filter({ visible: true }).first().click();
    await page.getByRole("button", { name: /Add season/i }).filter({ visible: true }).first().click();
    const seasonDialog = page.getByRole("dialog");
    await expect(seasonDialog).toBeVisible();
    await seasonDialog.getByLabel(/Season year/i).fill(String(new Date().getUTCFullYear()));
    await seasonDialog.getByLabel(/FAO-56 crop preset/i).selectOption({ label: "Winter Wheat" });
    await seasonDialog.getByLabel(/Sowing date/i).fill(isoDaysAgo(28));
    await seasonDialog.getByRole("button", { name: /Save season/i }).click();
    await expect(seasonDialog).toBeHidden({ timeout: 15_000 });

    // Wait for enrichment weather_sync & soil_baseline if running, or proceed gracefully
    await page.getByRole("tab", { name: "Enrichment" }).filter({ visible: true }).first().click();
    const weatherRow = page
      .getByTestId("enrichment-row-enrichment.weather_sync")
      .filter({ visible: true })
      .first();
    await expect(weatherRow.getByText("Succeeded")).toBeVisible({ timeout: 45_000 });

    // 4. Screenshot 03: Living Map + Satellite Overlay (NDMI 20m native)
    await page.getByRole("tab", { name: "Satellite" }).filter({ visible: true }).first().click();
    await expect(page.getByTestId("index-card-ndmi").filter({ visible: true }).first()).toBeVisible({
      timeout: 15_000,
    });
    const overlayControls = page
      .getByTestId("spectral-overlay-controls")
      .filter({ visible: true })
      .first();
    await overlayControls.getByRole("tab", { name: "NDMI" }).click();
    await page.waitForTimeout(1500);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "03-living-map-satellite.png"),
      fullPage: false,
    });

    // 5. Screenshot 04: Weather & Water Tab (Spray Windows + FAO-56 + GDD)
    await page.getByRole("tab", { name: "Weather" }).filter({ visible: true }).first().click();
    await expect(page.getByText("Total ET0").filter({ visible: true }).first()).toBeVisible({
      timeout: 20_000,
    });
    await page.waitForTimeout(1000);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "04-weather-spray-fao56.png"),
      fullPage: false,
    });

    // 6. Screenshot 05: Soil Tab (SoilGrids ESTIMATED vs Lab CSV MEASURED)
    await page.getByRole("tab", { name: "Soil" }).filter({ visible: true }).first().click();
    await expect(
      page
        .getByText(/250 m global modeled baseline \(ISRIC SoilGrids v2\.0\)/i)
        .filter({ visible: true })
        .first(),
    ).toBeVisible({ timeout: 20_000 });

    await page.getByRole("button", { name: /Import CSV/i }).filter({ visible: true }).first().click();
    const csvDialog = page.getByRole("dialog");
    await expect(csvDialog).toBeVisible();
    const validCsv = [
      "sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph,organic_carbon_pct",
      "VV-LAB-01,2026-03-10,70.803,22.303,0,15,7.3,0.96",
      "VV-LAB-02,2026-03-11,70.805,22.305,15,30,7.5,0.78",
    ].join("\n");
    await csvDialog.getByLabel(/Or paste CSV content/i).fill(validCsv);
    await csvDialog.getByRole("button", { name: /Validate CSV \(Dry Run\)/i }).click();
    await expect(csvDialog.getByText(/2 sample\(s\) validated and ready to import/i)).toBeVisible({
      timeout: 10_000,
    });
    await csvDialog.getByRole("button", { name: /Import verified samples/i }).click();
    await expect(csvDialog).toBeHidden({ timeout: 15_000 });
    await expect(page.getByText("VV-LAB-01").filter({ visible: true }).first()).toBeVisible({
      timeout: 15_000,
    });
    await page.waitForTimeout(1000);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "05-soil-comparison.png"),
      fullPage: false,
    });

    // 7. Screenshot 06: Research & Reproducible Exports (/app/research)
    await page
      .locator('nav[aria-label="Workspace sections"] a[href="/app/research"]')
      .filter({ visible: true })
      .first()
      .click();
    await page.waitForURL(`${WEB_URL}/app/research`);
    await expect(
      page.getByRole("heading", { name: "Research & Reproducible Exports" }),
    ).toBeVisible();
    const bundleTitle = "Valley View Winter Wheat Provenance Pack";
    await page.getByLabel(/Dataset title/i).fill(bundleTitle);
    await page.getByLabel(/CSV Research Bundle/i).check();
    await page.getByRole("button", { name: "Generate provenance export" }).click();
    const exportRow = page.locator("tbody tr", { hasText: bundleTitle });
    await expect(exportRow).toBeVisible({ timeout: 15_000 });
    await expect(exportRow.getByText("Succeeded")).toBeVisible({ timeout: 90_000 });
    await page.waitForTimeout(600);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "06-research-exports.png"),
      fullPage: false,
    });
  });
});
