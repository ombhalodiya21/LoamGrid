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
): Promise<string> {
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

  let accessToken = "";
  const tokenListener = async (resp: import("@playwright/test").Response) => {
    if (resp.url().includes("/api/v1/auth/login") && resp.status() === 200) {
      const json = (await resp.json().catch(() => null)) as { access_token?: string } | null;
      if (json?.access_token) accessToken = json.access_token;
    }
  };
  page.on("response", tokenListener);

  await page.goto(`${WEB_URL}/login`, { waitUntil: "networkidle" });
  await page.getByLabel(/Email address/i).filter({ visible: true }).fill(email);
  await page.getByLabel(/^Password/i).filter({ visible: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(`${WEB_URL}/app`);
  page.off("response", tokenListener);
  expect(accessToken).toBeTruthy();
  return accessToken;
}

function resolveWorkerPython(): string {
  const repoRoot = path.resolve(__dirname, "../../..");
  const winVenv = path.join(repoRoot, ".venv", "Scripts", "python.exe");
  const posixVenv = path.join(repoRoot, ".venv", "bin", "python");
  if (fs.existsSync(winVenv)) return winVenv;
  if (fs.existsSync(posixVenv)) return posixVenv;
  return "python";
}

function runWeatherFixtureSeeder(parcelId: string): void {
  const repoRoot = path.resolve(__dirname, "../../..");
  const scriptPath = path.join(
    repoRoot,
    "apps",
    "worker",
    "scripts",
    "seed_e2e_weather_fixture.py",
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

test.describe("Live Operations, Inventory, FAO-56 Irrigation Bridge & Economics E2E flow", () => {
  test("Catalog -> Lot -> Urea App + NPK Bridge -> Irrigation -> FAO-56 -> Spray PHI + Harvest -> Economics -> Archive Restore", async ({
    page,
  }) => {
    test.setTimeout(150_000);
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
    const email = `ops-e2e-${uniqueId}@example.org`;
    const password = "OpsE2EPassword2026!";
    const farmName = `Ops Ledger Bench ${uniqueId}`;

    // 1. Register & verify fresh user via Mailpit -> create Asia/Kolkata farm -> import parcel -> add 2026 Winter Wheat season
    const accessToken = await registerVerifyAndLogin(page, {
      email,
      displayName: "Operations Auditor",
      password,
    });

    await page.getByRole("button", { name: "Create farm" }).click();
    const createDialog = page.getByRole("dialog");
    await expect(createDialog).toBeVisible();
    await createDialog.getByLabel(/Farm name/i).fill(farmName);
    await createDialog.getByLabel(/Country/i).selectOption("IN");
    await createDialog.getByLabel("IANA timezone").selectOption("Asia/Kolkata");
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
          properties: { name: "Ops Wheat Block", parcel_code: "OP-01" },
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

    // Select parcel and read parcelId from deep link
    await page.getByText("Ops Wheat Block").filter({ visible: true }).first().click();
    const fullMapHref = await page
      .locator('a[href*="/app/parcels/"]')
      .first()
      .getAttribute("href");
    expect(fullMapHref).toBeTruthy();
    const parcelIdMatch = fullMapHref!.match(/\/app\/parcels\/([0-9a-f-]{36})/i);
    expect(parcelIdMatch).toBeTruthy();
    const parcelId = parcelIdMatch![1]!;

    // Add 2026 Winter Wheat season (sowing date 20 days ago)
    const seasonsTab = page.getByRole("tab", { name: "Seasons" }).filter({ visible: true }).first();
    await seasonsTab.click();
    await page.getByRole("button", { name: /Add season/i }).filter({ visible: true }).first().click();
    const seasonDialog = page.getByRole("dialog");
    await expect(seasonDialog).toBeVisible();
    await seasonDialog.getByLabel(/Season year/i).fill("2026");
    await seasonDialog.getByLabel(/FAO-56 crop preset/i).selectOption({ label: "Winter Wheat" });
    await seasonDialog.getByLabel(/Sowing date/i).fill(isoDaysAgo(20));
    await seasonDialog.getByRole("button", { name: /Save season/i }).click();
    await expect(seasonDialog).toBeHidden({ timeout: 15_000 });

    // 2. Seed deterministic weather records and verify initial irrigation_mm == 0
    runWeatherFixtureSeeder(parcelId);
    const targetIrrDate = isoDaysAgo(1);
    const initialWbResp = await fetch(`${API_URL}/api/v1/parcels/${parcelId}/water-balance`, {
      headers: { Authorization: `Bearer ${accessToken}` },
    });
    expect(initialWbResp.ok).toBe(true);
    const initialWbJson = (await initialWbResp.json()) as {
      data: { days: Array<{ balance_date: string; irrigation_mm: number }> };
    };
    const initialDay = initialWbJson.data.days.find((d) => d.balance_date === targetIrrDate);
    expect(initialDay).toBeTruthy();
    expect(initialDay!.irrigation_mm).toBe(0);

    // 3. Open /app/operations -> add Urea 46-0-0 and Azoxystrobin -> receive 500 kg Urea lot
    await page.goto(`${WEB_URL}/app/operations`, { waitUntil: "networkidle" });
    await expect(
      page.getByRole("heading", { name: "Operations, Inventory & Economics" }).first(),
    ).toBeVisible();

    await page.getByRole("tab", { name: "Input Catalog" }).click();

    // Add Urea 46-0-0
    await page.getByRole("button", { name: "Add input" }).click();
    let dlg = page.getByRole("dialog");
    await dlg.getByLabel(/Product or input name/i).fill("Urea 46-0-0");
    await dlg.getByLabel(/Category/i).selectOption("fertilizer");
    await dlg.getByLabel(/Canonical unit/i).selectOption("kg");
    await dlg.getByLabel(/^N %/i).fill("46");
    await dlg.getByRole("button", { name: "Save input" }).click();
    await expect(dlg).toBeHidden({ timeout: 15_000 });

    // Add Azoxystrobin (phi_days=14, rei_hours=12)
    await page.getByRole("button", { name: "Add input" }).click();
    dlg = page.getByRole("dialog");
    await dlg.getByLabel(/Product or input name/i).fill("Azoxystrobin");
    await dlg.getByLabel(/Category/i).selectOption("crop_protection");
    await dlg.getByLabel(/Canonical unit/i).selectOption("l");
    await dlg.getByLabel(/PHI \(days\)/i).fill("14");
    await dlg.getByLabel(/REI \(hours\)/i).fill("12");
    await dlg.getByRole("button", { name: "Save input" }).click();
    await expect(dlg).toBeHidden({ timeout: 15_000 });

    // Receive 500 kg Urea lot ($0.50/kg, USD)
    await page.getByRole("tab", { name: "Inventory Lots" }).click();
    await page.getByRole("button", { name: "Receive stock lot" }).click();
    dlg = page.getByRole("dialog");
    await dlg.getByLabel(/Catalog input/i).selectOption({ label: "Urea 46-0-0 (kg)" });
    await dlg.getByLabel(/Batch \/ lot code/i).fill("UREA-E2E-01");
    await dlg.getByLabel(/Initial quantity/i).fill("500");
    await dlg.getByLabel(/Unit cost/i).fill("0.50");
    await dlg.getByLabel(/^Currency$/i).fill("USD");
    await dlg.getByLabel(/Purchase date/i).fill(isoDaysAgo(5));
    await dlg.getByRole("button", { name: "Receive lot" }).click();
    await expect(dlg).toBeHidden({ timeout: 15_000 });
    await expect(page.getByText("500.00 / 500.00 kg")).toBeVisible();

    // 4. Log 150 kg Urea application -> stock drops to 350 kg & $75.00 auto CostEntry appears
    await page.getByRole("tab", { name: "Application Journal" }).click();
    await page.getByRole("button", { name: "Log application" }).click();
    dlg = page.getByRole("dialog");
    await dlg.getByLabel(/Operation type/i).selectOption("fertilization");
    await dlg.getByLabel(/Draw from inventory lot/i).selectOption({
      label: "UREA-E2E-01 · Urea 46-0-0 (500.00 kg)",
    });
    await dlg.getByLabel(/Total quantity/i).fill("150");
    await dlg.getByLabel(/Applied timestamp/i).fill(`${targetIrrDate}T08:00`);
    await dlg.getByRole("button", { name: "Log application" }).filter({ visible: true }).click();
    await expect(dlg).toBeHidden({ timeout: 15_000 });

    await page.getByRole("tab", { name: "Inventory Lots" }).click();
    await expect(page.getByText("350.00 / 500.00 kg")).toBeVisible({ timeout: 15_000 });

    await page.getByRole("tab", { name: "Costs & Harvests" }).click();
    await expect(page.getByText("$75.00")).toBeVisible({ timeout: 15_000 });

    // Open parcel Soil tab -> Load from application logs -> verify N pre-fills
    await page.goto(farmUrl, { waitUntil: "networkidle" });
    await page.getByText("Ops Wheat Block").filter({ visible: true }).first().click();
    await page.getByRole("tab", { name: "Soil" }).filter({ visible: true }).first().click();
    await page.getByRole("button", { name: /Load from application logs/i }).click();
    await expect(
      page.getByText(/Pre-filled from 1 logged fertilizer application/i),
    ).toBeVisible({ timeout: 15_000 });
    const nInputVal = await page.getByLabel(/Applied N/i).inputValue();
    expect(Number.parseFloat(nInputVal)).toBeGreaterThan(0);

    // 5. Log 25 mm Irrigation on targetIrrDate -> verify FAO-56 water balance shows 25.0 mm
    await page.goto(`${WEB_URL}/app/operations`, { waitUntil: "networkidle" });
    await page.getByRole("tab", { name: "Application Journal" }).click();
    await page.getByRole("button", { name: "Log application" }).click();
    dlg = page.getByRole("dialog");
    await dlg.getByLabel(/Operation type/i).selectOption("irrigation");
    await dlg.getByLabel(/^Unit$/i).selectOption("mm");
    await dlg.getByLabel(/Total quantity/i).fill("25");
    await dlg.getByLabel(/Applied timestamp/i).fill(`${targetIrrDate}T06:00`);
    await dlg.getByRole("button", { name: "Log application" }).filter({ visible: true }).click();
    await expect(dlg).toBeHidden({ timeout: 15_000 });

    const updatedWbResp = await fetch(`${API_URL}/api/v1/parcels/${parcelId}/water-balance`, {
      headers: { Authorization: `Bearer ${accessToken}` },
    });
    expect(updatedWbResp.ok).toBe(true);
    const updatedWbJson = (await updatedWbResp.json()) as {
      data: { days: Array<{ balance_date: string; irrigation_mm: number }> };
    };
    const updatedDay = updatedWbJson.data.days.find((d) => d.balance_date === targetIrrDate);
    expect(updatedDay).toBeTruthy();
    expect(updatedDay!.irrigation_mm).toBe(25);

    // Open parcel Weather tab cleanly to verify UI renders water balance
    await page.goto(farmUrl, { waitUntil: "networkidle" });
    await page.getByText("Ops Wheat Block").filter({ visible: true }).first().click();
    await page.getByRole("tab", { name: "Weather" }).filter({ visible: true }).first().click();
    await expect(page.getByText("Total ET0").filter({ visible: true }).first()).toBeVisible({
      timeout: 15_000,
    });

    // 6. Log Azoxystrobin spray today (PHI 14d ahead) + record Harvest today (10,000 kg @ $0.30/kg)
    await page.goto(`${WEB_URL}/app/operations`, { waitUntil: "networkidle" });
    const todayIso = isoDaysAgo(0);
    await page.getByRole("tab", { name: "Application Journal" }).click();
    await page.getByRole("button", { name: "Log application" }).click();
    dlg = page.getByRole("dialog");
    await dlg.getByLabel(/Operation type/i).selectOption("spraying");
    await dlg.getByLabel(/Catalog input/i).selectOption({ label: "Azoxystrobin (L)" });
    await dlg.getByLabel(/Total quantity/i).fill("2");
    await dlg.getByLabel(/Applied timestamp/i).fill(`${todayIso}T05:00`);
    await dlg.getByRole("button", { name: "Log application" }).filter({ visible: true }).click();
    await expect(dlg).toBeHidden({ timeout: 15_000 });

    await page.getByRole("tab", { name: "Costs & Harvests" }).click();
    await page.getByRole("button", { name: "Record harvest" }).click();
    dlg = page.getByRole("dialog");
    await dlg.getByLabel(/Harvest date/i).fill(todayIso);
    await dlg.getByLabel(/Crop name/i).fill("Winter Wheat");
    await dlg.getByLabel(/Gross harvested weight/i).fill("10000");
    await dlg.getByLabel(/Sale price per kg/i).fill("0.30");
    await dlg.getByLabel(/^Currency$/i).fill("USD");
    await dlg.getByRole("button", { name: "Save harvest" }).click();
    await expect(dlg).toBeHidden({ timeout: 15_000 });

    await page.getByRole("tab", { name: "Harvest & Yield Records" }).click();
    await expect(page.getByText("PHI Safety Interval Notice")).toBeVisible({ timeout: 15_000 });

    // Check SeasonEconomicsCard on Overview & Economics tab
    await page.getByRole("tab", { name: "Overview & Economics" }).click();
    await expect(page.getByText("$3,000.00")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("$75.00")).toBeVisible();
    await expect(page.getByText("$2,925.00")).toBeVisible();

    // 7. Soft-archive the 150 kg Urea application -> Urea lot restores back to 500.00 / 500.00 kg
    await page.getByRole("tab", { name: "Application Journal" }).click();
    const ureaCard = page
      .locator("div.rounded-\\[10px\\]")
      .filter({ hasText: "Urea 46-0-0" })
      .first();
    await ureaCard.getByRole("button", { name: "Archive" }).click();
    const confirmDlg = page.getByRole("dialog");
    await expect(confirmDlg).toBeVisible();
    await confirmDlg.getByRole("button", { name: "Archive" }).click();
    await expect(confirmDlg).toBeHidden({ timeout: 15_000 });

    await page.getByRole("tab", { name: "Inventory Lots" }).click();
    await expect(page.getByText("500.00 / 500.00 kg")).toBeVisible({ timeout: 15_000 });

    expect(pageErrors, "uncaught page errors").toEqual([]);
    expect(consoleErrors, "console.error calls").toEqual([]);
  });
});
