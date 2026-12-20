// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import Link from "next/link";
import { ArrowLeft, Compass } from "lucide-react";
import { getTranslations } from "next-intl/server";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export default async function NotFound() {
  const t = await getTranslations("errors");

  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center bg-[var(--lg-canvas)] px-4 py-12 text-[var(--lg-ink-primary)] sm:px-6">
      <div className="mb-6">
        <LoamGridWordmark />
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Compass className="h-5 w-5 shrink-0 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
            <CardTitle>{t("notFoundTitle")}</CardTitle>
          </div>
          <Badge variant="neutral">
            <span className="tabular-data">404</span>
          </Badge>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm leading-relaxed text-[var(--lg-ink-secondary)]">
            {t("notFoundBody")}
          </p>

          <Link
            href="/"
            className="inline-flex h-9 items-center gap-2 rounded-[8px] bg-[var(--lg-pine)] px-4 text-sm font-medium text-[var(--lg-ink-inverse)] transition-colors duration-150 hover:bg-[var(--lg-pine-hover)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
          >
            <ArrowLeft className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            {t("returnHome")}
          </Link>
        </CardContent>
      </Card>
    </main>
  );
}
