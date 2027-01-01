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

function runBenchmarksFixtureSeeder(): void {
  const repoRoot = path.resolve(__dirname, "../../..");
  const scriptPath = path.join(
    repoRoot,
    "apps",
    "worker",
    "scripts",
    "seed_e2e_benchmarks_fixture.py",
  );
  const pythonBin = resolveWorkerPython();
  const out = execFileSync(pythonBin, [scriptPath], {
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
  expect(out).toContain("SEEDED_BENCHMARKS_OK");
}

function assertNoLeakageKeys(obj: unknown): void {
  const forbidden = new Set([
    "min",
    "max",
    "farm_ids",
    "farm_names",
    "cohort_farm_count",
    "cohort_parcel_count",
  ]);
  if (Array.isArray(obj)) {
    for (const item of obj) {
      assertNoLeakageKeys(item);
    }
    return;
  }
  if (obj && typeof obj === "object") {
    for (const [key, val] of Object.entries(obj)) {
      expect(forbidden.has(key), `Forbidden privacy key leaked: ${key}`).toBe(false);
      assertNoLeakageKeys(val);
    }
  }
}

async function createIndianFarmWithWheatHarvestAndCost(
  page: Page,
  accessToken: string,
  {
    farmName,
    parcelName,
    parcelCode,
    grossKg,
    costInr,
    costUsd,
  }: {
    farmName: string;
    parcelName: string;
    parcelCode: string;
    grossKg: number;
    costInr: number;
    costUsd?: number;
  },
): Promise<{ farmId: string; farmUrl: string }> {
  await page.goto(`${WEB_URL}/app`, { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Create farm" }).click();
  const createDialog = page.getByRole("dialog");
  await expect(createDialog).toBeVisible();
  await createDialog.getByLabel(/Farm name/i).fill(farmName);
  await createDialog.getByLabel(/Country/i).selectOption("IN");
  await createDialog.getByLabel("IANA timezone").selectOption("Asia/Kolkata");
  await createDialog.getByRole("button", { name: "Create farm" }).click();
  await page.waitForURL(/\/app\/farms\/[0-9a-f-]{36}$/i);
  const farmUrl = page.url();
  const farmId = farmUrl.split("/").pop() ?? "";

  await page.getByRole("button", { name: /Import GeoJSON/i }).first().click();
  const importDialog = page.getByRole("dialog");
  await expect(importDialog).toBeVisible();
  const geoJson = JSON.stringify({
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        properties: { name: parcelName, parcel_code: parcelCode },
        geometry: {
          type: "Polygon",
          coordinates: [
            [
              [70.800, 22.300],
              [70.809, 22.300],
              [70.809, 22.309],
              [70.800, 22.309],
              [70.800, 22.300],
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
  const importBody = (await importResp.json()) as { created_parcel_ids?: string[] };
  const parcelId = importBody.created_parcel_ids?.[0];
  expect(parcelId).toBeTruthy();
  await expect(importDialog).toBeHidden({ timeout: 15_000 });

  const authHeaders = {
    Authorization: `Bearer ${accessToken}`,
    "Content-Type": "application/json",
    "X-LoamGrid-CSRF": "1",
  };

  const seasonResp = await fetch(`${API_URL}/api/v1/parcels/${parcelId}/seasons`, {
    method: "POST",
    headers: authHeaders,
    body: JSON.stringify({
      season_year: 2026,
      crop_name: "Winter Wheat",
      status: "harvested",
    }),
  });
  expect(seasonResp.status).toBe(201);
  const seasonBody = (await seasonResp.json()) as { id: string };

  const harvestResp = await fetch(`${API_URL}/api/v1/parcels/${parcelId}/harvests`, {
    method: "POST",
    headers: authHeaders,
    body: JSON.stringify({
      season_id: seasonBody.id,
      harvested_at: "2026-04-20",
      crop_name: "Winter Wheat",
      gross_quantity_kg: grossKg,
    }),
  });
  expect(harvestResp.status).toBe(201);

  const costResp = await fetch(`${API_URL}/api/v1/farms/${farmId}/costs`, {
    method: "POST",
    headers: authHeaders,
    body: JSON.stringify({
      parcel_id: parcelId,
      season_id: seasonBody.id,
      category: "seed",
      description: "Winter Wheat direct parcel seed cost",
      incurred_on: "2026-01-15",
      amount: costInr,
      currency_code: "INR",
    }),
  });
  expect(costResp.status).toBe(201);

  if (costUsd !== undefined) {
    const usdCostResp = await fetch(`${API_URL}/api/v1/farms/${farmId}/costs`, {
      method: "POST",
      headers: authHeaders,
      body: JSON.stringify({
        parcel_id: parcelId,
        season_id: seasonBody.id,
        category: "fertilizer",
        description: "Winter Wheat imported micronutrient USD cost",
        incurred_on: "2026-01-16",
        amount: costUsd,
        currency_code: "USD",
      }),
    });
    expect(usdCostResp.status).toBe(201);
  }

  return { farmId, farmUrl };
}

test.describe("Live 5-Farm Cooperative Benchmarking E2E (k >= 5, Currency Isolation & Instant Revocation)", () => {
  test("Opted-out -> 4-farm INSUFFICIENT_INPUTS -> 5th farm unlocks quartiles -> USD suppressed -> instant revoke wipes cohort -> researcher read-only", async ({
    browser,
  }) => {
    test.setTimeout(240_000);
    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const emailA = `bench-u1-${uniqueId}@example.org`;
    const emailB = `bench-u5-${uniqueId}@example.org`;
    const emailC = `bench-res-${uniqueId}@example.org`;
    const password = "BenchE2EPassword2026!";

    const contextA = await browser.newContext();
    const contextB = await browser.newContext();
    const contextC = await browser.newContext();
    const pageA = await contextA.newPage();
    const pageB = await contextB.newPage();
    const pageC = await contextC.newPage();

    const pageErrors: string[] = [];
    const consoleErrors: string[] = [];
    for (const [label, pg] of [
      ["A", pageA],
      ["B", pageB],
      ["C", pageC],
    ] as const) {
      pg.on("pageerror", (err) => pageErrors.push(`${label}:${err.message}`));
      pg.on("console", (msg) => {
        if (msg.type() === "error") consoleErrors.push(`${label}:${msg.text()}`);
      });
    }

    let farm1Id = "";
    let farm5Id = "";
    let tokenA = "";
    let tokenB = "";

    try {
      // 1. Register & verify User A (Farm 1 Admin) and User B (Farm 5 Admin) -> create Farm 1 & Farm 5 -> seed 3 INR + 2 USD + 2 Cotton peers
      tokenA = await registerVerifyAndLogin(pageA, {
        email: emailA,
        displayName: "Farm 1 Admin",
        password,
      });
      const farm1 = await createIndianFarmWithWheatHarvestAndCost(pageA, tokenA, {
        farmName: `Coop Farm 1 ${uniqueId}`,
        parcelName: "Farm 1 Wheat",
        parcelCode: "F1-01",
        grossKg: 35000,
        costInr: 10000,
        costUsd: 150,
      });
      farm1Id = farm1.farmId;

      tokenB = await registerVerifyAndLogin(pageB, {
        email: emailB,
        displayName: "Farm 5 Admin",
        password,
      });
      const farm5 = await createIndianFarmWithWheatHarvestAndCost(pageB, tokenB, {
        farmName: `Coop Farm 5 ${uniqueId}`,
        parcelName: "Farm 5 Wheat",
        parcelCode: "F5-01",
        grossKg: 72000,
        costInr: 22000,
      });
      farm5Id = farm5.farmId;

      runBenchmarksFixtureSeeder();

      // 2. User A opens /app/research -> Cooperative Benchmarks -> confirms opted-out gate -> opts in (4 farms total -> INSUFFICIENT_INPUTS)
      await pageA.goto(`${WEB_URL}/app/research?tab=benchmarks`, { waitUntil: "networkidle" });
      await expect(pageA.getByText(/Reciprocal opt-in required/i)).toBeVisible({ timeout: 15_000 });

      await pageA.getByLabel(/Agro-region code/i).fill("IN-GJ");
      await pageA.getByLabel(/Operational Economics/i).check();
      await pageA.getByRole("button", { name: "Opt in & save consent" }).click();

      await expect(
        pageA.getByText(/Consent settings saved and cohorts recomputed synchronously/i),
      ).toBeVisible({ timeout: 15_000 });
      await expect(
        pageA.getByText(/Fewer than 5 opted-in farms in this cohort/i).first(),
      ).toBeVisible({ timeout: 15_000 });

      // 3. User B (Farm 5 Admin) opts Farm 5 in (IN-GJ, share_economics=True) -> reaches 5 distinct farms!
      await pageB.goto(`${WEB_URL}/app/research?tab=benchmarks`, { waitUntil: "networkidle" });
      await pageB.getByLabel(/Agro-region code/i).fill("IN-GJ");
      await pageB.getByLabel(/Operational Economics/i).check();
      await pageB.getByRole("button", { name: "Opt in & save consent" }).click();
      await expect(
        pageB.getByText(/Consent settings saved and cohorts recomputed synchronously/i),
      ).toBeVisible({ timeout: 15_000 });

      // 4. Back in User A's browser: refresh, explicitly select winter_wheat / 2026 / Regional / INR, & inspect live /benchmarks/compare response + DOM
      const compareBodies: Array<{
        data?: {
          scope?: string;
          selected_currency_code?: string | null;
          metrics?: Array<{
            metric_code: string;
            status: string;
            p25: string | null;
            p50: string | null;
            p75: string | null;
            cohort_size_band: string | null;
            calibrated_farm_fraction: number | null;
          }>;
        };
      }> = [];
      pageA.on("response", async (res) => {
        if (res.url().includes(`/farms/${farm1Id}/benchmarks/compare`) && res.status() === 200) {
          const json = (await res.json().catch(() => null)) as (typeof compareBodies)[number] | null;
          if (json) compareBodies.push(json);
        }
      });

      await pageA.reload({ waitUntil: "networkidle" });
      await pageA.getByLabel(/^Crop$/i).selectOption("winter_wheat");
      await pageA.getByLabel(/Season year/i).selectOption("2026");
      await pageA.getByRole("button", { name: /Regional \(IN-GJ\)/i }).click();
      await pageA.getByLabel(/Economics currency/i).selectOption("INR");

      await expect(
        pageA.getByText("Interquartile Peer Distribution (P25–P75 IQR + Median P50)"),
      ).toBeVisible({ timeout: 15_000 });
      await expect(
        pageA.getByRole("img", { name: /Cooperative benchmark quartile chart/i }),
      ).toBeVisible();
      await expect(pageA.getByText("5-9 farms").first()).toBeVisible();
      await expect(pageA.getByText("Harvest Yield").first()).toBeVisible();
      await expect(pageA.getByText("Direct Cost / ha").first()).toBeVisible();

      const readyInrBody = [...compareBodies]
        .reverse()
        .find((b) => b.data?.scope === "regional" && b.data?.selected_currency_code === "INR");
      expect(readyInrBody).toBeTruthy();
      const yieldMetric = readyInrBody!.data!.metrics!.find((m) => m.metric_code === "yield_t_ha");
      const costMetric = readyInrBody!.data!.metrics!.find((m) => m.metric_code === "cost_per_ha");
      expect(yieldMetric?.status).toBe("ready");
      expect(costMetric?.status).toBe("ready");
      expect(yieldMetric?.cohort_size_band).toBe("5-9 farms");

      const breakdownTable = pageA.locator("table").first();
      await expect(breakdownTable).toContainText(String(yieldMetric!.p25));
      await expect(breakdownTable).toContainText(String(yieldMetric!.p50));
      await expect(breakdownTable).toContainText(String(yieldMetric!.p75));
      await expect(breakdownTable).toContainText(String(costMetric!.p25));
      await expect(breakdownTable).toContainText(String(costMetric!.p50));
      await expect(breakdownTable).toContainText(String(costMetric!.p75));

      // Switch currency to USD -> cost_per_ha (USD) stays strictly INSUFFICIENT_INPUTS (only 3 USD farms < 5!)
      await pageA.getByLabel(/Economics currency/i).selectOption("USD");
      const costRowUsd = breakdownTable.locator("tr", { hasText: "Direct Cost / ha" });
      await expect(costRowUsd).toContainText("USD/ha", { timeout: 15_000 });
      await expect(costRowUsd).toContainText(/Fewer than 5 opted-in farms in this cohort/i, {
        timeout: 15_000,
      });

      // Inspect intercepted API responses and DOM: zero min, max, cohort_farm_count, or peer farm names
      expect(compareBodies.length).toBeGreaterThanOrEqual(1);
      for (const body of compareBodies) {
        assertNoLeakageKeys(body);
        expect(JSON.stringify(body)).not.toContain("E2E Coop Peer");
      }
      const domText = await pageA.locator("main").innerText();
      expect(domText).not.toContain("E2E Coop Peer");

      // 5. User B revokes Farm 5 immediately inside <ConfirmDialog />
      const showConsentBtn = pageB.getByRole("button", { name: "Show consent settings" });
      if (await showConsentBtn.isVisible().catch(() => false)) {
        await showConsentBtn.click();
      }
      await pageB.getByRole("button", { name: "Revoke participation immediately" }).click();
      const revokeDlg = pageB.getByRole("dialog");
      await expect(revokeDlg).toBeVisible();
      await revokeDlg.getByRole("button", { name: "Revoke immediately" }).click();
      await expect(
        pageB.getByText(/Participation revoked immediately/i),
      ).toBeVisible({ timeout: 15_000 });

      // 6. Refresh User A with ZERO worker run -> cohorts immediately revert to INSUFFICIENT_INPUTS!
      await pageA.reload({ waitUntil: "networkidle" });
      await expect(
        pageA.getByText(/Fewer than 5 opted-in farms in this cohort/i).first(),
      ).toBeVisible({ timeout: 15_000 });
      await expect(
        pageA.getByText("Interquartile Peer Distribution (P25–P75 IQR + Median P50)"),
      ).toHaveCount(0);

      // 7. Invite User C (researcher) to Farm 1 via Mailpit -> verify read-only UI & 403 on write API
      await pageA.goto(`${WEB_URL}/app/settings/members?farmId=${farm1Id}`, {
        waitUntil: "networkidle",
      });
      await pageA.getByLabel(/Collaborator email/i).fill(emailC);
      await pageA.getByLabel(/Assigned role/i).selectOption("researcher");
      await pageA.getByRole("button", { name: "Send invitation" }).click();
      await expect(pageA.getByText(`Invitation sent to ${emailC}`)).toBeVisible();

      const inviteUrl = await pollMailpitForLink(
        emailC,
        "Invitation to join",
        "/invitations/accept",
      );
      const inviteToken = new URL(inviteUrl).searchParams.get("token");
      expect(inviteToken).toBeTruthy();

      const tokenC = await registerVerifyAndLogin(pageC, {
        email: emailC,
        displayName: "Farm 1 Researcher",
        password,
      });
      await pageC.goto(`${WEB_URL}/invitations/accept?token=${inviteToken}`, {
        waitUntil: "networkidle",
      });
      await pageC.getByRole("button", { name: "Accept invitation" }).click();
      await pageC.waitForURL(farm1.farmUrl);

      await pageC.goto(`${WEB_URL}/app/research?tab=benchmarks`, { waitUntil: "networkidle" });
      const showConsentBtnC = pageC.getByRole("button", { name: "Show consent settings" });
      if (await showConsentBtnC.isVisible().catch(() => false)) {
        await showConsentBtnC.click();
      }
      await expect(
        pageC.getByText(/Only a farm administrator can change cooperative opt-in settings/i),
      ).toBeVisible({ timeout: 15_000 });
      await expect(pageC.getByRole("button", { name: "Opt in & save consent" })).toHaveCount(0);
      await expect(
        pageC.getByRole("button", { name: "Revoke participation immediately" }),
      ).toHaveCount(0);

      const forbiddenPut = await fetch(`${API_URL}/api/v1/farms/${farm1Id}/benchmark-opt-in`, {
        method: "PUT",
        headers: {
          Authorization: `Bearer ${tokenC}`,
          "Content-Type": "application/json",
          "X-LoamGrid-CSRF": "1",
        },
        body: JSON.stringify({ is_opted_in: true, region_code: "IN-GJ" }),
      });
      expect(forbiddenPut.status).toBe(403);

      expect(pageErrors, "uncaught page errors").toEqual([]);
      expect(consoleErrors, "console.error calls").toEqual([]);
    } finally {
      // Clean up test farms so repeated E2E runs start from an exact 0-farm state
      for (const [fid, tok] of [
        [farm1Id, tokenA],
        [farm5Id, tokenB],
      ] as const) {
        if (fid && tok) {
          await fetch(`${API_URL}/api/v1/farms/${fid}`, {
            method: "DELETE",
            headers: { Authorization: `Bearer ${tok}`, "X-LoamGrid-CSRF": "1" },
          }).catch(() => undefined);
        }
      }
      await contextA.close();
      await contextB.close();
      await contextC.close();
    }
  });
});
