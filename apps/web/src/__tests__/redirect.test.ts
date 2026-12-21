// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { describe, expect, it } from "vitest";
import { sanitizeNextPath } from "@/lib/auth/redirect";

describe("sanitizeNextPath open-redirect & invitation allowlist", () => {
  it("permits /invitations/accept with safe query tokens alongside /app and /demo", () => {
    expect(sanitizeNextPath("/invitations/accept?token=abc123")).toBe(
      "/invitations/accept?token=abc123",
    );
    expect(sanitizeNextPath("/invitations/accept")).toBe("/invitations/accept");
    expect(sanitizeNextPath("/app")).toBe("/app");
    expect(sanitizeNextPath("/app/farms/1234")).toBe("/app/farms/1234");
    expect(sanitizeNextPath("/demo?parcel=north")).toBe("/demo?parcel=north");
  });

  it("blocks scheme-relative, backslash, traversal, and external URLs", () => {
    expect(sanitizeNextPath("//evil.com")).toBe("/app");
    expect(sanitizeNextPath("//evil.com/invitations/accept?token=abc123")).toBe("/app");
    expect(sanitizeNextPath("/invitations/accept\\evil")).toBe("/app");
    expect(sanitizeNextPath("/invitations/accept/../evil")).toBe("/app");
    expect(sanitizeNextPath("/invitations/accept/extra")).toBe("/app");
    expect(sanitizeNextPath("https://evil.com/invitations/accept")).toBe("/app");
    expect(sanitizeNextPath("javascript:alert(1)")).toBe("/app");
  });
});
