// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { expect, test } from "@playwright/test";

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
  timeoutMs = 20_000,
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

test.describe("Full-stack authenticated Mailpit auth flow", () => {
  test("signup -> Mailpit verify -> single-use check -> login -> reload -> profile -> password reset -> sign out", async ({
    page,
  }) => {
    const healthResp = await fetch(`${API_URL}/api/v1/health`);
    expect(healthResp.ok).toBe(true);

    const uniqueId = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const email = `e2e-${uniqueId}@example.org`;
    const initialPassword = "E2EInitialPassword2026!";
    const updatedPassword = "E2EUpdatedPassword2026!";

    // 0. Public routes (/ and /demo) must render with ZERO 401 responses or console errors
    const publicErrors: string[] = [];
    const public401s: string[] = [];
    page.on("pageerror", (err) => publicErrors.push(err.message));
    page.on("console", (msg) => {
      if (msg.type() === "error") publicErrors.push(msg.text());
    });
    page.on("response", (resp) => {
      if (resp.status() === 401) public401s.push(resp.url());
    });

    await page.goto(`${WEB_URL}/`, { waitUntil: "networkidle" });
    await page.goto(`${WEB_URL}/demo`, { waitUntil: "networkidle" });
    expect(public401s).toEqual([]);
    expect(publicErrors).toEqual([]);

    // 1. Signup creates account and sends verification email
    await page.goto(`${WEB_URL}/signup`, { waitUntil: "networkidle" });
    await page.getByLabel(/Display name/i).filter({ visible: true }).fill("E2E Agronomist");
    await page.getByLabel(/Email address/i).filter({ visible: true }).fill(email);
    await page.getByLabel(/^Password/i).filter({ visible: true }).fill(initialPassword);
    await page.getByRole("button", { name: "Create free workspace" }).click();

    await expect(page.getByText("Check your inbox to verify your email")).toBeVisible();

    // 2. Poll Mailpit for the verification link
    const rawVerifyUrl = await pollMailpitForLink(email, "Verify your LoamGrid email", "/verify-email");
    const verifyToken = new URL(rawVerifyUrl).searchParams.get("token");
    expect(verifyToken).toBeTruthy();

    // 3. Visit /verify-email?token=... — must require explicit confirmation button click (anti-scanner)
    await page.goto(`${WEB_URL}/verify-email?token=${verifyToken}`, { waitUntil: "networkidle" });
    const verifyBtn = page.getByRole("button", { name: "Verify email address" });
    await expect(verifyBtn).toBeVisible();
    await verifyBtn.click();
    await expect(page.getByText("Email verified")).toBeVisible();

    // Revisiting and trying to reuse the same token fails cleanly
    await page.goto(`${WEB_URL}/verify-email?token=${verifyToken}`, { waitUntil: "networkidle" });
    await page.getByRole("button", { name: "Verify email address" }).click();
    await expect(page.getByText("Verification could not be completed")).toBeVisible();

    // 4. Login -> /app -> reload proves silent HttpOnly cookie refresh -> update profile units
    await page.goto(`${WEB_URL}/login`, { waitUntil: "networkidle" });
    await page.getByLabel(/Email address/i).filter({ visible: true }).fill(email);
    await page.getByLabel(/^Password/i).filter({ visible: true }).fill(initialPassword);
    await page.getByRole("button", { name: "Sign in" }).click();

    await page.waitForURL(`${WEB_URL}/app`);
    await expect(
      page.getByRole("heading", { name: "Create your first farm to start mapping parcels" }),
    ).toBeVisible();

    await page.reload({ waitUntil: "networkidle" });
    await expect(
      page.getByRole("heading", { name: "Create your first farm to start mapping parcels" }),
    ).toBeVisible();

    await page.goto(`${WEB_URL}/app/settings/profile`, { waitUntil: "networkidle" });
    await page.getByLabel("Measurement Units").filter({ visible: true }).selectOption("imperial");
    await page.getByLabel("Currency Code").filter({ visible: true }).selectOption("INR");
    await page.getByRole("button", { name: "Save preferences" }).click();
    await expect(page.getByText("Profile preferences updated")).toBeVisible();

    await page.reload({ waitUntil: "networkidle" });
    await expect(page.getByLabel("Measurement Units").filter({ visible: true })).toHaveValue("imperial");
    await expect(page.getByLabel("Currency Code").filter({ visible: true })).toHaveValue("INR");

    // Sign out cleanly before forgot-password flow
    await page.getByRole("button", { name: "Sign out" }).first().click();
    await page.waitForURL(/\/login(?:\?|$)/);

    // 5. Forgot password -> Mailpit reset token -> reset password -> login with new password -> sign out
    await page.goto(`${WEB_URL}/forgot-password`, { waitUntil: "networkidle" });
    await page.getByLabel(/Email address/i).filter({ visible: true }).fill(email);
    await page.getByRole("button", { name: "Send password reset link" }).click();
    await expect(page.getByText(/password reset link has been sent/i)).toBeVisible();

    const rawResetUrl = await pollMailpitForLink(
      email,
      "Reset your LoamGrid password",
      "/reset-password",
    );
    const resetToken = new URL(rawResetUrl).searchParams.get("token");
    expect(resetToken).toBeTruthy();

    await page.goto(`${WEB_URL}/reset-password?token=${resetToken}`, { waitUntil: "networkidle" });
    await page.getByLabel(/^New password/i).filter({ visible: true }).fill(updatedPassword);
    await page.getByLabel(/^Confirm new password/i).filter({ visible: true }).fill(updatedPassword);
    await page.getByRole("button", { name: "Update password" }).click();
    await expect(page.getByText("Password updated")).toBeVisible();

    await page.goto(`${WEB_URL}/login`, { waitUntil: "networkidle" });
    await page.getByLabel(/Email address/i).filter({ visible: true }).fill(email);
    await page.getByLabel(/^Password/i).filter({ visible: true }).fill(updatedPassword);
    await page.getByRole("button", { name: "Sign in" }).click();

    await page.waitForURL(`${WEB_URL}/app`);
    await expect(
      page.getByRole("heading", { name: "Create your first farm to start mapping parcels" }),
    ).toBeVisible();

    await page.getByRole("button", { name: "Sign out" }).first().click();
    await page.waitForURL(/\/login(?:\?|$)/);
  });
});
