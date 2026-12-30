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

/** Parse ZIP entries and decompress stored/deflated payloads using Node stdlib only. */
function readZipEntries(buf: Buffer): Map<string, Buffer> {
  const EOCD_SIG = 0x06054b50;
  const CD_SIG = 0x02014b50;
  const LFH_SIG = 0x04034b50;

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

  const entries = new Map<string, Buffer>();
  let pos = cdOffset;
  for (let i = 0; i < totalEntries; i += 1) {
    if (buf.readUInt32LE(pos) !== CD_SIG) {
      throw new Error(`Invalid ZIP Central Directory signature at offset ${pos}.`);
    }
    const compressionMethod = buf.readUInt16LE(pos + 10);
    const compressedSize = buf.readUInt32LE(pos + 20);
    const nameLen = buf.readUInt16LE(pos + 28);
    const extraLen = buf.readUInt16LE(pos + 30);
    const commentLen = buf.readUInt16LE(pos + 32);
    const localHeaderOffset = buf.readUInt32LE(pos + 42);
    const name = buf.subarray(pos + 46, pos + 46 + nameLen).toString("utf8");

    if (buf.readUInt32LE(localHeaderOffset) !== LFH_SIG) {
      throw new Error(`Invalid ZIP local file header signature for ${name}.`);
    }
    const lfNameLen = buf.readUInt16LE(localHeaderOffset + 26);
    const lfExtraLen = buf.readUInt16LE(localHeaderOffset + 28);
    const dataStart = localHeaderOffset + 30 + lfNameLen + lfExtraLen;
    const rawSlice = buf.subarray(dataStart, dataStart + compressedSize);

    let data: Buffer;
    if (compressionMethod === 0) {
      data = rawSlice;
    } else if (compressionMethod === 8) {
      data = zlib.inflateRawSync(rawSlice);
    } else {
      throw new Error(`Unsupported ZIP compression method ${compressionMethod} for ${name}.`);
    }

    entries.set(name, data);
    pos += 46 + nameLen + extraLen + commentLen;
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

function isoDaysAgo(daysAgo: number): string {
  const dt = new Date(Date.now() - daysAgo * 86_400_000);
  return dt.toISOString().slice(0, 10);
}

test.describe("Live VRA Prescription Export & Cloning E2E (Worker Shapefile + ISOXML & BOLA)", () => {
  test("Zones -> Urea 200kg shortfall -> Blank rates -> Map preview -> Label gate -> Shapefile & ISOXML ZIP verification -> Clone -> Researcher read-only", async ({
    browser,
  }) => {
    test.setTimeout(210_000);
    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const emailA = `vra-admin-${uniqueId}@example.org`;
    const emailB = `vra-res-${uniqueId}@example.org`;
    const password = "VraE2EPassword2026!";
    const farmName = `VRA E2E Farm ${uniqueId}`;

    const contextA = await browser.newContext({ acceptDownloads: true });
    const contextB = await browser.newContext({ acceptDownloads: true });
    const pageA = await contextA.newPage();
    const pageB = await contextB.newPage();

    const pageErrors: string[] = [];
    const consoleErrors: string[] = [];
    const notFoundUrls: string[] = [];
    for (const [label, pg] of [
      ["A", pageA],
      ["B", pageB],
    ] as const) {
      pg.on("pageerror", (err) => pageErrors.push(`${label}:${err.message}`));
      pg.on("console", (msg) => {
        if (msg.type() === "error") consoleErrors.push(`${label}:${msg.text()}`);
      });
      pg.on("response", (res) => {
        if (res.status() === 404) notFoundUrls.push(`${label}:${res.url()}`);
      });
    }

    try {
      // 1. Register & verify User A -> create farm -> import Parcel A & Parcel B -> seed 3 clear S2 passes
      await registerVerifyAndLogin(pageA, {
        email: emailA,
        displayName: "VRA Admin",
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
            properties: { name: "VRA North Block", parcel_code: "VR-PA" },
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
            properties: { name: "VRA Aux Block", parcel_code: "VR-PB" },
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
      const importBody = (await importResp.json()) as { created_parcel_ids?: string[] };
      expect(importBody.created_parcel_ids?.length).toBe(2);
      const parcelAId = importBody.created_parcel_ids![0]!;
      const parcelBId = importBody.created_parcel_ids![1]!;
      await expect(importDialog).toBeHidden({ timeout: 15_000 });

      runZonesFixtureSeeder(parcelAId, parcelBId);

      // Generate ready 3-zone NDVI + NDMI (20m native) Management Zone Map
      await pageA.goto(farmUrl, { waitUntil: "networkidle" });
      await pageA.getByText("VRA North Block").filter({ visible: true }).first().click();

      const zonesTab = pageA.getByRole("tab", { name: "Zones" }).filter({ visible: true }).first();
      await zonesTab.click();

      await pageA
        .getByRole("button", { name: "Generate zone map" })
        .filter({ visible: true })
        .first()
        .click();
      const genDialog = pageA.getByRole("dialog");
      await expect(genDialog).toBeVisible();
      await genDialog.getByRole("button", { name: "3 zones" }).click();
      await genDialog.getByText(/NDVI \+ NDMI Combined \(20m native\)/i).click();
      await genDialog.getByRole("button", { name: "Generate zone map" }).click();
      await expect(genDialog).toBeHidden({ timeout: 15_000 });

      await expect(pageA.getByTestId("zone-row-Z1").filter({ visible: true }).first()).toBeVisible({
        timeout: 60_000,
      });
      await expect(pageA.getByTestId("zone-row-Z3").filter({ visible: true }).first()).toBeVisible();

      // 2. In /app/operations, add Urea 46-0-0 (fertilizer, kg) and receive 200 kg stock lot ($0.50/kg, USD)
      await pageA.goto(`${WEB_URL}/app/operations`, { waitUntil: "networkidle" });
      await pageA.getByRole("tab", { name: "Input Catalog" }).click();
      await pageA.getByRole("button", { name: "Add input" }).click();
      let opsDlg = pageA.getByRole("dialog");
      await opsDlg.getByLabel(/Product or input name/i).fill("Urea 46-0-0");
      await opsDlg.getByLabel(/Category/i).selectOption("fertilizer");
      await opsDlg.getByLabel(/Canonical unit/i).selectOption("kg");
      await opsDlg.getByRole("button", { name: "Save input" }).click();
      await expect(opsDlg).toBeHidden({ timeout: 15_000 });

      await pageA.getByRole("tab", { name: "Inventory Lots" }).click();
      await pageA.getByRole("button", { name: "Receive stock lot" }).click();
      opsDlg = pageA.getByRole("dialog");
      await opsDlg.getByLabel(/Catalog input/i).selectOption({ label: "Urea 46-0-0 (kg)" });
      await opsDlg.getByLabel(/Batch \/ lot code/i).fill("UREA-VRA-01");
      await opsDlg.getByLabel(/Initial quantity/i).fill("200");
      await opsDlg.getByLabel(/Unit cost/i).fill("0.50");
      await opsDlg.getByLabel(/^Currency$/i).fill("USD");
      await opsDlg.getByLabel(/Purchase date/i).fill(isoDaysAgo(3));
      await opsDlg.getByRole("button", { name: "Receive lot" }).click();
      await expect(opsDlg).toBeHidden({ timeout: 15_000 });
      await expect(pageA.getByText("200.00 / 200.00 kg")).toBeVisible();

      // 3. Return to parcel -> Zones -> VRA Prescriptions -> Create draft (verify all 3 rate inputs start blank!)
      await pageA.goto(farmUrl, { waitUntil: "networkidle" });
      await pageA.getByText("VRA North Block").filter({ visible: true }).first().click();
      await pageA.getByRole("tab", { name: "Zones" }).filter({ visible: true }).first().click();
      await pageA
        .getByRole("tab", { name: "VRA Prescriptions" })
        .filter({ visible: true })
        .first()
        .click();

      await pageA
        .getByRole("button", { name: "New prescription" })
        .filter({ visible: true })
        .first()
        .click();
      const createRxDlg = pageA.getByRole("dialog");
      await expect(createRxDlg).toBeVisible();

      await createRxDlg.getByLabel(/Prescription title/i).fill("Urea Topdress E2E");
      await createRxDlg.getByLabel(/Linked farm input/i).selectOption({ label: "Urea 46-0-0 (kg)" });
      await createRxDlg.getByLabel(/Rate unit/i).selectOption("kg_ha");

      const z1RateInput = createRxDlg.getByLabel(/Z1 Per-zone target rates/i);
      const z2RateInput = createRxDlg.getByLabel(/Z2 Per-zone target rates/i);
      const z3RateInput = createRxDlg.getByLabel(/Z3 Per-zone target rates/i);
      expect(await z1RateInput.inputValue()).toBe("");
      expect(await z2RateInput.inputValue()).toBe("");
      expect(await z3RateInput.inputValue()).toBe("");

      await z1RateInput.fill("220");
      await z2RateInput.fill("170");
      await z3RateInput.fill("120");
      await createRxDlg.getByRole("button", { name: "Create draft prescription" }).click();
      await expect(createRxDlg).toBeHidden({ timeout: 15_000 });

      // 4. Verify VraInventorySanityCard shows exact required kg, available 200 kg, and Stock shortfall
      const invCard = pageA.getByTestId("vra-inventory-sanity-card").filter({ visible: true }).first();
      await expect(invCard).toBeVisible({ timeout: 15_000 });
      await expect(invCard.getByTestId("vra-inventory-status-pill")).toHaveText(/Stock shortfall/i);
      await expect(invCard).toContainText("200 kg");

      // 5. Toggle Preview rates on map -> toggle Map | Satellite twice
      await pageA
        .getByRole("button", { name: "Preview rates on map" })
        .filter({ visible: true })
        .first()
        .click();
      await expect(
        pageA.getByRole("button", { name: "Showing rates on map" }).filter({ visible: true }).first(),
      ).toBeVisible();

      const mapBtn = pageA.getByRole("button", { name: "Map", exact: true }).filter({ visible: true }).first();
      const satBtn = pageA
        .getByRole("button", { name: "Satellite", exact: true })
        .filter({ visible: true })
        .first();
      await satBtn.click();
      await mapBtn.click();
      await satBtn.click();
      await mapBtn.click();

      // 6. Open Approve & Export modal -> verify button stays disabled while checkbox is unchecked -> check & submit Both
      await pageA
        .getByRole("button", { name: "Approve & Export" })
        .filter({ visible: true })
        .first()
        .click();
      const exportDlg = pageA.getByRole("dialog");
      await expect(exportDlg).toBeVisible();

      const confirmExportBtn = exportDlg.getByRole("button", { name: "Approve & generate files" });
      const labelCheckbox = exportDlg.getByRole("checkbox");
      await exportDlg.getByLabel(/Export bundle format/i).selectOption("both");
      expect(await labelCheckbox.isChecked()).toBe(false);
      await expect(confirmExportBtn).toBeDisabled();

      await labelCheckbox.check();
      await expect(confirmExportBtn).toBeEnabled();
      await confirmExportBtn.click();
      await expect(exportDlg).toBeHidden({ timeout: 15_000 });

      // Wait for worker to mark prescription Ready and reveal downloads
      const downloadsCard = pageA.getByTestId("vra-downloads-card").filter({ visible: true }).first();
      await expect(downloadsCard).toBeVisible({ timeout: 60_000 });

      // 7. Download & inspect BOTH Shapefile ZIP and ISOXML ZIP
      const shpDownloadPromise = pageA.waitForEvent("download");
      await downloadsCard.getByRole("button", { name: /ESRI Shapefile/i }).click();
      const shpDownload = await shpDownloadPromise;
      const shpPath = await shpDownload.path();
      expect(shpPath).toBeTruthy();
      const shpEntries = readZipEntries(fs.readFileSync(shpPath!));
      const shpNames = Array.from(shpEntries.keys());
      expect(shpNames.some((n) => n.endsWith(".shp"))).toBe(true);
      expect(shpNames.some((n) => n.endsWith(".shx"))).toBe(true);
      expect(shpNames.some((n) => n.endsWith(".dbf"))).toBe(true);
      expect(shpNames.some((n) => n.endsWith(".prj"))).toBe(true);
      expect(shpNames.some((n) => n.endsWith(".cpg"))).toBe(true);
      expect(shpEntries.has("PRESCRIPTION_SUMMARY.txt")).toBe(true);
      expect(shpEntries.has("provenance_manifest.json")).toBe(true);
      expect(shpEntries.has("ATTRIBUTIONS.txt")).toBe(true);

      const manifest = JSON.parse(shpEntries.get("provenance_manifest.json")!.toString("utf8")) as {
        source_zone_map: { effective_native_resolution_m: number; resolution_disclosure: string };
        attributions: Array<{ provider: string; attribution: string }>;
      };
      expect(manifest.source_zone_map.effective_native_resolution_m).toBe(20);
      expect(manifest.source_zone_map.resolution_disclosure).toContain("20 m native");
      expect(
        manifest.attributions.some((a) => a.attribution.includes("Contains modified Copernicus Sentinel data")),
      ).toBe(true);

      const isoDownloadPromise = pageA.waitForEvent("download");
      await downloadsCard.getByRole("button", { name: /ISOXML TASKDATA/i }).click();
      const isoDownload = await isoDownloadPromise;
      const isoPath = await isoDownload.path();
      expect(isoPath).toBeTruthy();
      const isoEntries = readZipEntries(fs.readFileSync(isoPath!));
      expect(isoEntries.has("TASKDATA/TASKDATA.XML")).toBe(true);
      const taskXml = isoEntries.get("TASKDATA/TASKDATA.XML")!.toString("utf8");
      expect(taskXml).toContain('<PDV A="0006" B="22000"');
      expect(taskXml).toContain('C="0.01"');
      expect(taskXml).toContain('<TZN A="0"');
      expect(taskXml).toContain("<LSG");

      // 8. Click Clone as new draft -> new Draft revision appears with rates copied & original Ready untouched
      await pageA
        .getByRole("button", { name: "Clone as new draft" })
        .filter({ visible: true })
        .first()
        .click();
      await expect(
        pageA.getByText(/Cloned into a new editable draft prescription/i).filter({ visible: true }).first(),
      ).toBeVisible({ timeout: 15_000 });
      await expect(
        pageA.getByRole("button", { name: "Save zone rates" }).filter({ visible: true }).first(),
      ).toBeVisible();
      const selector = pageA.getByLabel("Select VRA prescription").filter({ visible: true }).first();
      await expect(selector).toContainText("Urea Topdress E2E (Copy)");
      await expect(selector).toContainText("Urea Topdress E2E (Ready)");

      // 9. Invite User B as researcher via Mailpit -> verify read-only VRA view + Ready downloads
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
        displayName: "VRA Researcher",
        password,
      });
      await pageB.goto(`${WEB_URL}/invitations/accept?token=${inviteToken}`, {
        waitUntil: "networkidle",
      });
      await pageB.getByRole("button", { name: "Accept invitation" }).click();
      await pageB.waitForURL(farmUrl);

      await pageB.getByText("VRA North Block").filter({ visible: true }).first().click();
      await pageB.getByRole("tab", { name: "Zones" }).filter({ visible: true }).first().click();
      await pageB
        .getByRole("tab", { name: "VRA Prescriptions" })
        .filter({ visible: true })
        .first()
        .click();

      // Switch to the Ready prescription (or select it if needed)
      const bSelector = pageB.getByLabel("Select VRA prescription").filter({ visible: true }).first();
      await expect(bSelector).toBeVisible({ timeout: 15_000 });
      const readyOptValue = await bSelector.evaluate((sel) => {
        const el = sel as HTMLSelectElement;
        const opt = Array.from(el.options).find((o) => o.text.includes("(Ready)"));
        return opt?.value ?? "";
      });
      expect(readyOptValue).toBeTruthy();
      await bSelector.selectOption(readyOptValue);

      await expect(pageB.getByTestId("vra-inventory-sanity-card").filter({ visible: true }).first()).toBeVisible();
      const bDownloads = pageB.getByTestId("vra-downloads-card").filter({ visible: true }).first();
      await expect(bDownloads).toBeVisible({ timeout: 15_000 });

      const resDlPromise = pageB.waitForEvent("download");
      await bDownloads.getByRole("button", { name: /ISOXML TASKDATA/i }).click();
      const resDl = await resDlPromise;
      expect(await resDl.path()).toBeTruthy();

      // Researcher write controls MUST be hidden/absent
      await expect(pageB.getByRole("button", { name: "New prescription" })).toHaveCount(0);
      await expect(pageB.getByRole("button", { name: "Save zone rates" })).toHaveCount(0);
      await expect(pageB.getByRole("button", { name: "Approve & Export" })).toHaveCount(0);
      await expect(pageB.getByRole("button", { name: "Clone as new draft" })).toHaveCount(0);
      await expect(pageB.getByRole("button", { name: "Archive prescription" })).toHaveCount(0);

      expect(notFoundUrls, "404 responses").toEqual([]);
      expect(pageErrors, "uncaught page errors").toEqual([]);
      expect(consoleErrors, "console.error calls").toEqual([]);
    } finally {
      await contextA.close();
      await contextB.close();
    }
  });
});
