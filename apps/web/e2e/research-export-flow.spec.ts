// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import fs from "node:fs";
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

/**
 * Parse ZIP Central Directory entries directly from a Buffer using Node stdlib only.
 */
function listZipEntryNames(buf: Buffer): string[] {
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
  const names: string[] = [];
  let cursor = cdOffset;

  for (let idx = 0; idx < totalEntries; idx += 1) {
    if (buf.readUInt32LE(cursor) !== CD_SIG) {
      throw new Error(`Invalid ZIP central directory header at offset ${cursor}.`);
    }
    const nameLen = buf.readUInt16LE(cursor + 28);
    const extraLen = buf.readUInt16LE(cursor + 30);
    const commentLen = buf.readUInt16LE(cursor + 32);
    const nameStart = cursor + 46;
    names.push(buf.subarray(nameStart, nameStart + nameLen).toString("utf8"));
    cursor = nameStart + nameLen + extraLen + commentLen;
  }

  return names;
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

test.describe("Live Research Export & Researcher-Role Playwright E2E flow", () => {
  test("Admin seeds parcel + lab assay + virtual sim -> invites Researcher -> Researcher exports CSV ZIP (no synthetic) & GeoJSON (with synthetic) -> Quota & Delete", async ({
    browser,
  }) => {
    test.setTimeout(180_000);
    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const emailA = `res-admin-${uniqueId}@example.org`;
    const emailB = `res-user-${uniqueId}@example.org`;
    const password = "ResearchE2EPassword2026!";
    const farmName = `Research E2E Farm ${uniqueId}`;

    const contextA = await browser.newContext();
    const contextB = await browser.newContext({ acceptDownloads: true });
    const pageA = await contextA.newPage();
    const pageB = await contextB.newPage();

    const pageErrorsB: string[] = [];
    const consoleErrorsB: string[] = [];
    pageB.on("pageerror", (err) => pageErrorsB.push(err.message));
    pageB.on("console", (msg) => {
      if (msg.type() === "error") {
        consoleErrorsB.push(msg.text());
      }
    });

    try {
      // 1. Register & verify User A (Admin) -> create farm -> import GeoJSON parcel
      await registerVerifyAndLogin(pageA, {
        email: emailA,
        displayName: "Research Admin",
        password,
      });

      await pageA.getByRole("button", { name: "Create farm" }).click();
      const createDialog = pageA.getByRole("dialog");
      await expect(createDialog).toBeVisible();
      await createDialog.getByLabel(/Farm name/i).fill(farmName);
      await createDialog.getByRole("button", { name: "Create farm" }).click();
      await pageA.waitForURL(/\/app\/farms\/[0-9a-f-]{36}$/i);
      const farmId = pageA.url().split("/").pop() ?? "";
      expect(farmId).toMatch(/^[0-9a-f-]{36}$/i);

      await pageA.getByRole("button", { name: /Import GeoJSON/i }).first().click();
      const importDialog = pageA.getByRole("dialog");
      await expect(importDialog).toBeVisible();

      const validGeoJson = JSON.stringify({
        type: "FeatureCollection",
        features: [
          {
            type: "Feature",
            properties: { name: "Research Plot Alpha", parcel_code: "RES-01" },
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

      const importRespPromise = pageA.waitForResponse(
        (res) => res.url().includes("/parcels/import") && res.request().method() === "POST",
      );
      await importDialog.getByLabel(/Or paste GeoJSON JSON/i).fill(validGeoJson);
      await importDialog.getByRole("button", { name: /Validate & import/i }).click();
      const importResp = await importRespPromise;
      expect(importResp.status()).toBe(200);
      await expect(importDialog).toBeHidden({ timeout: 15_000 });

      // Select parcel -> log 1 verified MEASURED lab soil sample
      await pageA.getByText("Research Plot Alpha").filter({ visible: true }).first().click();
      await pageA.getByRole("tab", { name: "Soil" }).filter({ visible: true }).first().click();
      await pageA
        .getByRole("button", { name: "Add lab sample" })
        .filter({ visible: true })
        .first()
        .click();

      const labDialog = pageA.getByRole("dialog");
      await expect(labDialog).toBeVisible();
      await labDialog.getByLabel(/Sample code/i).fill(`LAB-RES-${uniqueId.slice(-4)}`);
      await labDialog.getByLabel(/Soil pH/i).fill("7.1");
      await labDialog.getByRole("button", { name: "Save lab sample" }).click();
      await expect(labDialog).toBeHidden({ timeout: 15_000 });

      // Create 1 Virtual Sensor Node and run a drought SYNTHETIC simulation
      await pageA
        .getByRole("tab", { name: "Sensors & IoT" })
        .filter({ visible: true })
        .first()
        .click();
      await pageA
        .getByRole("button", { name: "Add device" })
        .filter({ visible: true })
        .first()
        .click();

      const devDialog = pageA.getByRole("dialog");
      await expect(devDialog).toBeVisible();
      await devDialog.getByRole("button", { name: /Virtual Simulator Node/i }).click();
      await devDialog.getByLabel(/Device code/i).fill("VSIM-RES-1");
      await devDialog.getByLabel(/Device name/i).fill("Research Virtual Node");
      await devDialog.getByRole("button", { name: "Register device" }).click();
      await expect(devDialog).toBeHidden({ timeout: 15_000 });

      await pageA
        .getByRole("button", { name: "Drought stress" })
        .filter({ visible: true })
        .first()
        .click();
      await pageA
        .getByRole("button", { name: "Run scenario" })
        .filter({ visible: true })
        .first()
        .click();
      await expect(
        pageA
          .getByLabel("Parcel sensor telemetry time-series chart")
          .filter({ visible: true })
          .first(),
      ).toBeVisible({ timeout: 15_000 });

      // 2. Invite User B as researcher via /app/settings/members -> extract invite link -> register, verify, and accept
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
        displayName: "Researcher Bob",
        password,
      });

      await pageB.goto(`${WEB_URL}/invitations/accept?token=${inviteToken}`, {
        waitUntil: "networkidle",
      });
      await expect(pageB.getByText(farmName)).toBeVisible();
      await pageB.getByRole("button", { name: "Accept invitation" }).click();
      await pageB.waitForURL(`${WEB_URL}/app/farms/${farmId}`);

      // 3. Signed in as User B (researcher), open /app/research via AppLeftRail
      await pageB
        .locator('nav[aria-label="Workspace sections"] a[href="/app/research"]')
        .filter({ visible: true })
        .first()
        .click();
      await pageB.waitForURL(`${WEB_URL}/app/research`);
      await expect(
        pageB.getByRole("heading", { name: "Research & Reproducible Exports" }),
      ).toBeVisible();

      // Submit CSV Research Bundle (.zip) with default settings (Include Virtual Simulator Telemetry unchecked)
      const csvTitle = `CSV Clean Bundle ${uniqueId.slice(-4)}`;
      await pageB.getByLabel(/Dataset title/i).fill(csvTitle);
      await pageB.getByLabel(/CSV Research Bundle/i).check();
      const syntheticCheckbox = pageB.getByLabel(/Include Virtual Simulator Telemetry/i);
      expect(await syntheticCheckbox.isChecked()).toBe(false);

      await pageB.getByRole("button", { name: "Generate provenance export" }).click();

      const csvRow = pageB.locator("tbody tr", { hasText: csvTitle });
      await expect(csvRow).toBeVisible({ timeout: 15_000 });
      await expect(csvRow.getByText("Succeeded")).toBeVisible({ timeout: 90_000 });

      const csvDownloadPromise = pageB.waitForEvent("download");
      await csvRow.getByRole("button", { name: "Download" }).click();
      const csvDownload = await csvDownloadPromise;
      const csvZipPath = await csvDownload.path();
      expect(csvZipPath).toBeTruthy();

      const zipBuf = fs.readFileSync(csvZipPath!);
      expect(zipBuf.byteLength).toBeGreaterThan(0);
      const entryNames = listZipEntryNames(zipBuf);
      expect(entryNames).toContain("provenance_manifest.json");
      expect(entryNames).toContain("ATTRIBUTIONS.txt");
      expect(entryNames).toContain("parcels.csv");
      expect(entryNames).toContain("soil_lab_measured.csv");
      expect(entryNames).not.toContain("sensor_readings_simulated.csv");

      // 4. Submit GeoJSON (.geojson) export with Include Virtual Simulator Telemetry (SYNTHETIC) checked
      const geoTitle = `GeoJSON Sim Bundle ${uniqueId.slice(-4)}`;
      await pageB.getByLabel(/Dataset title/i).fill(geoTitle);
      await pageB.getByLabel(/GeoJSON \(\.geojson\)/i).check();
      await syntheticCheckbox.check();
      expect(await syntheticCheckbox.isChecked()).toBe(true);

      await pageB.getByRole("button", { name: "Generate provenance export" }).click();

      const geoRow = pageB.locator("tbody tr", { hasText: geoTitle });
      await expect(geoRow).toBeVisible({ timeout: 15_000 });
      await expect(geoRow.getByText("Succeeded")).toBeVisible({ timeout: 90_000 });

      const geoDownloadPromise = pageB.waitForEvent("download");
      await geoRow.getByRole("button", { name: "Download" }).click();
      const geoDownload = await geoDownloadPromise;
      const geoFilePath = await geoDownload.path();
      expect(geoFilePath).toBeTruthy();

      const geoDoc = JSON.parse(fs.readFileSync(geoFilePath!, "utf8")) as {
        type: string;
        loamgrid_provenance?: {
          attributions?: Array<{ provider?: string }>;
        };
        features?: Array<{ properties?: { feature_kind?: string; is_virtual?: boolean } }>;
      };
      expect(geoDoc.type).toBe("FeatureCollection");
      expect(geoDoc.loamgrid_provenance).toBeDefined();
      const providersText = JSON.stringify(geoDoc.loamgrid_provenance?.attributions ?? []);
      expect(providersText).toContain("Copernicus");
      expect(providersText).toContain("Open-Meteo");
      expect(providersText).toContain("ISRIC");

      // 5. Confirm QuotaUsage / storage meter reflects non-zero storage_mb_used -> delete one export via ConfirmDialog
      const quotasPromise = pageB.waitForResponse(
        (res) => res.url().includes(`/api/v1/farms/${farmId}/quotas`) && res.status() === 200,
      );
      await pageB.reload({ waitUntil: "networkidle" });
      const quotasRes = await quotasPromise;
      const quotasData = (await quotasRes.json()) as { storage_mb_used: number };
      expect(quotasData.storage_mb_used).toBeGreaterThan(0);
      await expect(pageB.getByText(/\/ 250 MB/)).toBeVisible();

      const csvRowAfterReload = pageB.locator("tbody tr", { hasText: csvTitle });
      await csvRowAfterReload.getByRole("button", { name: "Delete export" }).click();
      const confirmDeleteDialog = pageB.getByRole("dialog");
      await expect(confirmDeleteDialog).toBeVisible();
      await confirmDeleteDialog.getByRole("button", { name: "Delete export" }).click();
      await expect(confirmDeleteDialog).toBeHidden({ timeout: 15_000 });
      await expect(pageB.locator("tbody tr", { hasText: csvTitle })).toHaveCount(0);

      expect(pageErrorsB, "uncaught page errors").toEqual([]);
      expect(consoleErrorsB, "console.error calls").toEqual([]);
    } finally {
      await contextA.close();
      await contextB.close();
    }
  });
});
