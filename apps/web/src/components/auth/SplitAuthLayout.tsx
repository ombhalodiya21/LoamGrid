// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, Compass, ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";

export interface SplitAuthLayoutProps {
  title: string;
  subtitle: string;
  children: React.ReactNode;
}

export function SplitAuthLayout({ title, subtitle, children }: SplitAuthLayoutProps) {
  const t = useTranslations("auth");

  return (
    <main className="min-h-screen bg-[var(--lg-canvas)] lg:grid lg:grid-cols-12">
      {/* Left Form Column */}
      <section className="flex min-w-0 flex-col justify-between bg-[var(--lg-surface)] px-4 py-6 sm:px-8 lg:col-span-7 lg:px-12 lg:py-10">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <Link
            href="/"
            className="rounded-[8px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
          >
            <LoamGridWordmark markSize={28} />
          </Link>
          <Link
            href="/demo"
            className="inline-flex h-8 items-center gap-1.5 rounded-[8px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-3 text-xs font-medium text-[var(--lg-ink-primary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)] lg:hidden"
          >
            <Compass className="h-3.5 w-3.5 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
            {t("exploreDemoCompact")}
          </Link>
        </header>

        <div className="mx-auto my-8 w-full max-w-md space-y-6">
          <div className="space-y-2">
            <h1 className="font-[family-name:var(--font-display)] text-2xl font-semibold tracking-[-0.02em] text-[var(--lg-ink-primary)]">
              {title}
            </h1>
            <p className="text-sm leading-relaxed text-[var(--lg-ink-secondary)]">
              {subtitle}
            </p>
          </div>
          {children}
        </div>

        <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--lg-border)] pt-4 text-xs text-[var(--lg-ink-muted)]">
          <span>{t("footerBoundary")}</span>
          <Link
            href="/status"
            className="font-medium text-[var(--lg-ink-secondary)] underline decoration-[var(--lg-border-strong)] underline-offset-4 hover:text-[var(--lg-ink-primary)]"
          >
            {t("systemStatusLink")}
          </Link>
        </footer>
      </section>

      {/* Right Calm Daylight Context Column */}
      <aside className="hidden min-w-0 flex-col justify-between border-l border-[var(--lg-border)] bg-[var(--lg-pine-soft)]/55 px-10 py-10 lg:col-span-5 lg:flex">
        <div className="space-y-6">
          <div className="inline-flex items-center gap-2 rounded-full border border-[var(--lg-border)] bg-[var(--lg-surface)] px-3 py-1 text-xs font-medium text-[var(--lg-pine)]">
            <ShieldCheck className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            {t("asideTag")}
          </div>

          <div className="space-y-3">
            <h2 className="font-[family-name:var(--font-display)] text-xl font-semibold tracking-[-0.02em] text-[var(--lg-ink-primary)]">
              {t("asideHeading")}
            </h2>
            <p className="text-sm leading-relaxed text-[var(--lg-ink-secondary)]">
              {t("asideDescription")}
            </p>
          </div>

          <div className="space-y-3 rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)] p-4">
            <div className="flex flex-wrap items-center gap-2">
              <EpistemicBadge badge="ESTIMATED" />
              <EpistemicBadge badge="MEASURED" />
              <EpistemicBadge badge="INSUFFICIENT_INPUTS" />
            </div>
            <ul className="space-y-2 text-xs leading-relaxed text-[var(--lg-ink-secondary)]">
              <li>{t("asidePoint1")}</li>
              <li>{t("asidePoint2")}</li>
              <li>{t("asidePoint3")}</li>
            </ul>
          </div>
        </div>

        <div className="rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)] p-5">
          <div className="text-sm font-semibold text-[var(--lg-ink-primary)]">
            {t("asideDemoTitle")}
          </div>
          <p className="mt-1 text-xs leading-relaxed text-[var(--lg-ink-secondary)]">
            {t("asideDemoBody")}
          </p>
          <Link
            href="/demo"
            className="mt-4 inline-flex h-9 items-center gap-2 rounded-[8px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-3.5 text-xs font-medium text-[var(--lg-ink-primary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
          >
            <Compass className="h-3.5 w-3.5 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
            {t("asideDemoCta")}
            <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          </Link>
        </div>
      </aside>
    </main>
  );
}
