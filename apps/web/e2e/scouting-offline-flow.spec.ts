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

/**
 * Programmatically build a valid baseline JPEG containing a real APP1 Exif\0\0 segment
 * with Camera Make/Model and GPS IFD markers so no binary fixture is committed to git.
 */
function buildJpegWithRealExifBuffer(): Buffer {
  // Minimal valid 4x4 baseline RGB JPEG verified decodable by Pillow (SOI + APP0 + DQT + SOF0 + DHT + SOS + ECS + EOI)
  const minimalJpegB64 =
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8SEhEPERETFhwXExQaFRERGCEYGh0dHx8fExciJCIeJBweHx7/2wBDAQUFBQcGBw4ICA4eFBEUHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh7/wAARCAAEAAQDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDxeiiiuU+PP//Z";
  const cleanJpeg = Buffer.from(minimalJpegB64, "base64");

  // Build TIFF little-endian EXIF payload: IFD0 (Make + GPSInfo pointer) + GPS IFD
  const makeStr = Buffer.from("LoamGridTestCam\0", "ascii"); // 16 bytes
  // Header (8) + IFD0 count (2) + 2 entries (24) + next IFD (4) = 38 bytes
  const makeOffset = 38;
  const gpsIfdOffset = makeOffset + makeStr.length; // 54
  // GPS IFD: count (2) + 2 entries (24) + next IFD (4) = 30 bytes
  const gpsLatOffset = gpsIfdOffset + 30; // 84 (24 bytes: 3 RATIONALs)
  const totalTiffLen = gpsLatOffset + 24; // 108

  const tiff = Buffer.alloc(totalTiffLen);
  // TIFF header: "II", 42, offset 8
  tiff.write("II", 0, "ascii");
  tiff.writeUInt16LE(42, 2);
  tiff.writeUInt32LE(8, 4);

  // IFD0: 2 entries
  tiff.writeUInt16LE(2, 8);
  // Tag 0x010F (Make), type 2 (ASCII), count 16, offset makeOffset
  tiff.writeUInt16LE(0x010f, 10);
  tiff.writeUInt16LE(2, 12);
  tiff.writeUInt32LE(makeStr.length, 14);
  tiff.writeUInt32LE(makeOffset, 18);
  // Tag 0x8825 (GPSInfoIFDPointer), type 4 (LONG), count 1, offset gpsIfdOffset
  tiff.writeUInt16LE(0x8825, 22);
  tiff.writeUInt16LE(4, 24);
  tiff.writeUInt32LE(1, 26);
  tiff.writeUInt32LE(gpsIfdOffset, 30);
  // Next IFD = 0
  tiff.writeUInt32LE(0, 34);

  makeStr.copy(tiff, makeOffset);

  // GPS IFD: 2 entries
  tiff.writeUInt16LE(2, gpsIfdOffset);
  // Tag 0x0001 (GPSLatitudeRef), type 2 (ASCII), count 2, inline "N\0\0\0"
  tiff.writeUInt16LE(0x0001, gpsIfdOffset + 2);
  tiff.writeUInt16LE(2, gpsIfdOffset + 4);
  tiff.writeUInt32LE(2, gpsIfdOffset + 6);
  tiff.write("N\0\0\0", gpsIfdOffset + 10, "ascii");
  // Tag 0x0002 (GPSLatitude), type 5 (RATIONAL), count 3, offset gpsLatOffset
  tiff.writeUInt16LE(0x0002, gpsIfdOffset + 14);
  tiff.writeUInt16LE(5, gpsIfdOffset + 16);
  tiff.writeUInt32LE(3, gpsIfdOffset + 18);
  tiff.writeUInt32LE(gpsLatOffset, gpsIfdOffset + 22);
  tiff.writeUInt32LE(0, gpsIfdOffset + 26);

  // 22 deg 18 min 15 sec
  tiff.writeUInt32LE(22, gpsLatOffset);
  tiff.writeUInt32LE(1, gpsLatOffset + 4);
  tiff.writeUInt32LE(18, gpsLatOffset + 8);
  tiff.writeUInt32LE(1, gpsLatOffset + 12);
  tiff.writeUInt32LE(15, gpsLatOffset + 16);
  tiff.writeUInt32LE(1, gpsLatOffset + 20);

  const exifMagic = Buffer.from("Exif\0\0", "ascii");
  const app1Payload = Buffer.concat([exifMagic, tiff]);
  const app1Header = Buffer.alloc(4);
  app1Header.writeUInt16BE(0xffe1, 0);
  app1Header.writeUInt16BE(app1Payload.length + 2, 2);

  // Insert APP1 segment immediately after SOI (first 2 bytes FF D8)
  return Buffer.concat([cleanJpeg.subarray(0, 2), app1Header, app1Payload, cleanJpeg.subarray(2)]);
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

  await page.goto(`${WEB_URL}/login`, { waitUntil: "networkidle" });
  const loginRespPromise = page.waitForResponse(
    (res) => res.url().includes("/api/v1/auth/login") && res.request().method() === "POST",
  );
  await page.getByLabel(/Email address/i).filter({ visible: true }).fill(email);
  await page.getByLabel(/^Password/i).filter({ visible: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  const loginResp = await loginRespPromise;
  expect(loginResp.status()).toBe(200);
  const loginBody = (await loginResp.json()) as { access_token: string };
  await page.waitForURL(`${WEB_URL}/app`);
  return loginBody.access_token;
}

async function readIndexedDbCounts(page: Page): Promise<Record<string, number>> {
  return await page.evaluate(async () => {
    const stores = ["pending_ops", "pending_attachments", "cached_events", "sync_conflicts"];
    return await new Promise<Record<string, number>>((resolve) => {
      const req = indexedDB.open("loamgrid-offline-v1", 1);
      req.onerror = () => resolve({});
      req.onsuccess = () => {
        const db = req.result;
        const existing = stores.filter((s) => db.objectStoreNames.contains(s));
        if (existing.length === 0) {
          db.close();
          resolve({});
          return;
        }
        const tx = db.transaction(existing, "readonly");
        const out: Record<string, number> = {};
        for (const s of existing) {
          const countReq = tx.objectStore(s).count();
          countReq.onsuccess = () => {
            out[s] = countReq.result;
          };
        }
        tx.oncomplete = () => {
          db.close();
          resolve(out);
        };
        tx.onerror = () => {
          db.close();
          resolve(out);
        };
      };
    });
  });
}

test.describe("Live Airplane-Mode Scouting PWA, EXIF Strip & 409 Conflict E2E", () => {
  test("offline queue -> reload persistence -> SeaweedFS CORS PUT -> worker EXIF strip -> 409 conflict -> Map/Satellite layer -> logout IDB wipe", async ({
    browser,
  }) => {
    test.setTimeout(240_000);
    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const email = `scout-e2e-${uniqueId}@example.org`;
    const password = "ScoutingE2EPassword2026!";
    const farmName = `Scouting E2E Farm ${uniqueId}`;

    const context = await browser.newContext();
    const page = await context.newPage();

    const pageErrors: string[] = [];
    const consoleErrors: string[] = [];
    let allowOfflineNetworkErrors = false;
    let allowExpected409 = false;
    page.on("pageerror", (err) => pageErrors.push(err.message));
    page.on("console", (msg) => {
      if (msg.type() === "error") {
        const text = msg.text();
        if (allowOfflineNetworkErrors && text.includes("net::ERR_INTERNET_DISCONNECTED")) {
          return;
        }
        if (allowExpected409 && text.includes("status of 409 (Conflict)")) {
          return;
        }
        if (text.includes("status of 401 (Unauthorized)") && text.includes("Failed to load resource")) {
          return;
        }
        consoleErrors.push(text);
      }
    });

    try {
      // 1. Register & verify a fresh user via Mailpit -> create a farm -> import a valid GeoJSON parcel
      const accessToken = await registerVerifyAndLogin(page, {
        email,
        displayName: "Field Scout E2E",
        password,
      });

      await page.getByRole("button", { name: "Create farm" }).click();
      const createDialog = page.getByRole("dialog");
      await expect(createDialog).toBeVisible();
      await createDialog.getByLabel(/Farm name/i).fill(farmName);
      await createDialog.getByRole("button", { name: "Create farm" }).click();
      await page.waitForURL(/\/app\/farms\/[0-9a-f-]{36}$/i);
      const farmId = page.url().split("/").pop() ?? "";
      expect(farmId).toMatch(/^[0-9a-f-]{36}$/i);

      await page.getByRole("button", { name: /Import GeoJSON/i }).first().click();
      const importDialog = page.getByRole("dialog");
      await expect(importDialog).toBeVisible();

      const validGeoJson = JSON.stringify({
        type: "FeatureCollection",
        features: [
          {
            type: "Feature",
            properties: { name: "Scouting North Block", parcel_code: "SCT-01" },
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
      const importPayload = (await importResp.json()) as {
        created_parcel_ids: string[];
      };
      const parcelId = importPayload.created_parcel_ids[0]!;
      await expect(importDialog).toBeHidden({ timeout: 15_000 });

      // 2. Open /app/parcels/{parcelId}/scouting -> confirm Online status & warm Service Worker cache
      await page.goto(`${WEB_URL}/app/parcels/${parcelId}/scouting`, {
        waitUntil: "networkidle",
      });
      await expect(page.getByTestId("offline-status-banner")).toBeVisible();
      await expect(page.getByText("Online · Synced")).toBeVisible();
      expect(pageErrors).toEqual([]);
      expect(consoleErrors).toEqual([]);

      // Allow Service Worker registration & route shell caching to settle before going offline
      await page.evaluate(async (routePath) => {
        if ("serviceWorker" in navigator) {
          const reg = await navigator.serviceWorker.ready;
          const target = navigator.serviceWorker.controller ?? reg.active;
          target?.postMessage({ type: "CACHE_APP_ROUTE", path: routePath });
        }
      }, `/app/parcels/${parcelId}/scouting`);
      await page.waitForTimeout(600);

      // 3. Programmatically construct a valid JPEG buffer containing real EXIF APP1 (Exif\0\0)
      const exifJpegBuffer = buildJpegWithRealExifBuffer();
      expect(exifJpegBuffer.includes(Buffer.from("Exif\0\0", "ascii"))).toBe(true);
      expect(exifJpegBuffer.includes(Buffer.from("LoamGridTestCam", "ascii"))).toBe(true);

      // 4. Switch Chromium cleanly to true airplane mode via context.setOffline(true)
      allowOfflineNetworkErrors = true;
      await context.setOffline(true);
      await expect(page.getByText("Offline · Saving to device")).toBeVisible({ timeout: 10_000 });

      await page.getByRole("button", { name: "Pest / Disease" }).click();
      await page.getByRole("button", { name: "Moderate" }).click();
      await page.getByLabel(/Observation title/i).fill("Offline rust spot check");
      const fileInput = page.locator('input[type="file"]');
      await fileInput.setInputFiles({
        name: "field_exif_gps.jpg",
        mimeType: "image/jpeg",
        buffer: exifJpegBuffer,
      });

      await page.getByRole("button", { name: "Save field note" }).click();
      await expect(page.getByText("Offline rust spot check")).toBeVisible();
      await expect(page.getByText("Pending sync")).toBeVisible();

      // Reload (or verify IndexedDB persistence) while still offline
      await page.reload({ waitUntil: "domcontentloaded" });
      await expect(page.getByText("Offline rust spot check")).toBeVisible({ timeout: 15_000 });
      await expect(page.getByText("Pending sync")).toBeVisible();
      const idbWhileOffline = await readIndexedDbCounts(page);
      expect(idbWhileOffline.pending_ops).toBe(1);
      expect(idbWhileOffline.pending_attachments).toBe(1);

      // 5. Restore network -> auto-sync -> SeaweedFS CORS PUT -> worker EXIF strip -> ready
      await context.setOffline(false);
      allowOfflineNetworkErrors = false;
      await expect(page.getByText("Online · Synced")).toBeVisible({ timeout: 25_000 });
      await expect(page.getByText("Pending sync")).toBeHidden({ timeout: 25_000 });
      await expect(page.getByText("EXIF stripped")).toBeVisible({ timeout: 90_000 });

      // Verify clean image from GET /api/v1/attachments/{id}/download has ZERO Exif\0\0 / GPS bytes
      const eventsApiResp = await fetch(`${API_URL}/api/v1/parcels/${parcelId}/field-events`, {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      expect(eventsApiResp.ok).toBe(true);
      const eventsApiBody = (await eventsApiResp.json()) as {
        data: {
          items: Array<{
            id: string;
            version: number;
            title: string;
            attachments: Array<{ id: string; status: string; exif_stripped: boolean }>;
          }>;
        };
      };
      const syncedEvent = eventsApiBody.data.items.find(
        (ev) => ev.title === "Offline rust spot check",
      );
      expect(syncedEvent).toBeDefined();
      const readyAtt = syncedEvent!.attachments[0]!;
      expect(readyAtt.status).toBe("ready");
      expect(readyAtt.exif_stripped).toBe(true);

      const dlMetaResp = await fetch(
        `${API_URL}/api/v1/attachments/${readyAtt.id}/download?variant=clean`,
        { headers: { Authorization: `Bearer ${accessToken}` } },
      );
      expect(dlMetaResp.ok).toBe(true);
      const dlMeta = (await dlMetaResp.json()) as { download_url: string };
      const cleanImgResp = await fetch(dlMeta.download_url);
      expect(cleanImgResp.ok).toBe(true);
      const cleanBytes = Buffer.from(await cleanImgResp.arrayBuffer());
      expect(cleanBytes.subarray(0, 3)).toEqual(Buffer.from([0xff, 0xd8, 0xff]));
      expect(cleanBytes.includes(Buffer.from("Exif\0\0", "ascii"))).toBe(false);
      expect(cleanBytes.includes(Buffer.from("LoamGridTestCam", "ascii"))).toBe(false);

      // 6. Trigger a real 409 sync_conflict (bump server version to 2 while UI holds v1)
      const serverPatchResp = await fetch(`${API_URL}/api/v1/field-events/${syncedEvent!.id}`, {
        method: "PATCH",
        headers: {
          Authorization: `Bearer ${accessToken}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          expected_version: 1,
          title: "Server agronomist edit v2",
        }),
      });
      expect(serverPatchResp.status).toBe(200);

      // Submit stale version-1 edit from UI
      allowExpected409 = true;
      await page.getByRole("button", { name: "Edit", exact: true }).first().click();
      const editDialog = page.getByRole("dialog");
      await expect(editDialog).toBeVisible();
      await editDialog.locator("input").first().fill("My stale field edit");
      await editDialog.getByRole("button", { name: "Save changes" }).click();

      await expect(page.getByRole("button", { name: "Review conflicts" })).toBeVisible({
        timeout: 15_000,
      });
      allowExpected409 = false;
      await page.getByRole("button", { name: "Review conflicts" }).click();
      const conflictDialog = page.getByRole("dialog");
      await expect(conflictDialog.getByText("Sync Conflict Detected")).toBeVisible();
      await expect(conflictDialog.getByText("My stale field edit")).toBeVisible();
      await expect(conflictDialog.getByText("Server agronomist edit v2")).toBeVisible();

      await conflictDialog.getByRole("button", { name: "Keep my edit" }).click();
      await expect(conflictDialog).toBeHidden({ timeout: 15_000 });
      await expect(page.getByText("My stale field edit")).toBeVisible();
      await expect(page.getByText("v3")).toBeVisible({ timeout: 15_000 });

      // 7. Open /app/farms/{farmId} -> toggle Scouting layer & switch Map | Satellite twice
      await page.goto(`${WEB_URL}/app/farms/${farmId}`, { waitUntil: "networkidle" });
      await page.getByRole("button", { name: "Layers" }).click();
      const scoutingCheckbox = page.getByLabel("Scouting");
      await expect(scoutingCheckbox).toBeVisible();
      await scoutingCheckbox.click();
      await scoutingCheckbox.click();
      await page.keyboard.press("Escape");

      await page.getByRole("button", { name: "Satellite", exact: true }).click();
      await page.getByRole("button", { name: "Map", exact: true }).click();
      await page.getByRole("button", { name: "Satellite", exact: true }).click();
      await page.getByRole("button", { name: "Map", exact: true }).click();

      // 8. Sign out -> confirm IndexedDB offline stores for that user are wiped cleanly
      const signOutBtn = page.getByRole("button", { name: "Sign out" }).filter({ visible: true });
      if (await signOutBtn.first().isVisible().catch(() => false)) {
        await signOutBtn.first().click();
      } else {
        await page.getByRole("button", { name: /Account menu/i }).first().click();
        await page.getByRole("menuitem", { name: "Sign out" }).click();
      }
      await page.waitForURL(/\/login(\?.*)?$/, { timeout: 15_000 });

      const idbAfterLogout = await readIndexedDbCounts(page);
      expect(idbAfterLogout.pending_ops ?? 0).toBe(0);
      expect(idbAfterLogout.pending_attachments ?? 0).toBe(0);
      expect(idbAfterLogout.cached_events ?? 0).toBe(0);
      expect(idbAfterLogout.sync_conflicts ?? 0).toBe(0);

      expect(pageErrors).toEqual([]);
      expect(consoleErrors).toEqual([]);
    } finally {
      await context.close();
    }
  });
});
