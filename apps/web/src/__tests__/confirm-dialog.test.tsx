// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";
import enMessages from "../../messages/en.json";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";

function renderWithIntl(ui: React.ReactNode) {
  return render(
    <NextIntlClientProvider locale="en" messages={enMessages}>
      {ui}
    </NextIntlClientProvider>,
  );
}

describe("ConfirmDialog accessible confirmation primitive", () => {
  it("renders title, description, cancel and confirm buttons and triggers callbacks", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    const onOpenChange = vi.fn();

    renderWithIntl(
      <ConfirmDialog
        open
        onOpenChange={onOpenChange}
        variant="destructive"
        title="Archive parcel boundary?"
        description="This hides the parcel from active views."
        confirmLabel="Archive parcel"
        cancelLabel="Keep parcel"
        onConfirm={onConfirm}
      />,
    );

    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent("Archive parcel boundary?");
    expect(dialog).toHaveTextContent("This hides the parcel from active views.");

    await user.click(screen.getByRole("button", { name: "Archive parcel" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: "Keep parcel" }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("disables actions and ignores close requests while loading", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    const onOpenChange = vi.fn();

    renderWithIntl(
      <ConfirmDialog
        open
        loading
        onOpenChange={onOpenChange}
        title="Confirm action"
        confirmLabel="Confirm"
        onConfirm={onConfirm}
      />,
    );

    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Loading" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Close" })).toBeDisabled();

    await user.keyboard("{Escape}");
    expect(onOpenChange).not.toHaveBeenCalled();
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
