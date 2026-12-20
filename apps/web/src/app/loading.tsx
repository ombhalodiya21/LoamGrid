// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { getTranslations } from "next-intl/server";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

export default async function Loading() {
  const t = await getTranslations("states");

  return (
    <main
      role="status"
      aria-label={t("loadingTitle")}
      className="mx-auto max-w-5xl space-y-6 bg-[var(--lg-canvas)] px-4 py-8 sm:px-6"
    >
      <div className="flex items-center justify-between border-b border-[var(--lg-border)] pb-5">
        <LoamGridWordmark />
        <Skeleton className="h-9 w-36" />
      </div>

      <p className="text-xs text-[var(--lg-ink-muted)]">{t("loadingTitle")}</p>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {Array.from({ length: 4 }).map((_, index) => (
          <Card key={index}>
            <CardContent className="space-y-3 py-5">
              <Skeleton className="h-5 w-40" />
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-3/4" />
            </CardContent>
          </Card>
        ))}
      </div>
    </main>
  );
}
