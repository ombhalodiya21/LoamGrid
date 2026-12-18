// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  CloudOff,
  Compass,
  Cpu,
  FileWarning,
} from "lucide-react";
import { useTranslations } from "next-intl";
import type { EpistemicBadgeVariant } from "@/lib/api/provenance";
import { cn } from "@/lib/utils";

export interface EpistemicBadgeProps {
  badge: EpistemicBadgeVariant;
  className?: string;
}

const BADGE_STYLE_MAP: Record<
  EpistemicBadgeVariant,
  {
    bgVar: string;
    borderVar: string;
    textVar: string;
    Icon: typeof Compass;
  }
> = {
  ESTIMATED: {
    bgVar: "var(--lg-badge-estimated-bg)",
    borderVar: "var(--lg-badge-estimated-border)",
    textVar: "var(--lg-badge-estimated-text)",
    Icon: Compass,
  },
  MEASURED: {
    bgVar: "var(--lg-badge-measured-bg)",
    borderVar: "var(--lg-badge-measured-border)",
    textVar: "var(--lg-badge-measured-text)",
    Icon: CheckCircle2,
  },
  SYNTHETIC: {
    bgVar: "var(--lg-badge-synthetic-bg)",
    borderVar: "var(--lg-badge-synthetic-border)",
    textVar: "var(--lg-badge-synthetic-text)",
    Icon: Cpu,
  },
  PROVISIONAL: {
    bgVar: "var(--lg-badge-provisional-bg)",
    borderVar: "var(--lg-badge-provisional-border)",
    textVar: "var(--lg-badge-provisional-text)",
    Icon: AlertCircle,
  },
  INSUFFICIENT_INPUTS: {
    bgVar: "var(--lg-badge-insufficient-bg)",
    borderVar: "var(--lg-badge-insufficient-border)",
    textVar: "var(--lg-badge-insufficient-text)",
    Icon: FileWarning,
  },
  UNAVAILABLE: {
    bgVar: "var(--lg-badge-insufficient-bg)",
    borderVar: "var(--lg-badge-insufficient-border)",
    textVar: "var(--lg-badge-insufficient-text)",
    Icon: CloudOff,
  },
  INSPECT: {
    bgVar: "var(--lg-badge-inspect-bg)",
    borderVar: "var(--lg-badge-inspect-border)",
    textVar: "var(--lg-badge-inspect-text)",
    Icon: AlertTriangle,
  },
};

export function EpistemicBadge({ badge, className }: EpistemicBadgeProps) {
  const t = useTranslations("epistemic");
  const cfg = BADGE_STYLE_MAP[badge];
  const Icon = cfg.Icon;

  return (
    <span
      data-epistemic-badge={badge}
      style={{
        backgroundColor: cfg.bgVar,
        borderColor: cfg.borderVar,
        color: cfg.textVar,
      }}
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold uppercase tracking-[0.04em] whitespace-nowrap",
        className,
      )}
    >
      <Icon className="h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />
      <span>{t(badge)}</span>
    </span>
  );
}
