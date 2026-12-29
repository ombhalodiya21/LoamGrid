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

function runZonesFixtureSeeder(parcelAId: string, parcelBId: string): void {
  const repoRoot = path.resolve(__dirname, "../../..");
  const scriptPath = path.join(
    repoRoot,
    "apps",
    "worker",
    "scripts",
    "seed_e2e_zones_fixture.py",
  );
  const pythonBin = resolveWorkerPython();
  const out = execFileSync(
    pythonBin,
    [scriptPath, "--parcel-a-id", parcelAId, "--parcel-b-id", parcelBId],
    {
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
    },
  );
  expect(out).toContain("SEEDED_ZONES_OK");
}

test.describe("Live Management Zones E2E (Worker Clustering, PostGIS Merge & BOLA)", () => {
  test("3-scene gate, 4-zone NDVI+NDMI generation, 20m disclosure, overlay mutual exclusion, rename & merge, researcher read-only", async ({
    browser,
  }) => {
    test.setTimeout(180_000);
    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const emailA = `zones-admin-${uniqueId}@example.org`;
    const emailB = `zones-res-${uniqueId}@example.org`;
    const password = "ZonesE2EPassword2026!";
    const farmName = `Zones E2E Farm ${uniqueId}`;

    const contextA = await browser.newContext();
    const contextB = await browser.newContext();
    const pageA = await contextA.newPage();
    const pageB = await contextB.newPage();

    const pageErrors: string[] = [];
    const consoleErrors: string[] = [];
    const notFoundUrls: string[] = [];
    pageA.on("pageerror", (err) => pageErrors.push(err.message));
    pageA.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    pageA.on("response", (res) => {
      if (res.status() === 404) notFoundUrls.push(`A:${res.url()}`);
    });
    pageB.on("pageerror", (err) => pageErrors.push(err.message));
    pageB.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    pageB.on("response", (res) => {
      if (res.status() === 404) notFoundUrls.push(`B:${res.url()}`);
    });

    try {
      // 1. Register & verify User A -> create farm -> import Parcel A & Parcel B
      await registerVerifyAndLogin(pageA, {
        email: emailA,
        displayName: "Zones Admin",
        password,
      });

      await pageA.getByRole("button", { name: "Create farm" }).click();
      const createDialog = pageA.getByRole("dialog");
      await expect(createDialog).toBeVisible();
      await createDialog.getByLabel(/Farm name/i).fill(farmName);
      await createDialog.getByRole("button", { name: "Create farm" }).click();
      await pageA.waitForURL(/\/app\/farms\/[0-9a-f-]{36}$/i);
      const farmUrl = pageA.url();
      const farmId = farmUrl.split("/").pop() ?? "";

      await pageA.getByRole("button", { name: /Import GeoJSON/i }).first().click();
      const importDialog = pageA.getByRole("dialog");
      await expect(importDialog).toBeVisible();

      const twoParcelGeoJson = JSON.stringify({
        type: "FeatureCollection",
        features: [
          {
            type: "Feature",
            properties: { name: "Parcel A Clear", parcel_code: "ZN-PA" },
            geometry: {
              type: "Polygon",
              coordinates: [
                [
                  [70.800, 22.300],
                  [70.806, 22.300],
                  [70.806, 22.306],
                  [70.800, 22.306],
                  [70.800, 22.300],
                ],
              ],
            },
          },
          {
            type: "Feature",
            properties: { name: "Parcel B Cloudy", parcel_code: "ZN-PB" },
            geometry: {
              type: "Polygon",
              coordinates: [
                [
                  [70.810, 22.300],
                  [70.816, 22.300],
                  [70.816, 22.306],
                  [70.810, 22.306],
                  [70.810, 22.300],
                ],
              ],
            },
          },
        ],
      });

      const importRespPromise = pageA.waitForResponse(
        (res) => res.url().includes("/parcels/import") && res.request().method() === "POST",
      );
      await importDialog.getByLabel(/Or paste GeoJSON JSON/i).fill(twoParcelGeoJson);
      await importDialog.getByRole("button", { name: /Validate & import/i }).click();
      const importResp = await importRespPromise;
      expect(importResp.status()).toBe(200);
      const importBody = (await importResp.json()) as {
        created_parcel_ids?: string[];
      };
      expect(importBody.created_parcel_ids?.length).toBe(2);
      const parcelAId = importBody.created_parcel_ids![0]!;
      const parcelBId = importBody.created_parcel_ids![1]!;
      await expect(importDialog).toBeHidden({ timeout: 15_000 });

      runZonesFixtureSeeder(parcelAId, parcelBId);

      // 2. Select Parcel B -> open Zones tab -> Generate -> assert INSUFFICIENT_INPUTS
      await pageA.goto(farmUrl, { waitUntil: "networkidle" });
      await pageA.getByText("Parcel B Cloudy").filter({ visible: true }).first().click();

      const zonesTab = pageA.getByRole("tab", { name: "Zones" }).filter({ visible: true }).first();
      await zonesTab.click();

      await pageA.getByRole("button", { name: "Generate zone map" }).filter({ visible: true }).first().click();
      const genDialogB = pageA.getByRole("dialog");
      await expect(genDialogB).toBeVisible();
      await genDialogB.getByRole("button", { name: "Generate zone map" }).click();
      await expect(genDialogB).toBeHidden({ timeout: 15_000 });

      const insuffCard = pageA.getByTestId("zones-insufficient-card").filter({ visible: true }).first();
      await expect(insuffCard).toBeVisible({ timeout: 45_000 });
      await expect(insuffCard).toContainText(/2 cloud-free Sentinel-2 passes/i);
      await expect(insuffCard).toContainText(/at least 3 passes/i);
      await expect(
        insuffCard.getByRole("button", { name: /Open Satellite tab to sync passes/i }),
      ).toBeVisible();

      // 3. Select Parcel A -> open Zones tab -> Generate 4 zones NDVI + NDMI Combined (20m native)
      await pageA.getByText("Parcel A Clear").filter({ visible: true }).first().click();
      await zonesTab.click();

      await pageA.getByRole("button", { name: "Generate zone map" }).filter({ visible: true }).first().click();
      const genDialogA = pageA.getByRole("dialog");
      await expect(genDialogA).toBeVisible();
      await genDialogA.getByRole("button", { name: "4 zones" }).click();
      await genDialogA.getByText(/NDVI \+ NDMI Combined \(20m native\)/i).click();
      await genDialogA.getByRole("button", { name: "Generate zone map" }).click();
      await expect(genDialogA).toBeHidden({ timeout: 15_000 });

      // Wait for worker drain to transition ZoneMap to Ready (4 zones Z1-Z4)
      await expect(pageA.getByTestId("zone-row-Z1").filter({ visible: true }).first()).toBeVisible({
        timeout: 60_000,
      });
      await expect(pageA.getByTestId("zone-row-Z4").filter({ visible: true }).first()).toBeVisible();

      // 4. Verify 20m native badge + Copernicus attribution + ZoneOverlayControls + basemap toggle + mutual exclusion
      await expect(
        pageA.getByTestId("zone-tab-resolution-pill").filter({ visible: true }).first(),
      ).toHaveText(/20m native/i);

      const zoneOverlay = pageA
        .getByTestId("zone-overlay-controls")
        .filter({ visible: true })
        .first();
      await expect(zoneOverlay).toBeVisible({ timeout: 10_000 });
      await expect(zoneOverlay.getByTestId("zone-overlay-20m-pill")).toHaveText(/20m native/i);

      const methodBtn = pageA
        .getByRole("button", { name: "Method", exact: true })
        .filter({ visible: true })
        .first();
      await methodBtn.click();
      const provPopover = pageA.getByRole("dialog");
      await expect(provPopover).toBeVisible();
      await expect(
        provPopover.getByText(/Contains modified Copernicus Sentinel data/i).first(),
      ).toBeVisible();
      await expect(provPopover.getByText(/20 m/).first()).toBeVisible();
      await pageA.keyboard.press("Escape");
      await expect(provPopover).toBeHidden();

      // Toggle Map | Satellite basemap twice
      const mapBtn = pageA.getByRole("button", { name: "Map", exact: true }).filter({ visible: true }).first();
      const satBtn = pageA
        .getByRole("button", { name: "Satellite", exact: true })
        .filter({ visible: true })
        .first();
      await satBtn.click();
      await mapBtn.click();
      await satBtn.click();
      await mapBtn.click();
      await expect(zoneOverlay).toBeVisible();

      // Toggle Zones off -> toggle raw Satellite overlay on -> toggle Zones back on (mutual exclusion)
      await zoneOverlay.getByRole("button", { name: /Zones on/i }).click();
      await expect(pageA.getByTestId("zone-overlay-controls")).toBeHidden();
      const spectralControls = pageA
        .getByTestId("spectral-overlay-controls")
        .filter({ visible: true })
        .first();
      await expect(spectralControls).toBeVisible();
      await spectralControls.getByRole("button", { name: /Overlay off/i }).click();
      await expect(spectralControls.getByRole("button", { name: /Overlay on/i })).toBeVisible();

      await pageA
        .getByRole("button", { name: /Show on map/i })
        .filter({ visible: true })
        .first()
        .click();
      await expect(zoneOverlay).toBeVisible();
      await expect(pageA.getByTestId("spectral-overlay-controls")).toBeHidden();

      // 5. Rename Zone 1 inline -> confirm Edited badge -> Merge Zone 1 into Zone 2 -> 3 zones with summed area
      const z1Row = pageA.getByTestId("zone-row-Z1").filter({ visible: true }).first();
      const z2Row = pageA.getByTestId("zone-row-Z2").filter({ visible: true }).first();
      const z1Text = (await z1Row.textContent()) ?? "";
      const z2Text = (await z2Row.textContent()) ?? "";
      const z1AreaMatch = z1Text.match(/([\d.]+)\s*ha/);
      const z2AreaMatch = z2Text.match(/([\d.]+)\s*ha/);
      expect(z1AreaMatch).toBeTruthy();
      expect(z2AreaMatch).toBeTruthy();
      const expectedSumHa = Number(z1AreaMatch![1]) + Number(z2AreaMatch![1]);

      await pageA.getByRole("button", { name: "Edit Z1" }).filter({ visible: true }).first().click();
      const editDialog = pageA.getByRole("dialog");
      await expect(editDialog).toBeVisible();
      const labelField = editDialog.getByLabel(/Zone label/i);
      await labelField.fill("Zone 1 — Sandy Bench");
      await editDialog.getByRole("button", { name: "Save zone" }).click();
      await expect(editDialog).toBeHidden();

      await expect(pageA.getByText("Zone 1 — Sandy Bench").filter({ visible: true }).first()).toBeVisible();
      await expect(pageA.getByText("Edited").filter({ visible: true }).first()).toBeVisible();

      await pageA
        .getByRole("button", { name: /Merge two zones/i })
        .filter({ visible: true })
        .first()
        .click();
      const mergeDialog = pageA.getByRole("dialog");
      await expect(mergeDialog).toBeVisible();
      await mergeDialog.getByRole("button", { name: "Merge zones" }).click();
      await expect(mergeDialog).toBeHidden({ timeout: 15_000 });

      await expect(pageA.getByTestId("zone-row-Z4")).toBeHidden({ timeout: 15_000 });
      await expect(pageA.getByTestId("zone-row-Z3").filter({ visible: true }).first()).toBeVisible();
      const mergedZ1Text =
        (await pageA.getByTestId("zone-row-Z1").filter({ visible: true }).first().textContent()) ?? "";
      const mergedAreaMatch = mergedZ1Text.match(/([\d.]+)\s*ha/);
      expect(mergedAreaMatch).toBeTruthy();
      expect(Math.abs(Number(mergedAreaMatch![1]) - expectedSumHa)).toBeLessThan(0.15);

      // 6. Invite User B as researcher via Mailpit -> verify read-only Zones access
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
        displayName: "Zones Researcher",
        password,
      });
      await pageB.goto(`${WEB_URL}/invitations/accept?token=${inviteToken}`, {
        waitUntil: "networkidle",
      });
      await pageB.getByRole("button", { name: "Accept invitation" }).click();
      await pageB.waitForURL(farmUrl);

      await pageB.getByText("Parcel A Clear").filter({ visible: true }).first().click();
      await pageB.getByRole("tab", { name: "Zones" }).filter({ visible: true }).first().click();

      await expect(pageB.getByTestId("zone-row-Z1").filter({ visible: true }).first()).toBeVisible({
        timeout: 15_000,
      });
      await expect(pageB.getByText(/Read-only role/i).filter({ visible: true }).first()).toBeVisible();
      await expect(pageB.getByRole("button", { name: "Generate zone map" })).toHaveCount(0);
      await expect(pageB.getByRole("button", { name: /Merge two zones/i })).toHaveCount(0);
      await expect(pageB.getByRole("button", { name: /Edit Z1/i })).toHaveCount(0);
      await expect(pageB.getByRole("button", { name: /Archive map/i })).toHaveCount(0);

      expect(notFoundUrls, "404 responses").toEqual([]);
      expect(pageErrors, "uncaught page errors").toEqual([]);
      expect(consoleErrors, "console.error calls").toEqual([]);
    } finally {
      await contextA.close();
      await contextB.close();
    }
  });
});
