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
  Subject?: string;
  Text?: string;
  HTML?: string;
}

async function pollMailpitMessage(
  recipientEmail: string,
  subjectFragment: string,
  timeoutMs = 25_000,
): Promise<{ summary: MailpitSummary; detail: MailpitMessageResponse }> {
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
          return { summary: match, detail };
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
): Promise<void> {
  await page.goto(`${WEB_URL}/signup`, { waitUntil: "networkidle" });
  await page.getByLabel(/Display name/i).filter({ visible: true }).fill(displayName);
  await page.getByLabel(/Email address/i).filter({ visible: true }).fill(email);
  await page.getByLabel(/^Password/i).filter({ visible: true }).fill(password);
  await page.getByRole("button", { name: "Create free workspace" }).click();
  await expect(page.getByText("Check your inbox to verify your email")).toBeVisible();

  const { detail } = await pollMailpitMessage(email, "Verify your LoamGrid email");
  const body = detail.Text ?? detail.HTML ?? "";
  const urlMatch = body.match(/https?:\/\/[^\s"']+\/verify-email\?token=[A-Za-z0-9_-]+/);
  expect(urlMatch).toBeTruthy();
  const verifyToken = new URL(urlMatch![0]).searchParams.get("token");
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

function isoDateDaysOffset(offsetDays: number): string {
  const dt = new Date(Date.now() + offsetDays * 86_400_000);
  return dt.toISOString().slice(0, 10);
}

test.describe("Live Advisories, Field Tasks & Mailpit HTML-Escaped Digest E2E flow", () => {
  test("Synthetic exclusion + PHI & Low-Stock advisories -> Inspect Evidence -> Create & Complete Task -> Overview Summary -> Mailpit Digest", async ({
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
    const email = `adv-e2e-${uniqueId}@example.org`;
    const password = "AdvE2EPassword2026!";
    const displayName = "Verad Agronomist";
    const farmName = "Verad Test Farm & <Safe>";
    const todayIso = isoDateDaysOffset(0);
    const dueIso = isoDateDaysOffset(2);

    // 1. Register & verify fresh user via Mailpit -> create Asia/Kolkata farm -> import GeoJSON parcel
    await registerVerifyAndLogin(page, {
      email,
      displayName,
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

    await page.getByRole("button", { name: /Import GeoJSON/i }).first().click();
    const importDialog = page.getByRole("dialog");
    await expect(importDialog).toBeVisible();

    const validGeoJson = JSON.stringify({
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          properties: { name: "Verad South Block", parcel_code: "VR-01" },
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

    // 2A. Create Virtual Sensor Node & run drought SYNTHETIC simulation (<15% synthetic moisture)
    await page.getByText("Verad South Block").filter({ visible: true }).first().click();
    await page.getByRole("tab", { name: "Sensors & IoT" }).filter({ visible: true }).first().click();
    await page.getByRole("button", { name: "Add device" }).filter({ visible: true }).first().click();
    const addDeviceDialog = page.getByRole("dialog");
    await expect(addDeviceDialog).toBeVisible();
    await addDeviceDialog.getByRole("button", { name: /Virtual Simulator Node/i }).click();
    await addDeviceDialog.getByLabel(/Device code/i).fill("VSIM-ADV-01");
    await addDeviceDialog.getByLabel(/Device name/i).fill("Virtual Drought Node");
    await addDeviceDialog.getByRole("button", { name: "Register device" }).click();
    await expect(addDeviceDialog).toBeHidden({ timeout: 15_000 });

    await page.getByRole("button", { name: "Drought stress" }).filter({ visible: true }).first().click();
    await page.getByRole("button", { name: "Run scenario" }).filter({ visible: true }).first().click();
    await expect(
      page.getByLabel("Parcel sensor telemetry time-series chart").filter({ visible: true }).first(),
    ).toBeVisible({ timeout: 15_000 });

    // 2B. Log Azoxystrobin (PHI = 14d) spray & deplete lot to 10% remaining (10 / 100 L)
    await page.goto(`${WEB_URL}/app/operations`, { waitUntil: "networkidle" });
    await page.getByRole("tab", { name: "Input Catalog" }).click();
    await page.getByRole("button", { name: "Add input" }).click();
    let dlg = page.getByRole("dialog");
    await dlg.getByLabel(/Product or input name/i).fill("Azoxystrobin");
    await dlg.getByLabel(/Category/i).selectOption("crop_protection");
    await dlg.getByLabel(/Canonical unit/i).selectOption("l");
    await dlg.getByLabel(/PHI \(days\)/i).fill("14");
    await dlg.getByLabel(/REI \(hours\)/i).fill("12");
    await dlg.getByRole("button", { name: "Save input" }).click();
    await expect(dlg).toBeHidden({ timeout: 15_000 });

    await page.getByRole("tab", { name: "Inventory Lots" }).click();
    await page.getByRole("button", { name: "Receive stock lot" }).click();
    dlg = page.getByRole("dialog");
    await dlg.getByLabel(/Catalog input/i).selectOption({ label: "Azoxystrobin (L)" });
    await dlg.getByLabel(/Batch \/ lot code/i).fill("AZO-E2E-01");
    await dlg.getByLabel(/Initial quantity/i).fill("100");
    await dlg.getByLabel(/Purchase date/i).fill(todayIso);
    await dlg.getByRole("button", { name: "Receive lot" }).click();
    await expect(dlg).toBeHidden({ timeout: 15_000 });

    await page.getByRole("tab", { name: "Application Journal" }).click();
    await page.getByRole("button", { name: "Log application" }).click();
    dlg = page.getByRole("dialog");
    await dlg.getByLabel(/Operation type/i).selectOption("spraying");
    await dlg.getByLabel(/Draw from inventory lot/i).selectOption({
      label: "AZO-E2E-01 · Azoxystrobin (100.00 L)",
    });
    await dlg.getByLabel(/Total quantity/i).fill("90");
    await dlg.getByLabel(/Applied timestamp/i).fill(`${todayIso}T08:00`);
    await dlg.getByRole("button", { name: "Log application" }).filter({ visible: true }).click();
    await expect(dlg).toBeHidden({ timeout: 15_000 });

    // 3. Open /app/advisories -> click Evaluate rules now
    await page.goto(`${WEB_URL}/app/advisories`, { waitUntil: "networkidle" });
    await page.getByRole("button", { name: "Evaluate rules now" }).click();

    const phiCard = page.getByTestId("advisory-card-phi_active_guard").first();
    const invCard = page.getByTestId("advisory-card-inventory_stock_alert").first();
    await expect(phiCard).toBeVisible({ timeout: 15_000 });
    await expect(invCard).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId("advisory-card-observed_moisture_low")).toHaveCount(0);

    // 4. Expand Inspect Evidence & Thresholds on PHI advisory
    await phiCard.getByRole("button", { name: /Inspect Evidence & Thresholds/i }).click();
    await expect(phiCard.getByText("earliest_safe_harvest_date").first()).toBeVisible();
    await expect(
      phiCard.getByText(/Always verify the physical product label and local regulations before harvest/i),
    ).toBeVisible();

    // 5. Create task -> assign to active farm member with due date -> mark done on Field Tasks tab
    await phiCard.getByRole("button", { name: "Create task" }).click();
    await expect(phiCard.getByText(/1 linked task/i)).toBeVisible({ timeout: 15_000 });

    await page.getByRole("tab", { name: /Field Tasks/i }).click();
    const taskCard = page
      .locator('[data-testid^="field-task-"]')
      .filter({ hasText: "Active pre-harvest interval (PHI)" })
      .first();
    await expect(taskCard).toBeVisible({ timeout: 15_000 });
    await expect(taskCard.getByText(/From advisory:/i)).toBeVisible();

    await taskCard.getByRole("button", { name: "Edit" }).click();
    const editTaskDialog = page.getByRole("dialog");
    await expect(editTaskDialog).toBeVisible();
    await editTaskDialog.getByLabel(/Due date/i).fill(dueIso);
    await editTaskDialog
      .getByLabel(/Assign to farm member/i)
      .selectOption({ label: `${displayName} (admin)` });
    await editTaskDialog.getByRole("button", { name: "Save task" }).click();
    await expect(editTaskDialog).toBeHidden({ timeout: 15_000 });
    await expect(taskCard.getByText(`Assigned to: ${displayName}`)).toBeVisible();

    await taskCard.getByRole("button", { name: "Mark done" }).click();
    await expect(taskCard.getByText("Done")).toBeVisible({ timeout: 15_000 });

    // 6. Visit /app Overview -> confirm FarmActionInboxSummary renders live open counts
    await page.goto(`${WEB_URL}/app`, { waitUntil: "networkidle" });
    const summaryCard = page.getByTestId("farm-action-inbox-summary");
    await expect(summaryCard).toBeVisible({ timeout: 15_000 });
    await expect(summaryCard.getByText("What to inspect next")).toBeVisible();
    await expect(summaryCard.getByText(/Inventory lot alert/i)).toBeVisible();

    // 7. Visit /app/settings/profile -> configure Daily at 07:00 -> Save -> Send test digest
    await page.goto(`${WEB_URL}/app/settings/profile`, { waitUntil: "networkidle" });
    const digestCard = page.getByTestId("digest-preferences-card");
    await expect(digestCard).toBeVisible({ timeout: 15_000 });
    await digestCard.getByLabel(/Delivery cadence/i).selectOption("daily");
    await digestCard.getByLabel(/Local delivery hour/i).selectOption("7");
    await digestCard.getByRole("button", { name: "Save digest preferences" }).click();
    await expect(digestCard.getByText("Digest preferences saved")).toBeVisible({ timeout: 15_000 });

    await digestCard.getByRole("button", { name: "Send test digest" }).click();
    await expect(digestCard.getByText("Test digest dispatched")).toBeVisible({ timeout: 15_000 });

    // 8. Query Mailpit API -> verify escaped farm name, [MEASURED] epistemic tag, zero raw <Safe>, zero emojis
    const { summary, detail } = await pollMailpitMessage(email, "[TEST DIGEST]");
    expect(summary.Subject).toContain(farmName);
    const textBody = detail.Text ?? "";
    const htmlBody = detail.HTML ?? "";
    expect(textBody.length).toBeGreaterThan(20);
    expect(htmlBody.length).toBeGreaterThan(100);
    expect(textBody).toContain("[MEASURED]");
    expect(htmlBody).toContain("[MEASURED]");
    expect(htmlBody).toContain("Verad Test Farm &amp; &lt;Safe&gt;");
    expect(htmlBody).not.toContain("<Safe>");
    expect(htmlBody).not.toMatch(/\p{Extended_Pictographic}/u);

    expect(pageErrors, "uncaught page errors").toEqual([]);
    expect(consoleErrors, "console.error calls").toEqual([]);
  });
});
