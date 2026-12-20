// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { BookOpen, LogOut, Settings } from "lucide-react";
import { useTranslations } from "next-intl";
import { useAuth } from "@/lib/auth/auth-context";
import { RequireAuth } from "@/components/auth/RequireAuth";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { useMethodology } from "@/components/methodology/MethodologyDrawer";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

function WorkspaceShell({ children }: { children: React.ReactNode }) {
  const t = useTranslations("workspace");
  const tc = useTranslations("common");
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const { openMethodology } = useMethodology();
  const [signingOut, setSigningOut] = React.useState(false);

  async function handleSignOut() {
    setSigningOut(true);
    await logout();
    router.replace("/login");
  }

  return (
    <div className="min-h-screen bg-[var(--lg-canvas)] text-[var(--lg-ink-primary)]">
      <header className="sticky top-0 z-[var(--lg-z-sticky)] border-b border-[var(--lg-border)] bg-[var(--lg-surface)]">
        <div className="mx-auto flex min-h-14 max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-2 sm:px-6">
          <div className="flex min-w-0 items-center gap-6">
            <Link
              href="/app"
              className="rounded-[8px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
            >
              <LoamGridWordmark markSize={28} />
            </Link>

            <nav aria-label="Workspace" className="flex flex-wrap items-center gap-1.5 text-xs">
              <Link
                href="/app"
                className={cn(
                  "rounded-[8px] px-3 py-1.5 font-medium transition-colors duration-150",
                  pathname === "/app"
                    ? "bg-[var(--lg-pine-soft)] text-[var(--lg-pine)]"
                    : "text-[var(--lg-ink-secondary)] hover:bg-[var(--lg-surface-muted)] hover:text-[var(--lg-ink-primary)]",
                )}
              >
                {t("navWorkspace")}
              </Link>
              <Link
                href="/demo"
                className="rounded-[8px] px-3 py-1.5 font-medium text-[var(--lg-ink-secondary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] hover:text-[var(--lg-ink-primary)]"
              >
                {t("navPublicDemo")}
              </Link>
              <Link
                href="/app/settings/profile"
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-[8px] px-3 py-1.5 font-medium transition-colors duration-150",
                  pathname === "/app/settings/profile"
                    ? "bg-[var(--lg-pine-soft)] text-[var(--lg-pine)]"
                    : "text-[var(--lg-ink-secondary)] hover:bg-[var(--lg-surface-muted)] hover:text-[var(--lg-ink-primary)]",
                )}
              >
                <Settings className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                {t("navProfile")}
              </Link>
            </nav>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {user ? (
              <span className="hidden rounded-full border border-[var(--lg-border)] bg-[var(--lg-canvas)] px-2.5 py-1 text-xs font-medium text-[var(--lg-ink-secondary)] sm:inline-flex">
                {user.display_name}
              </span>
            ) : null}

            <Button variant="secondary" size="sm" onClick={() => openMethodology()}>
              <BookOpen className="h-3.5 w-3.5 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
              {tc("methodology")}
              <kbd className="tabular-data rounded border border-[var(--lg-border)] bg-[var(--lg-surface-muted)] px-1 py-0.5 text-[10px] text-[var(--lg-ink-muted)]">
                {tc("shortcutM")}
              </kbd>
            </Button>

            <Button
              variant="ghost"
              size="sm"
              onClick={() => void handleSignOut()}
              disabled={signingOut}
            >
              <LogOut className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              {t("signOut")}
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">{children}</main>
    </div>
  );
}

export default function ProtectedAppLayout({ children }: { children: React.ReactNode }) {
  return (
    <RequireAuth>
      <WorkspaceShell>{children}</WorkspaceShell>
    </RequireAuth>
  );
}
