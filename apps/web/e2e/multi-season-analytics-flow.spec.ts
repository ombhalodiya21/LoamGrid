// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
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

function readZipEntries(buf: Buffer): Map<string, string> {
  const EOCD_SIG = 0x06054b50;
  const CD_SIG = 0x02014b50;

  let eocdOffset = -1;
  const minOffset = Math.max(0, buf.length - 65557);
  for (let i = buf.length - 22; i >= minOffset; i -= 1) {
    if (buf.readUInt32LE(i) === EOCD_SIG) {
      eocdOffset = i;
      break;
    }
  }
  if (eocdOffset < 0) {
    throw new Error("Invalid ZIP archive: EOCD signature not found.");
  }

  const totalEntries = buf.readUInt16LE(eocdOffset + 10);
  const cdOffset = buf.readUInt32LE(eocdOffset + 16);
  const files = new Map<string, string>();
  let cursor = cdOffset;

  for (let idx = 0; idx < totalEntries; idx += 1) {
    if (buf.readUInt32LE(cursor) !== CD_SIG) {
      throw new Error(`Invalid ZIP central directory header at offset ${cursor}.`);
    }
    const compressionMethod = buf.readUInt16LE(cursor + 10);
    const compressedSize = buf.readUInt32LE(cursor + 20);
    const nameLen = buf.readUInt16LE(cursor + 28);
    const extraLen = buf.readUInt16LE(cursor + 30);
    const commentLen = buf.readUInt16LE(cursor + 32);
    const localHeaderOffset = buf.readUInt32LE(cursor + 42);
    const nameStart = cursor + 46;
    const entryName = buf.subarray(nameStart, nameStart + nameLen).toString("utf8");

    const lhNameLen = buf.readUInt16LE(localHeaderOffset + 26);
    const lhExtraLen = buf.readUInt16LE(localHeaderOffset + 28);
    const dataStart = localHeaderOffset + 30 + lhNameLen + lhExtraLen;
    const compressedSlice = buf.subarray(dataStart, dataStart + compressedSize);
    const content =
      compressionMethod === 8
        ? zlib.inflateRawSync(compressedSlice).toString("utf8")
        : compressedSlice.toString("utf8");
    files.set(entryName, content);

    cursor = nameStart + nameLen + extraLen + commentLen;
  }

  return files;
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

function seedComputedWaterBalances({
  farmId,
  parcelId,
  season2024Id,
  season2026Id,
  cal2026Id,
}: {
  farmId: string;
  parcelId: string;
  season2024Id: string;
  season2026Id: string;
  cal2026Id: string;
}): void {
  const repoRoot = path.resolve(__dirname, "../../..");
  const pythonBin = resolveWorkerPython();
  const script = `
import os, uuid
from datetime import UTC, date, datetime
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import sessionmaker
from loamgrid_core.models.weather import WaterBalance, WaterBalanceStatus, WeatherDataKind

engine = create_engine(os.environ["DATABASE_URL"])
sf = sessionmaker(bind=engine)
now = datetime.now(UTC)
with sf() as db:
    db.execute(delete(WaterBalance).where(WaterBalance.parcel_id == uuid.UUID("${parcelId}")))
    db.add_all([
        WaterBalance(
            id=uuid.uuid4(),
            parcel_id=uuid.UUID("${parcelId}"),
            farm_id=uuid.UUID("${farmId}"),
            season_id=uuid.UUID("${season2024Id}"),
            balance_date=date(2024, 2, 15),
            weather_data_kind=WeatherDataKind.REANALYSIS,
            weather_provider="open_meteo",
            et0_mm=4.0,
            kc=1.0,
            etc_mm=4.0,
            precip_mm=200.0,
            effective_precip_mm=160.0,
            irrigation_mm=80.0,
            status=WaterBalanceStatus.COMPUTED,
            missing_inputs=[],
            method_version="fao56-water-balance-v1.0",
            assumptions_json=[
                "Uncalibrated default root-zone TAW = 100 mm (source: default_uncalibrated); calibrate with soil lab/sensor data in Phases 9/15."
            ],
            computed_at=now,
        ),
        WaterBalance(
            id=uuid.uuid4(),
            parcel_id=uuid.UUID("${parcelId}"),
            farm_id=uuid.UUID("${farmId}"),
            season_id=uuid.UUID("${season2026Id}"),
            balance_date=date(2026, 2, 15),
            weather_data_kind=WeatherDataKind.REANALYSIS,
            weather_provider="open_meteo",
            et0_mm=4.0,
            kc=1.0,
            etc_mm=4.0,
            precip_mm=250.0,
            effective_precip_mm=200.0,
            irrigation_mm=100.0,
            status=WaterBalanceStatus.COMPUTED,
            missing_inputs=[],
            method_version="fao56-water-balance-v1.0",
            assumptions_json=[
                "Calibrated TAW = 165 mm (lab_calibrated, calibration_id=${cal2026Id})."
            ],
            computed_at=now,
        ),
    ])
    db.commit()
engine.dispose()
print("SEED_WB_OK")
`;
  const out = execFileSync(pythonBin, ["-c", script], {
    cwd: repoRoot,
    env: {
      ...process.env,
      PYTHONPATH: [
        path.join(repoRoot, "packages", "loamgrid_core", "src"),
        process.env.PYTHONPATH || "",
      ]
        .filter(Boolean)
        .join(path.delimiter),
      DATABASE_URL:
        process.env.DATABASE_URL ||
        "postgresql+psycopg://loamgrid:loamgrid@localhost:5432/loamgrid",
    },
    encoding: "utf8",
  });
  expect(out).toContain("SEED_WB_OK");
}

test.describe("Live Multi-Season Analytics, Stale Refresh, CSV Export & BOLA E2E (Release 3)", () => {
  test("2024 default 100mm -> 2025 fallow gap -> 2026 calibrated 165mm + INR/USD isolation -> live scouting stale refresh -> season_rollups.csv ZIP -> researcher read-only", async ({
    browser,
  }) => {
    test.setTimeout(240_000);
    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const emailA = `ms-admin-${uniqueId}@example.org`;
    const emailB = `ms-res-${uniqueId}@example.org`;
    const password = "AnalyticsE2EPassword2026!";

    const contextA = await browser.newContext({ acceptDownloads: true });
    const contextB = await browser.newContext();
    const pageA = await contextA.newPage();
    const pageB = await contextB.newPage();

    const pageErrors: string[] = [];
    const consoleErrors: string[] = [];
    for (const [label, pg] of [
      ["A", pageA],
      ["B", pageB],
    ] as const) {
      pg.on("pageerror", (err) => pageErrors.push(`${label}:${err.message}`));
      pg.on("console", (msg) => {
        if (msg.type() === "error") consoleErrors.push(`${label}:${msg.text()}`);
      });
    }

    let farmId = "";
    let tokenA = "";

    try {
      // 1. Register & verify User A (Admin) -> create farm (Asia/Kolkata) -> import GeoJSON parcel
      tokenA = await registerVerifyAndLogin(pageA, {
        email: emailA,
        displayName: "Analytics Admin",
        password,
      });

      await pageA.goto(`${WEB_URL}/app`, { waitUntil: "networkidle" });
      await pageA.getByRole("button", { name: "Create farm" }).click();
      const createDialog = pageA.getByRole("dialog");
      await expect(createDialog).toBeVisible();
      await createDialog.getByLabel(/Farm name/i).fill(`Analytics Farm ${uniqueId}`);
      await createDialog.getByLabel(/Country/i).selectOption("IN");
      await createDialog.getByLabel("IANA timezone").selectOption("Asia/Kolkata");
      await createDialog.getByRole("button", { name: "Create farm" }).click();
      await pageA.waitForURL(/\/app\/farms\/[0-9a-f-]{36}$/i);
      const farmUrl = pageA.url();
      farmId = farmUrl.split("/").pop() ?? "";
      expect(farmId).toMatch(/^[0-9a-f-]{36}$/i);

      await pageA.getByRole("button", { name: /Import GeoJSON/i }).first().click();
      const importDialog = pageA.getByRole("dialog");
      await expect(importDialog).toBeVisible();
      const geoJson = JSON.stringify({
        type: "FeatureCollection",
        features: [
          {
            type: "Feature",
            properties: { name: "North Benchmark Block", parcel_code: "MS-01" },
            geometry: {
              type: "Polygon",
              coordinates: [
                [
                  [70.8, 22.3],
                  [70.809, 22.3],
                  [70.809, 22.309],
                  [70.8, 22.309],
                  [70.8, 22.3],
                ],
              ],
            },
          },
        ],
      });
      const importRespPromise = pageA.waitForResponse(
        (res) => res.url().includes("/parcels/import") && res.request().method() === "POST",
      );
      await importDialog.getByLabel(/Or paste GeoJSON JSON/i).fill(geoJson);
      await importDialog.getByRole("button", { name: /Validate & import/i }).click();
      const importResp = await importRespPromise;
      expect(importResp.status()).toBe(200);
      const importBody = (await importResp.json()) as { created_parcel_ids?: string[] };
      const parcelId = importBody.created_parcel_ids?.[0] ?? "";
      expect(parcelId).toBeTruthy();
      await expect(importDialog).toBeHidden({ timeout: 15_000 });

      const authHeaders = {
        Authorization: `Bearer ${tokenA}`,
        "Content-Type": "application/json",
        "X-LoamGrid-CSRF": "1",
      };

      // Fetch geodesic parcel area so exact 4.2 t/ha (2024) and 5.1 t/ha (2026) yields are seeded
      const parcelResp = await fetch(`${API_URL}/api/v1/parcels/${parcelId}`, {
        headers: authHeaders,
      });
      expect(parcelResp.status).toBe(200);
      const parcelDetail = (await parcelResp.json()) as { parcel: { area_ha: number } };
      const areaHa = parcelDetail.parcel.area_ha;

      // 2. Seed 2024 Winter Wheat (Uncalibrated 100 mm), 2025 Fallow, 2026 Winter Wheat (Calibrated 165 mm + INR + USD)
      const s2024Resp = await fetch(`${API_URL}/api/v1/parcels/${parcelId}/seasons`, {
        method: "POST",
        headers: authHeaders,
        body: JSON.stringify({
          season_year: 2024,
          crop_name: "Winter Wheat",
          sowing_date: "2024-01-10",
          expected_harvest_date: "2024-04-25",
          status: "harvested",
        }),
      });
      expect(s2024Resp.status).toBe(201);
      const s2024 = (await s2024Resp.json()) as { id: string };

      const h2024Resp = await fetch(`${API_URL}/api/v1/parcels/${parcelId}/harvests`, {
        method: "POST",
        headers: authHeaders,
        body: JSON.stringify({
          season_id: s2024.id,
          harvested_at: "2024-04-20",
          crop_name: "Winter Wheat",
          gross_quantity_kg: (4.2 * areaHa * 1000).toFixed(2),
          sale_price_per_kg: "25.0000",
          currency_code: "INR",
        }),
      });
      expect(h2024Resp.status).toBe(201);

      const c2024Resp = await fetch(`${API_URL}/api/v1/farms/${farmId}/costs`, {
        method: "POST",
        headers: authHeaders,
        body: JSON.stringify({
          parcel_id: parcelId,
          season_id: s2024.id,
          category: "seed",
          description: "2024 Wheat seed INR",
          incurred_on: "2024-01-12",
          amount: "200000.00",
          currency_code: "INR",
        }),
      });
      expect(c2024Resp.status).toBe(201);

      const s2026Resp = await fetch(`${API_URL}/api/v1/parcels/${parcelId}/seasons`, {
        method: "POST",
        headers: authHeaders,
        body: JSON.stringify({
          season_year: 2026,
          crop_name: "Winter Wheat",
          sowing_date: "2026-01-10",
          expected_harvest_date: "2026-04-25",
          status: "active",
        }),
      });
      expect(s2026Resp.status).toBe(201);
      const s2026 = (await s2026Resp.json()) as { id: string };

      const cal2026Resp = await fetch(`${API_URL}/api/v1/parcels/${parcelId}/calibrations`, {
        method: "POST",
        headers: authHeaders,
        body: JSON.stringify({
          season_id: s2026.id,
          calibration_source: "lab_calibrated",
          taw_mm: 165.0,
          rationale: "Lab pressure-plate core assay",
        }),
      });
      expect(cal2026Resp.status).toBe(201);
      const cal2026Body = (await cal2026Resp.json()) as { data: { id: string } };

      const h2026Resp = await fetch(`${API_URL}/api/v1/parcels/${parcelId}/harvests`, {
        method: "POST",
        headers: authHeaders,
        body: JSON.stringify({
          season_id: s2026.id,
          harvested_at: "2026-04-20",
          crop_name: "Winter Wheat",
          gross_quantity_kg: (5.1 * areaHa * 1000).toFixed(2),
          sale_price_per_kg: "30.0000",
          currency_code: "INR",
        }),
      });
      expect(h2026Resp.status).toBe(201);

      const c2026InrResp = await fetch(`${API_URL}/api/v1/farms/${farmId}/costs`, {
        method: "POST",
        headers: authHeaders,
        body: JSON.stringify({
          parcel_id: parcelId,
          season_id: s2026.id,
          category: "seed",
          description: "2026 Wheat seed INR",
          incurred_on: "2026-01-15",
          amount: "240000.00",
          currency_code: "INR",
        }),
      });
      expect(c2026InrResp.status).toBe(201);

      const c2026UsdResp = await fetch(`${API_URL}/api/v1/farms/${farmId}/costs`, {
        method: "POST",
        headers: authHeaders,
        body: JSON.stringify({
          parcel_id: parcelId,
          season_id: s2026.id,
          category: "fertilizer",
          description: "2026 imported micronutrient USD",
          incurred_on: "2026-01-16",
          amount: "450.00",
          currency_code: "USD",
        }),
      });
      expect(c2026UsdResp.status).toBe(201);

      seedComputedWaterBalances({
        farmId,
        parcelId,
        season2024Id: s2024.id,
        season2026Id: s2026.id,
        cal2026Id: cal2026Body.data.id,
      });

      // 3. Open /app/analytics and inspect multi-season API payload + UI
      const analyticsPayloads: Array<{
        data?: {
          available_currencies?: string[];
          parcel_rollups?: Array<{
            season_year: number;
            calibration_status: string;
            taw_mm_used: number;
            scouting_event_count: number;
          }>;
          yearly_farm_series?: Array<{
            season_year: number;
            has_seasons: boolean;
            weighted_yield_t_ha: string | null;
            calibration_marker: string;
          }>;
        };
      }> = [];
      pageA.on("response", async (res) => {
        if (res.url().includes(`/farms/${farmId}/analytics/multi-season`) && res.status() === 200) {
          const json = (await res.json().catch(() => null)) as (typeof analyticsPayloads)[number] | null;
          if (json) analyticsPayloads.push(json);
        }
      });

      await pageA.goto(`${WEB_URL}/app/analytics`, { waitUntil: "networkidle" });
      await expect(
        pageA.getByRole("heading", { name: "Multi-Season Analytics" }),
      ).toBeVisible({ timeout: 15_000 });
      await expect(
        pageA.getByRole("img", { name: /Multi-year yield and water-use efficiency trend chart/i }),
      ).toBeVisible();
      await expect(pageA.getByText("Default (100 mm)").first()).toBeVisible();
      await expect(pageA.getByText("Calibrated (165 mm)").first()).toBeVisible();

      // Verify 2025 fallow gap is strictly null in API payload (never 0.0)
      expect(analyticsPayloads.length).toBeGreaterThanOrEqual(1);
      const firstAnalytics = analyticsPayloads[0]!.data!;
      const seriesByYear = new Map(
        (firstAnalytics.yearly_farm_series ?? []).map((pt) => [pt.season_year, pt]),
      );
      expect(seriesByYear.get(2024)?.calibration_marker).toBe("default_uncalibrated");
      expect(seriesByYear.get(2025)?.has_seasons).toBe(false);
      expect(seriesByYear.get(2025)?.weighted_yield_t_ha).toBeNull();
      expect(seriesByYear.get(2026)?.calibration_marker).toBe("calibrated");
      expect(new Set(firstAnalytics.available_currencies)).toEqual(new Set(["INR", "USD"]));

      // Currency switcher toggles cleanly between INR and USD
      await pageA.getByRole("tab", { name: "USD" }).click();
      await expect(pageA.getByText(/450\.00|cost_only_missing_revenue|Net margin is omitted/i).first()).toBeVisible({
        timeout: 15_000,
      });
      await pageA.getByRole("tab", { name: "INR" }).click();

      // CropRotationMatrix displays 2024 Winter Wheat, empty 2025, 2026 Winter Wheat, and 2x streak
      const rotMatrix = pageA.getByTestId("crop-rotation-matrix");
      await expect(rotMatrix).toBeVisible();
      await expect(rotMatrix.getByText("No season").first()).toBeVisible();
      await expect(rotMatrix.getByText("2x Winter Wheat")).toBeVisible();
      await expect(
        rotMatrix.getByText(/Same crop \(Winter Wheat\) recorded for 2 consecutive seasons/i),
      ).toBeVisible();

      // 4. Live Stale-Flag Refresh Test: log a scouting observation on 2026 parcel -> reload /app/analytics
      const scoutResp = await fetch(`${API_URL}/api/v1/parcels/${parcelId}/field-events`, {
        method: "POST",
        headers: authHeaders,
        body: JSON.stringify({
          client_event_id: crypto.randomUUID(),
          season_id: s2026.id,
          category: "scouting",
          severity: "low",
          title: "Flag leaf inspection",
          longitude: 70.804,
          latitude: 22.304,
          observed_at: "2026-03-01T07:00:00Z",
        }),
      });
      expect(scoutResp.status).toBe(201);

      const countBefore = analyticsPayloads.length;
      await pageA.reload({ waitUntil: "networkidle" });
      await expect(pageA.getByTestId("season-rollup-table")).toBeVisible({ timeout: 15_000 });
      expect(analyticsPayloads.length).toBeGreaterThan(countBefore);
      const reloadedData = analyticsPayloads[analyticsPayloads.length - 1]!.data!;
      const rollup2026 = (reloadedData.parcel_rollups ?? []).find((r) => r.season_year === 2026);
      expect(rollup2026?.scouting_event_count).toBe(1);

      // 5. Release 3 season_rollups CSV Research Bundle (.zip) export test
      await pageA.goto(`${WEB_URL}/app/research`, { waitUntil: "networkidle" });
      const exportTitle = `Rollups Bundle ${uniqueId.slice(-4)}`;
      await pageA.getByLabel(/Dataset title/i).fill(exportTitle);
      await pageA.getByLabel(/CSV Research Bundle/i).check();
      const rollupCheckbox = pageA.getByLabel(/Multi-Season Rollups/i);
      if (!(await rollupCheckbox.isChecked())) {
        await rollupCheckbox.check();
      }
      await pageA.getByRole("button", { name: "Generate provenance export" }).click();

      const exportRow = pageA.locator("tbody tr", { hasText: exportTitle });
      await expect(exportRow).toBeVisible({ timeout: 15_000 });
      await expect(exportRow.getByText("Succeeded")).toBeVisible({ timeout: 90_000 });

      const downloadPromise = pageA.waitForEvent("download");
      await exportRow.getByRole("button", { name: "Download" }).click();
      const download = await downloadPromise;
      const zipPath = await download.path();
      expect(zipPath).toBeTruthy();

      const zipEntries = readZipEntries(fs.readFileSync(zipPath!));
      expect(zipEntries.has("season_rollups.csv")).toBe(true);
      const rollupsCsv = zipEntries.get("season_rollups.csv") ?? "";
      expect(rollupsCsv).toContain("default_uncalibrated");
      expect(rollupsCsv).toContain("calibrated");
      expect(rollupsCsv).toContain("2024");
      expect(rollupsCsv).toContain("2026");

      // 6. Invite User B as researcher -> confirm read-only view (200) & hidden refresh button + 403 API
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

      const tokenB = await registerVerifyAndLogin(pageB, {
        email: emailB,
        displayName: "Analytics Researcher",
        password,
      });
      await pageB.goto(`${WEB_URL}/invitations/accept?token=${inviteToken}`, {
        waitUntil: "networkidle",
      });
      await pageB.getByRole("button", { name: "Accept invitation" }).click();
      await pageB.waitForURL(farmUrl);

      await pageB.goto(`${WEB_URL}/app/analytics`, { waitUntil: "networkidle" });
      await expect(
        pageB.getByRole("heading", { name: "Multi-Season Analytics" }),
      ).toBeVisible({ timeout: 15_000 });
      await expect(pageB.getByTestId("crop-rotation-matrix")).toBeVisible();
      await expect(pageB.getByTestId("season-rollup-table")).toBeVisible();
      await expect(pageB.getByRole("button", { name: "Refresh rollups" })).toHaveCount(0);

      const forbiddenRefresh = await fetch(`${API_URL}/api/v1/farms/${farmId}/analytics/refresh`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${tokenB}`,
          "Content-Type": "application/json",
          "X-LoamGrid-CSRF": "1",
        },
        body: JSON.stringify({ stale_only: false, async_mode: false }),
      });
      expect(forbiddenRefresh.status).toBe(403);

      expect(pageErrors, "uncaught page errors").toEqual([]);
      expect(consoleErrors, "console.error calls").toEqual([]);
    } finally {
      if (farmId && tokenA) {
        await fetch(`${API_URL}/api/v1/farms/${farmId}`, {
          method: "DELETE",
          headers: { Authorization: `Bearer ${tokenA}`, "X-LoamGrid-CSRF": "1" },
        }).catch(() => undefined);
      }
      await contextA.close();
      await contextB.close();
    }
  });
});
