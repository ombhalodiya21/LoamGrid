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

test.describe("Full-stack multi-user cooperative farm & invite E2E flow", () => {
  test("User A creates farm -> invites User B -> User B accepts -> ownership transfer -> User A leaves", async ({
    browser,
  }) => {
    test.setTimeout(60_000);
    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const emailA = `owner-${uniqueId}@example.org`;
    const emailB = `agro-${uniqueId}@example.org`;
    const password = "CoopE2EPassword2026!";
    const farmName = `Coop Bench ${uniqueId}`;

    const contextA = await browser.newContext();
    const contextB = await browser.newContext();
    const pageA = await contextA.newPage();
    const pageB = await contextB.newPage();

    try {
      // 1. Register & verify User A -> create a farm -> open /app/settings/members
      await registerVerifyAndLogin(pageA, {
        email: emailA,
        displayName: "Owner Alice",
        password,
      });

      await pageA.getByRole("button", { name: "Create farm" }).click();
      const dialog = pageA.getByRole("dialog");
      await expect(dialog).toBeVisible();
      await dialog.getByLabel(/Farm name/i).fill(farmName);
      await dialog.getByRole("button", { name: "Create farm" }).click();

      await pageA.waitForURL(/\/app\/farms\/[0-9a-f-]{36}$/i);
      const farmId = pageA.url().split("/").pop() ?? "";
      expect(farmId).toMatch(/^[0-9a-f-]{36}$/i);

      await pageA.goto(`${WEB_URL}/app/settings/members?farmId=${farmId}`, {
        waitUntil: "networkidle",
      });

      // 2. Invite User B as agronomist -> read real invite link from Mailpit API
      await pageA.getByLabel(/Collaborator email/i).fill(emailB);
      await pageA.getByLabel(/Assigned role/i).selectOption("agronomist");
      await pageA.getByRole("button", { name: "Send invitation" }).click();
      await expect(pageA.getByText(`Invitation sent to ${emailB}`)).toBeVisible();

      const inviteUrl = await pollMailpitForLink(
        emailB,
        "Invitation to join",
        "/invitations/accept",
      );
      const inviteToken = new URL(inviteUrl).searchParams.get("token");
      expect(inviteToken).toBeTruthy();

      // 3. Register & verify User B -> open /invitations/accept?token=... -> accept invitation
      await registerVerifyAndLogin(pageB, {
        email: emailB,
        displayName: "Agronomist Bob",
        password,
      });

      await pageB.goto(`${WEB_URL}/invitations/accept?token=${inviteToken}`, {
        waitUntil: "networkidle",
      });
      await expect(pageB.getByText(farmName)).toBeVisible();
      await pageB.getByRole("button", { name: "Accept invitation" }).click();

      // 4. Confirm User B lands on /app/farms/[farmId] with agronomist role and no admin controls
      await pageB.waitForURL(`${WEB_URL}/app/farms/${farmId}`);
      await expect(pageB.getByRole("heading", { name: farmName })).toBeVisible();
      await expect(
        pageB.getByRole("main").getByText("Agronomist", { exact: true }),
      ).toBeVisible();
      await expect(pageB.getByRole("link", { name: "Members & Invitations" })).toHaveCount(0);

      await pageB.goto(`${WEB_URL}/app/settings/members?farmId=${farmId}`, {
        waitUntil: "networkidle",
      });
      await expect(pageB.getByText("Invite Collaborator")).toHaveCount(0);
      await expect(pageB.getByRole("button", { name: "Archive farm" })).toHaveCount(0);

      // 5. User A transfers ownership to User B via ConfirmDialog -> User A leaves cleanly
      await pageA.reload({ waitUntil: "networkidle" });
      await expect(pageA.getByText("Agronomist Bob")).toBeVisible();
      await pageA.getByRole("button", { name: "Transfer ownership" }).click();

      const transferDialog = pageA.getByRole("dialog");
      await expect(transferDialog).toBeVisible();
      await transferDialog.getByRole("button", { name: "Transfer ownership" }).click();
      await expect(transferDialog).toBeHidden();

      await pageA.getByRole("button", { name: "Leave farm" }).click();
      const leaveDialog = pageA.getByRole("dialog");
      await expect(leaveDialog).toBeVisible();
      await leaveDialog.getByRole("button", { name: "Leave farm" }).click();

      await pageA.waitForURL(`${WEB_URL}/app`);
    } finally {
      await contextA.close();
      await contextB.close();
    }
  });
});
