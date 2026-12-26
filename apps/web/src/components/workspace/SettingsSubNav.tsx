// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Settings, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import { cn } from "@/lib/utils";

export function SettingsSubNav() {
  const tw = useTranslations("workspace");
  const pathname = usePathname();
  const isProfile = pathname === "/app/settings/profile";
  const isMembers = pathname === "/app/settings/members";

  return (
    <nav
      aria-label={tw("railMobileSettings")}
      className="inline-flex flex-wrap items-center gap-1.5 rounded-[10px] border border-(--lg-border) bg-(--lg-surface) p-1"
    >
      <Link
        href="/app/settings/profile"
        aria-current={isProfile ? "page" : undefined}
        className={cn(
          "inline-flex min-h-11 items-center gap-1.5 rounded-[8px] px-3 text-xs font-medium transition-colors duration-150 lg:min-h-9",
          isProfile
            ? "bg-(--lg-pine-soft) text-(--lg-pine)"
            : "text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)",
        )}
      >
        <Settings className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
        <span>{tw("railProfileUnits")}</span>
      </Link>
      <Link
        href="/app/settings/members"
        aria-current={isMembers ? "page" : undefined}
        className={cn(
          "inline-flex min-h-11 items-center gap-1.5 rounded-[8px] px-3 text-xs font-medium transition-colors duration-150 lg:min-h-9",
          isMembers
            ? "bg-(--lg-pine-soft) text-(--lg-pine)"
            : "text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)",
        )}
      >
        <Users className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
        <span>{tw("railMembersQuotas")}</span>
      </Link>
    </nav>
  );
}
