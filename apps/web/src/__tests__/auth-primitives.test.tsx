// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";
import { PasswordInput } from "@/components/ui/password-input";

const mockNotFound = vi.fn(() => {
  throw new Error("NEXT_NOT_FOUND");
});

vi.mock("next/navigation", () => ({
  notFound: () => mockNotFound(),
}));

function renderWithIntl(ui: React.ReactNode) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      {ui}
    </NextIntlClientProvider>,
  );
}

describe("Pre-Phase-4 auth form primitives, InlineAlert & design-system gate", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    mockNotFound.mockClear();
  });

  it("connects FormField label, helper text, aria-invalid, and role=alert error via aria-describedby", () => {
    renderWithIntl(
      <FormField
        label="Email address"
        required
        hint="Use your farm operator email."
        error="Enter a valid email address."
      >
        <Input type="email" />
      </FormField>,
    );

    const input = screen.getByLabelText(/Email address/i);
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAttribute("aria-required", "true");

    const describedBy = input.getAttribute("aria-describedby");
    expect(describedBy).toBeTruthy();

    const hintEl = screen.getByText("Use your farm operator email.");
    const errorEl = screen.getByRole("alert");
    expect(errorEl).toHaveTextContent("Enter a valid email address.");
    expect(describedBy).toContain(hintEl.id);
    expect(describedBy).toContain(errorEl.id);
  });

  it("toggles PasswordInput visibility with accessible labels and aria-pressed", async () => {
    const user = userEvent.setup();
    renderWithIntl(
      <FormField label="Password" required>
        <PasswordInput defaultValue="correcthorsebattery" />
      </FormField>,
    );

    const input = screen.getByLabelText(/^Password/i, { selector: "input" });
    expect(input).toHaveAttribute("type", "password");

    const showButton = screen.getByRole("button", { name: "Show password" });
    expect(showButton).toHaveAttribute("aria-pressed", "false");

    await user.click(showButton);
    expect(input).toHaveAttribute("type", "text");

    const hideButton = screen.getByRole("button", { name: "Hide password" });
    expect(hideButton).toHaveAttribute("aria-pressed", "true");
  });

  it("renders InlineAlert variants with accessible role=alert and role=status", () => {
    renderWithIntl(
      <div>
        <InlineAlert variant="error" title="Invalid credentials">
          Email or password was not recognized.
        </InlineAlert>
        <InlineAlert variant="warning" title="Verification link expired">
          Request a new link.
        </InlineAlert>
        <InlineAlert variant="success" title="Email verified">
          Account activated.
        </InlineAlert>
        <InlineAlert variant="info" title="Demo mode">
          Read-only workspace.
        </InlineAlert>
      </div>,
    );

    const alerts = screen.getAllByRole("alert");
    expect(alerts).toHaveLength(2);
    expect(alerts[0]).toHaveTextContent("Invalid credentials");
    expect(alerts[1]).toHaveTextContent("Verification link expired");

    const statuses = screen.getAllByRole("status");
    expect(statuses).toHaveLength(2);
    expect(statuses[0]).toHaveTextContent("Email verified");
    expect(statuses[1]).toHaveTextContent("Demo mode");
  });

  it("gates /design-system in production unless ENABLE_DESIGN_SYSTEM=true", async () => {
    const { default: DesignSystemPage, metadata } = await import(
      "@/app/design-system/page"
    );

    expect(metadata.robots).toEqual({ index: false, follow: false });

    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("ENABLE_DESIGN_SYSTEM", "");
    expect(() => DesignSystemPage()).toThrow("NEXT_NOT_FOUND");
    expect(mockNotFound).toHaveBeenCalledTimes(1);

    vi.stubEnv("ENABLE_DESIGN_SYSTEM", "true");
    expect(() => DesignSystemPage()).not.toThrow();
  });
});
