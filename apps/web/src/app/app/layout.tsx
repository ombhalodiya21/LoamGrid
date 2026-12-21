// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { RequireAuth } from "@/components/auth/RequireAuth";
import { AppTopBar } from "@/components/workspace/AppTopBar";
import { FarmSwitcher } from "@/components/workspace/FarmSwitcher";
import { FarmProvider } from "@/lib/workspace/farm-context";

export default function ProtectedAppLayout({ children }: { children: React.ReactNode }) {
  return (
    <RequireAuth>
      <FarmProvider>
        <div className="min-h-screen bg-(--lg-canvas) text-(--lg-ink-primary)">
          <AppTopBar farmSwitcherSlot={<FarmSwitcher />} />
          <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">{children}</main>
        </div>
      </FarmProvider>
    </RequireAuth>
  );
}
