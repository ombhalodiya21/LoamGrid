// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useAuth } from "@/lib/auth/auth-context";
import { sanitizeNextPath } from "@/lib/auth/redirect";
import { Skeleton } from "@/components/ui/skeleton";

function RequireAuthInner({ children }: { children: React.ReactNode }) {
  const t = useTranslations("workspace");
  const { status } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const currentPath = React.useMemo(() => {
    const query = searchParams?.toString();
    const raw = query ? `${pathname}?${query}` : pathname;
    return sanitizeNextPath(raw, "/app");
  }, [pathname, searchParams]);

  React.useEffect(() => {
    if (status === "unauthenticated") {
      router.replace(`/login?next=${encodeURIComponent(currentPath)}`);
    }
  }, [status, router, currentPath]);

  if (status !== "authenticated") {
    return (
      <main
        role="status"
        aria-label={t("checkingSession")}
        className="mx-auto max-w-4xl space-y-4 px-4 py-12 sm:px-6"
      >
        <p className="text-xs text-[var(--lg-ink-muted)]">{t("checkingSession")}</p>
        <Skeleton className="h-12 w-full" />
        <Skeleton className="h-36 w-full" />
      </main>
    );
  }

  return <>{children}</>;
}

export function RequireAuth({ children }: { children: React.ReactNode }) {
  return (
    <React.Suspense
      fallback={
        <main className="mx-auto max-w-4xl space-y-4 px-4 py-12 sm:px-6">
          <Skeleton className="h-12 w-full" />
          <Skeleton className="h-36 w-full" />
        </main>
      }
    >
      <RequireAuthInner>{children}</RequireAuthInner>
    </React.Suspense>
  );
}
