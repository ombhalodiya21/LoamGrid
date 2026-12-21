// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { BookOpen, ChevronDown, LogOut, Settings, User, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import { useAuth } from "@/lib/auth/auth-context";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { useMethodology } from "@/components/methodology/MethodologyDrawer";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";

export interface AppTopBarProps {
  /** Reserved slot for Phase 5 Farm Switcher dropdown. */
  farmSwitcherSlot?: React.ReactNode;
}

export function AppTopBar({ farmSwitcherSlot }: AppTopBarProps) {
  const t = useTranslations("workspace");
  const tc = useTranslations("common");
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const { openMethodology } = useMethodology();
  const [signingOut, setSigningOut] = React.useState(false);
  const [menuOpen, setMenuOpen] = React.useState(false);

  async function handleSignOut() {
    setSigningOut(true);
    setMenuOpen(false);
    await logout();
    router.replace("/login");
  }

  return (
    <header className="sticky top-0 z-[var(--lg-z-sticky)] border-b border-[var(--lg-border)] bg-[var(--lg-surface)]">
      <div className="mx-auto flex min-h-14 max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-2 sm:px-6">
        <div className="flex min-w-0 flex-wrap items-center gap-4 sm:gap-6">
          <Link
            href="/app"
            className="rounded-[8px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
          >
            <LoamGridWordmark markSize={28} />
          </Link>

          {farmSwitcherSlot ? (
            <div className="min-w-0">{farmSwitcherSlot}</div>
          ) : null}

          <nav aria-label={t("navAriaLabel")} className="flex flex-wrap items-center gap-1.5 text-xs">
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
              href="/app/settings/members"
              className={cn(
                "inline-flex items-center gap-1.5 rounded-[8px] px-3 py-1.5 font-medium transition-colors duration-150",
                pathname === "/app/settings/members"
                  ? "bg-(--lg-pine-soft) text-(--lg-pine)"
                  : "text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)",
              )}
            >
              <Users className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              {t("navMembers")}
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
          <Button variant="secondary" size="sm" onClick={() => openMethodology()}>
            <BookOpen className="h-3.5 w-3.5 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
            {tc("methodology")}
            <kbd className="tabular-data rounded border border-[var(--lg-border)] bg-[var(--lg-surface-muted)] px-1 py-0.5 text-[10px] text-[var(--lg-ink-muted)]">
              {tc("shortcutM")}
            </kbd>
          </Button>

          {user ? (
            <Popover open={menuOpen} onOpenChange={setMenuOpen}>
              <PopoverTrigger asChild>
                <Button
                  variant="secondary"
                  size="sm"
                  aria-label={t("userMenuAriaLabel")}
                  className="max-w-[200px]"
                >
                  <User className="h-3.5 w-3.5 shrink-0 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
                  <span className="truncate">{user.display_name}</span>
                  <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[var(--lg-ink-muted)]" strokeWidth={1.75} aria-hidden="true" />
                </Button>
              </PopoverTrigger>
              <PopoverContent align="end" className="w-64 p-3">
                <div className="space-y-2.5">
                  <div className="border-b border-[var(--lg-border)] pb-2">
                    <div className="truncate text-xs font-semibold text-[var(--lg-ink-primary)]">
                      {user.display_name}
                    </div>
                    <div className="tabular-data truncate text-[11px] text-[var(--lg-ink-muted)]">
                      {user.email}
                    </div>
                  </div>
                  <Link
                    href="/app/settings/profile"
                    onClick={() => setMenuOpen(false)}
                    className="flex items-center gap-2 rounded-[8px] px-2.5 py-1.5 text-xs font-medium text-[var(--lg-ink-primary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)]"
                  >
                    <Settings className="h-3.5 w-3.5 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
                    {t("navProfile")}
                  </Link>
                  <button
                    type="button"
                    onClick={() => void handleSignOut()}
                    disabled={signingOut}
                    className="flex w-full items-center gap-2 rounded-[8px] px-2.5 py-1.5 text-left text-xs font-medium text-[var(--lg-destructive)] transition-colors duration-150 hover:bg-[var(--lg-badge-inspect-bg)] disabled:opacity-55"
                  >
                    <LogOut className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                    {signingOut ? t("signingOut") : t("signOut")}
                  </button>
                </div>
              </PopoverContent>
            </Popover>
          ) : null}

          <Button
            variant="ghost"
            size="sm"
            onClick={() => void handleSignOut()}
            disabled={signingOut}
          >
            <LogOut className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            {signingOut ? t("signingOut") : t("signOut")}
          </Button>
        </div>
      </div>
    </header>
  );
}
