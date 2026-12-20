// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import Link from "next/link";
import { AlertTriangle, ArrowLeft, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export default function RouteError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  const t = useTranslations("errors");

  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center bg-[var(--lg-canvas)] px-4 py-12 text-[var(--lg-ink-primary)] sm:px-6">
      <div className="mb-6">
        <LoamGridWordmark />
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2 text-[var(--lg-badge-inspect-text)]">
            <AlertTriangle className="h-5 w-5 shrink-0" strokeWidth={1.75} aria-hidden="true" />
            <CardTitle>{t("routeTitle")}</CardTitle>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm leading-relaxed text-[var(--lg-ink-secondary)]">
            {t("routeBody")}
          </p>

          {error.digest ? (
            <p className="tabular-data break-all [overflow-wrap:anywhere] rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] px-3 py-2 text-xs text-[var(--lg-ink-muted)]">
              {t("digestLabel")}: {error.digest}
            </p>
          ) : null}

          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            <Button variant="primary" onClick={() => reset()}>
              <RefreshCw className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
              {t("tryAgain")}
            </Button>
            <Link
              href="/"
              className="inline-flex h-9 items-center gap-2 rounded-[8px] border border-[var(--lg-border-strong)] bg-[var(--lg-surface)] px-4 text-sm font-medium text-[var(--lg-ink-primary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
            >
              <ArrowLeft className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
              {t("returnHome")}
            </Link>
          </div>
        </CardContent>
      </Card>
    </main>
  );
}
