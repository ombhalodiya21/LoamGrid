// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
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

test.describe("Live Satellite Remote Sensing, SeaweedFS CORS WebP & Quota E2E flow", () => {
  test("Register & verify -> Import parcel -> Seed real SeaweedFS COGs/WebPs -> Inspect NDVI/NDMI/NDRE -> Basemap toggle -> [ pass step -> Anomaly jump -> Quota usage", async ({
    page,
  }) => {
    test.setTimeout(120_000);
    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    const pageErrors: string[] = [];
    const consoleErrors: string[] = [];
    const failedRasterCorsResponses: string[] = [];

    page.on("pageerror", (err) => pageErrors.push(err.message));
    page.on("console", (msg) => {
      if (msg.type() === "error") {
        consoleErrors.push(msg.text());
      }
    });
    page.on("response", (resp) => {
      const url = resp.url();
      if (url.includes("8333") && url.includes(".webp")) {
        if (resp.status() >= 400) {
          failedRasterCorsResponses.push(`${resp.status()} ${url}`);
        }
      }
    });

    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const email = `sat-e2e-${uniqueId}@example.org`;
    const password = "SatE2EPassword2026!";
    const farmName = `Satellite Bench ${uniqueId}`;

    // 1. Register & verify fresh user via Mailpit -> create farm -> import valid GeoJSON parcel
    await registerVerifyAndLogin(page, {
      email,
      displayName: "Satellite Auditor",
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
          properties: { name: "Satellite Audit Block", parcel_code: "SAT-01" },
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
    const importBody = (await importResp.json()) as {
      created_parcel_ids?: string[];
    };
    const parcelId = importBody.created_parcel_ids?.[0];
    expect(parcelId).toBeTruthy();
    await expect(importDialog).toBeHidden({ timeout: 15_000 });

    // Invoke deterministic fixture seeder to write real SeaweedFS RGBA WebPs + COGs + PostGIS rows
    runSatelliteFixtureSeeder(parcelId!);

    // 2. Reload /app/farms/[farmId] -> select parcel -> open Satellite tab -> confirm stats & zero CORS errors
    await page.goto(farmUrl, { waitUntil: "networkidle" });
    await page.getByText("Satellite Audit Block").filter({ visible: true }).first().click();

    const satelliteTab = page
      .getByRole("tab", { name: "Satellite" })
      .filter({ visible: true })
      .first();
    await satelliteTab.click();

    await expect(page.getByTestId("index-card-ndvi").filter({ visible: true }).first()).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByTestId("index-card-ndmi").filter({ visible: true }).first()).toBeVisible();
    await expect(page.getByTestId("index-card-evi").filter({ visible: true }).first()).toBeVisible();
    await expect(page.getByTestId("index-card-ndre").filter({ visible: true }).first()).toBeVisible();
    await expect(
      page.getByTestId("spectral-overlay-controls").filter({ visible: true }).first(),
    ).toBeVisible();

    // Verify SeaweedFS WebP fetch succeeds with Access-Control-Allow-Origin
    expect(failedRasterCorsResponses).toEqual([]);

    // 3. Switch active index to NDMI and NDRE -> confirm 20m native disclosure chip & Copernicus attribution
    const overlayControls = page
      .getByTestId("spectral-overlay-controls")
      .filter({ visible: true })
      .first();
    await overlayControls.getByRole("tab", { name: "NDMI" }).click();
    await expect(
      overlayControls.getByTestId("legend-20m-native-badge"),
    ).toHaveText(/20m native/i);

    await overlayControls.getByRole("tab", { name: "NDRE" }).click();
    await expect(
      overlayControls.getByTestId("legend-20m-native-badge"),
    ).toHaveText(/20m native/i);

    const methodBtn = page
      .getByRole("button", { name: "Method", exact: true })
      .filter({ visible: true })
      .first();
    await methodBtn.click();
    const popover = page.getByRole("dialog");
    await expect(popover).toBeVisible();
    await expect(popover.getByText(/Contains modified Copernicus Sentinel data/i)).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(popover).toBeHidden();

    // 4. Toggle Map | Satellite basemap twice -> confirm zero console errors and overlay stays active
    const mapBtn = page.getByRole("button", { name: "Map", exact: true }).filter({ visible: true }).first();
    const satBtn = page
      .getByRole("button", { name: "Satellite", exact: true })
      .filter({ visible: true })
      .first();
    await satBtn.click();
    await mapBtn.click();
    await satBtn.click();
    await mapBtn.click();
    await expect(overlayControls).toBeVisible();

    // 5. Press [ keyboard shortcut to step older to the cloudy UNAVAILABLE pass
    // Ensure focus is not inside an editable input or dialog
    await page.getByText("Sentinel-2 Pass Timeline").filter({ visible: true }).first().click();
    await page.keyboard.press("[");
    await expect(
      page.getByTestId("scene-unavailable-card").filter({ visible: true }).first(),
    ).toBeVisible({ timeout: 10_000 });
    await expect(
      page.getByText(/Scene unavailable — cloud\/shadow masked by SCL v1\.0/i).filter({ visible: true }).first(),
    ).toBeVisible();

    // 6. Click the evidence-linked NDMI drop card -> jumps cleanly back to the ready pass
    await expect(
      page.getByText(/Canopy Water Stress \(NDMI drop\)/i).filter({ visible: true }).first(),
    ).toBeVisible();
    await page.getByRole("button", { name: /Inspect pass/i }).filter({ visible: true }).first().click();
    await expect(page.getByTestId("scene-unavailable-card")).toBeHidden({ timeout: 10_000 });
    await expect(page.getByTestId("index-card-ndmi").filter({ visible: true }).first()).toBeVisible();

    // 7. Open /app/settings/members -> confirm QuotaUsageCard displays non-zero storage_mb_used
    await page.goto(`${WEB_URL}/app/settings/members`, { waitUntil: "networkidle" });
    await expect(page.getByText("Resource Quotas & Usage")).toBeVisible({ timeout: 15_000 });
    const storageRow = page.getByText("Object storage").locator("..");
    await expect(storageRow).toContainText(/\d+\.\d+\s*\/\s*250\.0 MB/);
    const storageText = await storageRow.textContent();
    expect(storageText).not.toContain("0.0 / 250.0 MB");

    expect(pageErrors, "uncaught page errors").toEqual([]);
    expect(consoleErrors, "console.error calls").toEqual([]);
  });
});
