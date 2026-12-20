// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import { AlertOctagon, CheckCircle2, Clock, RotateCcw, XCircle } from "lucide-react";
import { useTranslations } from "next-intl";
import type { AsyncJobStatus } from "@/lib/api/provenance";
import { cn } from "@/lib/utils";

export interface AsyncJobPillProps {
  status: AsyncJobStatus;
  label?: string;
  onRetry?: () => void;
  className?: string;
}

export function AsyncJobPill({
  status,
  label,
  onRetry,
  className,
}: AsyncJobPillProps) {
  const t = useTranslations("jobs");
  const text = label ?? t(status);

  if (status === "running") {
    return (
      <span
        className={cn(
          "inline-flex items-center gap-1.5 rounded-full border border-[var(--lg-badge-measured-border)] bg-[var(--lg-pine-soft)] px-2.5 py-0.5 text-xs font-medium text-[var(--lg-pine)]",
          className,
        )}
      >
        <span
          aria-hidden="true"
          className="h-2 w-2 animate-pulse rounded-full bg-[var(--lg-meadow)]"
        />
        <span>{text}</span>
      </span>
    );
  }

  if (status === "succeeded") {
    return (
      <span
        className={cn(
          "inline-flex items-center gap-1.5 rounded-full border border-[var(--lg-badge-measured-border)] bg-[var(--lg-badge-measured-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--lg-badge-measured-text)]",
          className,
        )}
      >
        <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
        <span>{text}</span>
      </span>
    );
  }

  if (status === "failed") {
    return (
      <span
        className={cn(
          "inline-flex items-center gap-1.5 rounded-full border border-[var(--lg-badge-inspect-border)] bg-[var(--lg-badge-inspect-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--lg-badge-inspect-text)]",
          className,
        )}
      >
        <XCircle className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
        <span>{text}</span>
        {onRetry ? (
          <button
            type="button"
            onClick={onRetry}
            aria-label={t("retryJobLabel")}
            className="ml-0.5 inline-flex items-center rounded-full p-0.5 hover:bg-[var(--lg-surface)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)]"
          >
            <RotateCcw className="h-3 w-3" strokeWidth={1.75} />
          </button>
        ) : null}
      </span>
    );
  }

  if (status === "dead_letter") {
    return (
      <span
        className={cn(
          "inline-flex items-center gap-1.5 rounded-full border border-[var(--lg-badge-insufficient-border)] bg-[var(--lg-badge-insufficient-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--lg-badge-insufficient-text)]",
          className,
        )}
      >
        <AlertOctagon className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
        <span>{text}</span>
      </span>
    );
  }

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border border-[var(--lg-border)] bg-[var(--lg-surface-muted)] px-2.5 py-0.5 text-xs font-medium text-[var(--lg-ink-secondary)]",
        className,
      )}
    >
      <Clock className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
      <span>{text}</span>
    </span>
  );
}
