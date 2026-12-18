// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import { Activity } from "lucide-react";
import { useTranslations } from "next-intl";
import { cn } from "@/lib/utils";

export interface ColdWakeBannerProps {
  visible: boolean;
  className?: string;
}

export function ColdWakeBanner({ visible, className }: ColdWakeBannerProps) {
  const t = useTranslations("states");

  if (!visible) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex items-center gap-3 rounded-[12px] border border-[var(--lg-badge-provisional-border)] bg-[var(--lg-badge-provisional-bg)] px-4 py-3 text-sm text-[var(--lg-badge-provisional-text)]",
        className,
      )}
    >
      <Activity className="h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
      <span>{t("coldWakeNotice")}</span>
    </div>
  );
}
