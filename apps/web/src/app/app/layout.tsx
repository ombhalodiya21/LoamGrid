// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { usePathname } from "next/navigation";
import { RequireAuth } from "@/components/auth/RequireAuth";
import { AppLeftRail } from "@/components/workspace/AppLeftRail";
import { AppTopBar } from "@/components/workspace/AppTopBar";
import { FarmSwitcher } from "@/components/workspace/FarmSwitcher";
import { FarmProvider } from "@/lib/workspace/farm-context";

const FARM_WORKSPACE_RE = /^\/app\/(?:farms|parcels)\/[^/]+(?:\/.*)?$/i;

export default function ProtectedAppLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const isFarmWorkspace = FARM_WORKSPACE_RE.test(pathname ?? "");

  return (
    <RequireAuth>
      <FarmProvider>
        <div
          className={
            isFarmWorkspace
              ? "flex h-dvh flex-col overflow-hidden bg-(--lg-canvas) text-(--lg-ink-primary)"
              : "flex min-h-dvh flex-col bg-(--lg-canvas) text-(--lg-ink-primary)"
          }
        >
          <AppTopBar farmSwitcherSlot={<FarmSwitcher />} />
          <div
            className={
              isFarmWorkspace
                ? "flex min-h-0 min-w-0 flex-1"
                : "flex min-h-[calc(100dvh-56px)] min-w-0 flex-1"
            }
          >
            <AppLeftRail />
            <main
              className={
                isFarmWorkspace
                  ? "flex min-h-0 min-w-0 flex-1 flex-col pb-16 lg:pb-0"
                  : "mx-auto w-full max-w-6xl min-w-0 flex-1 px-4 py-8 pb-24 sm:px-6 lg:pb-8"
              }
            >
              {children}
            </main>
          </div>
        </div>
      </FarmProvider>
    </RequireAuth>
  );
}
