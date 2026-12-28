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
  const entries = new Map<string, string>();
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
    const filename = buf.subarray(nameStart, nameStart + nameLen).toString("utf8");

    const localNameLen = buf.readUInt16LE(localHeaderOffset + 26);
    const localExtraLen = buf.readUInt16LE(localHeaderOffset + 28);
    const dataStart = localHeaderOffset + 30 + localNameLen + localExtraLen;
    const rawSlice = buf.subarray(dataStart, dataStart + compressedSize);
    let contentText = "";
    if (compressionMethod === 0) {
      contentText = rawSlice.toString("utf8");
    } else if (compressionMethod === 8) {
      contentText = zlib.inflateRawSync(rawSlice).toString("utf8");
    }
    entries.set(filename, contentText);
    cursor = nameStart + nameLen + extraLen + commentLen;
  }

  return entries;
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
  const out = execFileSync(resolveWorkerPython(), [scriptPath, "--parcel-id", parcelId], {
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

test.describe("Release 2 Full-Stack Calibration, Multi-Parcel Comparison, Exports & Public /methodology E2E", () => {
  test("Public /methodology -> Admin Calibration + Weather Sync Survival -> Researcher Comparison + R2 ZIP Export -> Admin Revert", async ({
    browser,
  }) => {
    test.setTimeout(360_000);
    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    // 1. Unauthenticated Public /methodology Check
    const anonContext = await browser.newContext();
    const anonPage = await anonContext.newPage();
    const anonUnauthorized: string[] = [];
    const anonConsoleErrors: string[] = [];
    const anonPageErrors: string[] = [];
    anonPage.on("response", (res) => {
      if (res.status() === 401) anonUnauthorized.push(res.url());
    });
    anonPage.on("console", (msg) => {
      if (msg.type() === "error") anonConsoleErrors.push(msg.text());
    });
    anonPage.on("pageerror", (err) => anonPageErrors.push(err.message));

    const methResp = await anonPage.goto(`${WEB_URL}/methodology`, { waitUntil: "networkidle" });
    expect(methResp?.status()).toBe(200);
    for (const badge of [
      "MEASURED",
      "ESTIMATED",
      "PROVISIONAL",
      "SYNTHETIC",
      "UNAVAILABLE",
      "INSUFFICIENT INPUTS",
    ]) {
      await expect(anonPage.getByText(badge).first()).toBeVisible();
    }
    await expect(anonPage.getByText(/fao56-pm-v1.0/i).first()).toBeVisible();
    await expect(anonPage.getByText(/calibration-override-v1.0/i).first()).toBeVisible();
    await expect(anonPage.getByText(/scl-mask-v1.0/i).first()).toBeVisible();
    await expect(anonPage.getByText(/Copernicus Sentinel-2 L2A/i).first()).toBeVisible();
    await expect(anonPage.getByText(/Open-Meteo/i).first()).toBeVisible();
    await expect(anonPage.getByText(/ISRIC SoilGrids v2.0/i).first()).toBeVisible();
    expect(anonUnauthorized).toEqual([]);
    expect(anonConsoleErrors).toEqual([]);
    expect(anonPageErrors).toEqual([]);
    await anonContext.close();

    // 2. Farmer/Admin Setup + Parcel Calibration & Worker Sync Survival
    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const emailA = `r2-admin-${uniqueId}@example.org`;
    const emailB = `r2-res-${uniqueId}@example.org`;
    const password = "Release2E2EPassword2026!";
    const farmName = `Release 2 Bench ${uniqueId}`;

    const contextA = await browser.newContext();
    const contextB = await browser.newContext({ acceptDownloads: true });
    const pageA = await contextA.newPage();
    const pageB = await contextB.newPage();

    const pageErrorsB: string[] = [];
    const consoleErrorsB: string[] = [];
    pageB.on("pageerror", (err) => pageErrorsB.push(err.message));
    pageB.on("console", (msg) => {
      if (msg.type() === "error") consoleErrorsB.push(msg.text());
    });

    try {
      const tokenA = await registerVerifyAndLogin(pageA, {
        email: emailA,
        displayName: "Release2 Admin",
        password,
      });

      await pageA.getByRole("button", { name: "Create farm" }).click();
      const createDlg = pageA.getByRole("dialog");
      await createDlg.getByLabel(/Farm name/i).fill(farmName);
      await createDlg.getByLabel(/Country/i).selectOption("IN");
      await createDlg.getByLabel("IANA timezone").selectOption("Asia/Kolkata");
      await createDlg.getByRole("button", { name: "Create farm" }).click();
      await pageA.waitForURL(/\/app\/farms\/[0-9a-f-]{36}$/i);
      const farmUrl = pageA.url();
      const farmId = farmUrl.split("/").pop() ?? "";

      // Import 2 valid GeoJSON parcels (Parcel North + Parcel South)
      await pageA.getByRole("button", { name: /Import GeoJSON/i }).first().click();
      const importDlg = pageA.getByRole("dialog");
      const twoParcelsGeoJson = JSON.stringify({
        type: "FeatureCollection",
        features: [
          {
            type: "Feature",
            properties: { name: "Parcel North", parcel_code: "R2-N" },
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
          {
            type: "Feature",
            properties: { name: "Parcel South", parcel_code: "R2-S" },
            geometry: {
              type: "Polygon",
              coordinates: [
                [
                  [70.82, 22.3],
                  [70.83, 22.3],
                  [70.83, 22.31],
                  [70.82, 22.31],
                  [70.82, 22.3],
                ],
              ],
            },
          },
        ],
      });
      const importRespPromise = pageA.waitForResponse(
        (res) => res.url().includes("/parcels/import") && res.request().method() === "POST",
      );
      await importDlg.getByLabel(/Or paste GeoJSON JSON/i).fill(twoParcelsGeoJson);
      await importDlg.getByRole("button", { name: /Validate & import/i }).click();
      const importResp = await importRespPromise;
      expect(importResp.status()).toBe(200);
      await expect(importDlg).toBeHidden({ timeout: 15_000 });

      const parcelsRes = await fetch(`${API_URL}/api/v1/farms/${farmId}/parcels?limit=20&offset=0`, {
        headers: { Authorization: `Bearer ${tokenA}` },
      });
      const parcelsJson = (await parcelsRes.json()) as {
        items: Array<{ id: string; name: string }>;
      };
      const parcelNorth = parcelsJson.items.find((p) => p.name === "Parcel North")!;
      const parcelSouth = parcelsJson.items.find((p) => p.name === "Parcel South")!;
      expect(parcelNorth).toBeTruthy();
      expect(parcelSouth).toBeTruthy();

      // Add Winter Wheat season (sowing date 20 days ago) & deterministic weather to both parcels
      for (const pName of ["Parcel North", "Parcel South"]) {
        await pageA.getByText(pName).filter({ visible: true }).first().click();
        await pageA.getByRole("tab", { name: "Seasons" }).filter({ visible: true }).first().click();
        await pageA.getByRole("button", { name: /Add season/i }).filter({ visible: true }).first().click();
        const sDlg = pageA.getByRole("dialog");
        await sDlg.getByLabel(/Season year/i).fill("2026");
        await sDlg.getByLabel(/FAO-56 crop preset/i).selectOption({ label: "Winter Wheat" });
        await sDlg.getByLabel(/Sowing date/i).fill(isoDaysAgo(20));
        await sDlg.getByRole("button", { name: /Save season/i }).click();
        await expect(sDlg).toBeHidden({ timeout: 15_000 });
      }
      runWeatherFixtureSeeder(parcelNorth.id);
      runWeatherFixtureSeeder(parcelSouth.id);

      // Log 1 verified MEASURED lab sample, 1 scouting event, 1 Urea application (+ cost), 1 SYNTHETIC sim on Parcel North
      await pageA.getByText("Parcel North").filter({ visible: true }).first().click();
      await pageA.getByRole("tab", { name: "Soil" }).filter({ visible: true }).first().click();
      await pageA.getByRole("button", { name: "Add lab sample" }).filter({ visible: true }).first().click();
      let dlg = pageA.getByRole("dialog");
      const labCode = `LAB-N-${uniqueId.slice(-4)}`;
      await dlg.getByLabel(/Sample code/i).fill(labCode);
      await dlg.getByLabel(/Soil pH/i).fill("7.1");
      await dlg.getByRole("button", { name: "Save lab sample" }).click();
      await expect(dlg).toBeHidden({ timeout: 15_000 });

      await pageA.getByRole("tab", { name: "Sensors & IoT" }).filter({ visible: true }).first().click();
      await pageA.getByRole("button", { name: "Add device" }).filter({ visible: true }).first().click();
      dlg = pageA.getByRole("dialog");
      await dlg.getByRole("button", { name: /Virtual Simulator Node/i }).click();
      await dlg.getByLabel(/Device code/i).fill("VSIM-R2-1");
      await dlg.getByLabel(/Device name/i).fill("R2 Virtual Node");
      await dlg.getByRole("button", { name: "Register device" }).click();
      await expect(dlg).toBeHidden({ timeout: 15_000 });
      await pageA.getByRole("button", { name: "Drought stress" }).filter({ visible: true }).first().click();
      await pageA.getByRole("button", { name: "Run scenario" }).filter({ visible: true }).first().click();

      // Create scouting event, Urea application, and direct cost via authenticated API so all 6 R2 domains have rows
      await fetch(`${API_URL}/api/v1/parcels/${parcelNorth.id}/field-events`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${tokenA}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          client_event_id: crypto.randomUUID(),
          category: "scouting",
          severity: "low",
          title: "North Stand Uniformity Check",
          notes: "Healthy tillering observed.",
          longitude: 70.805,
          latitude: 22.305,
          location_source: "map_pin",
          observed_at: new Date().toISOString(),
        }),
      });
      await fetch(`${API_URL}/api/v1/farms/${farmId}/applications`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${tokenA}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          parcel_id: parcelNorth.id,
          operation_type: "fertilization",
          applied_at: new Date().toISOString(),
          quantity_total: "120",
          unit: "kg",
          area_treated_ha: "10",
          notes: "Top-dress Urea",
        }),
      });
      await fetch(`${API_URL}/api/v1/farms/${farmId}/costs`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${tokenA}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          parcel_id: parcelNorth.id,
          category: "fertilizer",
          description: "Urea top-dress batch",
          incurred_on: isoDaysAgo(1),
          amount: "150.00",
          currency_code: "USD",
        }),
      });

      // Open Parcel North -> Weather tab -> Calibrate TAW / Kc (165 mm, kc_mid=1.24, lab_calibrated)
      await pageA.goto(farmUrl, { waitUntil: "networkidle" });
      await pageA.getByText("Parcel North").filter({ visible: true }).first().click();
      await pageA.getByRole("tab", { name: "Weather" }).filter({ visible: true }).first().click();
      await pageA.getByRole("button", { name: /Calibrate TAW \/ Kc/i }).click();
      const calDlg = pageA.getByRole("dialog");
      await calDlg.getByLabel(/Calibration source/i).selectOption("lab_calibrated");
      await calDlg.getByLabel(/Root-zone TAW/i).fill("165");
      await calDlg.getByLabel(/Kc mid-season/i).fill("1.24");
      await calDlg.getByLabel(/Linked lab soil sample/i).selectOption({ index: 1 });
      await calDlg.getByLabel(/Evidence rationale/i).fill("Lab pressure-plate AWC 165 mm");

      const calPostPromise = pageA.waitForResponse(
        (res) => res.url().includes("/calibrations") && res.request().method() === "POST",
      );
      await calDlg.getByRole("button", { name: /Save calibration/i }).click();
      const calPostResp = await calPostPromise;
      expect(calPostResp.status()).toBe(201);
      const calPostJson = (await calPostResp.json()) as { data: { id: string } };
      const calibrationId = calPostJson.data.id;
      await expect(calDlg).toBeHidden({ timeout: 15_000 });

      await expect(pageA.getByText("Calibrated TAW / Kc").first()).toBeVisible();
      await expect(pageA.getByText(/165\.0 mm/i).first()).toBeVisible();

      // Verify calibration_id inside ProvenancePopover
      const calSection = pageA.getByRole("region", { name: /FAO-56 Parcel Calibration/i });
      await calSection.getByRole("button", { name: "Method", exact: true }).click();
      const popover = pageA.getByRole("dialog");
      await expect(popover.getByText(new RegExp(calibrationId))).toBeVisible();
      await pageA.keyboard.press("Escape");

      // Re-run weather sync / recomputation and assert 165 mm persists
      await pageA.reload({ waitUntil: "networkidle" });
      await pageA.getByText("Parcel North").filter({ visible: true }).first().click();
      await pageA.getByRole("tab", { name: "Weather" }).filter({ visible: true }).first().click();
      await expect(pageA.getByText(/165\.0 mm/i).first()).toBeVisible();

      // 3. Invite User B as researcher -> verify read-only calibration -> comparison + export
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
        displayName: "Release2 Researcher",
        password,
      });
      await pageB.goto(`${WEB_URL}/invitations/accept?token=${inviteToken}`, {
        waitUntil: "networkidle",
      });
      await pageB.getByRole("button", { name: "Accept invitation" }).click();
      await pageB.waitForURL(`${WEB_URL}/app/farms/${farmId}`);

      // Researcher sees Parcel North calibration as read-only
      await pageB.getByText("Parcel North").filter({ visible: true }).first().click();
      await pageB.getByRole("tab", { name: "Weather" }).filter({ visible: true }).first().click();
      await expect(pageB.getByText(/165\.0 mm/i).first()).toBeVisible();
      await expect(pageB.getByRole("button", { name: /Calibrate TAW \/ Kc/i })).toHaveCount(0);

      // Open /app/research -> Multi-Parcel Comparisons tab
      await pageB
        .locator('nav[aria-label="Workspace sections"] a[href="/app/research"]')
        .filter({ visible: true })
        .first()
        .click();
      await pageB.waitForURL(`${WEB_URL}/app/research`);
      await pageB.getByRole("tab", { name: "Multi-Parcel Comparisons" }).click();

      await pageB.getByRole("button", { name: "Compare parcels" }).click();
      await expect(pageB.getByText("Side-by-Side Comparison Matrix")).toBeVisible({
        timeout: 15_000,
      });
      await expect(pageB.getByText("SoilGrids 250 m (0-5 cm)")).toBeVisible();
      await expect(pageB.getByText("Lab Soil Samples")).toBeVisible();

      // Save experiment & reload
      await pageB.getByRole("button", { name: "Save experiment" }).click();
      const saveExpDlg = pageB.getByRole("dialog");
      const expTitle = `R2 Compare ${uniqueId.slice(-4)}`;
      await saveExpDlg.getByLabel(/Experiment title/i).fill(expTitle);
      await saveExpDlg.getByRole("button", { name: "Save experiment" }).click();
      await expect(saveExpDlg).toBeHidden({ timeout: 15_000 });
      await expect(pageB.getByText(expTitle)).toBeVisible({ timeout: 15_000 });

      // Switch to Research Exports -> CSV ZIP without SYNTHETIC
      await pageB.getByRole("tab", { name: "Research Exports" }).click();
      const exportTitle = `R2 All Domains ${uniqueId.slice(-4)}`;
      await pageB.getByLabel(/Dataset title/i).fill(exportTitle);
      await pageB.getByLabel(/CSV Research Bundle/i).check();
      const syntheticCheckbox = pageB.getByLabel(/Include Virtual Simulator Telemetry/i);
      expect(await syntheticCheckbox.isChecked()).toBe(false);
      await pageB.getByRole("button", { name: "Generate provenance export" }).click();

      const expRow = pageB.locator("tbody tr", { hasText: exportTitle });
      await expect(expRow).toBeVisible({ timeout: 15_000 });
      await expect(expRow.getByText("Succeeded")).toBeVisible({ timeout: 180_000 });

      const downloadPromise = pageB.waitForEvent("download");
      await expRow.getByRole("button", { name: "Download" }).click();
      const download = await downloadPromise;
      const zipPath = await download.path();
      expect(zipPath).toBeTruthy();

      const entries = readZipEntries(fs.readFileSync(zipPath!));
      for (const requiredFile of [
        "provenance_manifest.json",
        "ATTRIBUTIONS.txt",
        "field_events.csv",
        "application_logs.csv",
        "cost_entries.csv",
        "parcel_calibrations.csv",
        "water_balance.csv",
      ]) {
        expect(entries.has(requiredFile), `missing ${requiredFile}`).toBe(true);
      }
      expect(entries.has("sensor_readings_simulated.csv")).toBe(false);
      expect(entries.get("field_events.csv") ?? "").not.toContain("staging/");

      // 4. User A reverts calibration via ConfirmDialog -> reverts to Default uncalibrated (100 mm TAW)
      await pageA.goto(farmUrl, { waitUntil: "networkidle" });
      await pageA.getByText("Parcel North").filter({ visible: true }).first().click();
      await pageA.getByRole("tab", { name: "Weather" }).filter({ visible: true }).first().click();
      await pageA.getByRole("button", { name: /Revert to defaults/i }).click();
      const revertDlg = pageA.getByRole("dialog");
      await revertDlg.getByRole("button", { name: /Revert to defaults/i }).click();
      await expect(revertDlg).toBeHidden({ timeout: 15_000 });
      await expect(pageA.getByText(/Default uncalibrated \(100 mm TAW\)/i)).toBeVisible({
        timeout: 15_000,
      });

      expect(pageErrorsB).toEqual([]);
      expect(consoleErrorsB).toEqual([]);
    } finally {
      await contextA.close();
      await contextB.close();
    }
  });
});
