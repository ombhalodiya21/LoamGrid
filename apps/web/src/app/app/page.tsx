// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import Link from "next/link";
import { Compass, Settings, ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { useAuth } from "@/lib/auth/auth-context";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";

export default function WorkspaceHomePage() {
  const t = useTranslations("workspace");
  const { user } = useAuth();

  return (
    <div className="space-y-6">
      <div className="space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="font-[family-name:var(--font-display)] text-2xl font-semibold tracking-[-0.02em] text-[var(--lg-ink-primary)]">
            {t("welcomeHeading")}
          </h1>
          <Badge variant="pine">
            <ShieldCheck className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            {user?.email_verified_at ? "Verified" : "Pending"}
          </Badge>
        </div>
        <p className="text-sm text-[var(--lg-ink-secondary)]">
          {t("welcomeSubheading", { name: user?.display_name ?? "" })}
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Card className="lg:col-span-6">
          <CardHeader>
            <CardTitle>{t("activePreferencesTitle")}</CardTitle>
            <Link
              href="/app/settings/profile"
              className="inline-flex h-8 items-center gap-1.5 rounded-[8px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-3 text-xs font-medium text-[var(--lg-ink-primary)] hover:bg-[var(--lg-surface-muted)]"
            >
              <Settings className="h-3.5 w-3.5 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
              {t("editProfileButton")}
            </Link>
          </CardHeader>
          <CardContent>
            <dl className="space-y-3 text-sm">
              <div className="flex items-center justify-between gap-4">
                <dt className="text-[var(--lg-ink-secondary)]">{t("verifiedEmailLabel")}</dt>
                <dd className="tabular-data text-xs font-medium text-[var(--lg-ink-primary)]">
                  {user?.email ?? "—"}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-4">
                <dt className="text-[var(--lg-ink-secondary)]">{t("unitsLabel")}</dt>
                <dd className="tabular-data text-xs font-semibold uppercase text-[var(--lg-pine)]">
                  {user?.preferred_units ?? "metric"}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-4">
                <dt className="text-[var(--lg-ink-secondary)]">{t("currencyLabel")}</dt>
                <dd className="tabular-data text-xs font-semibold text-[var(--lg-ink-primary)]">
                  {user?.currency_code ?? "USD"}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-4">
                <dt className="text-[var(--lg-ink-secondary)]">{t("localeLabel")}</dt>
                <dd className="tabular-data text-xs font-medium text-[var(--lg-ink-primary)]">
                  {user?.locale ?? "en"}
                </dd>
              </div>
            </dl>
          </CardContent>
        </Card>

        <Card className="lg:col-span-6">
          <CardHeader>
            <CardTitle>{t("milestoneNoteTitle")}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <InlineAlert variant="info">{t("milestoneNoteBody")}</InlineAlert>
            <div className="flex flex-wrap items-center gap-3">
              <Link
                href="/demo"
                className="inline-flex h-9 items-center gap-2 rounded-[8px] bg-[var(--lg-pine)] px-4 text-sm font-medium text-[var(--lg-ink-inverse)] transition-colors duration-150 hover:bg-[var(--lg-pine-hover)]"
              >
                <Compass className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
                {t("openDemoButton")}
              </Link>
              <Link
                href="/app/settings/profile"
                className="inline-flex h-9 items-center gap-2 rounded-[8px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-4 text-sm font-medium text-[var(--lg-ink-primary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)]"
              >
                {t("editProfileButton")}
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
