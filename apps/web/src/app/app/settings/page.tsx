// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { ChevronRight, Settings, Users } from "lucide-react";
import { useTranslations } from "next-intl";

export default function SettingsHubPage() {
  const tw = useTranslations("workspace");

  const links = [
    {
      href: "/app/settings/profile",
      title: tw("railProfileUnits"),
      description: tw("settingsProfileCardDesc"),
      icon: Settings,
    },
    {
      href: "/app/settings/members",
      title: tw("railMembersQuotas"),
      description: tw("settingsMembersCardDesc"),
      icon: Users,
    },
  ];

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="font-display text-2xl font-semibold tracking-[-0.02em] text-(--lg-ink-primary)">
          {tw("railMobileSettings")}
        </h1>
        <p className="text-sm text-(--lg-ink-secondary)">{tw("settingsHubSubtitle")}</p>
      </div>

      <nav aria-label={tw("railMobileSettings")} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {links.map((item) => {
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              className="flex min-h-14 items-center justify-between gap-3 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-4 transition-colors duration-150 hover:border-(--lg-border-strong) hover:bg-(--lg-surface-muted) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
            >
              <div className="flex min-w-0 items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-[10px] bg-(--lg-pine-soft) text-(--lg-pine)">
                  <Icon className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
                </div>
                <div className="min-w-0 space-y-0.5">
                  <div className="font-display text-sm font-semibold text-(--lg-ink-primary)">
                    {item.title}
                  </div>
                  <p className="text-xs text-(--lg-ink-secondary)">{item.description}</p>
                </div>
              </div>
              <ChevronRight className="h-4 w-4 shrink-0 text-(--lg-ink-muted)" strokeWidth={1.75} aria-hidden="true" />
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
