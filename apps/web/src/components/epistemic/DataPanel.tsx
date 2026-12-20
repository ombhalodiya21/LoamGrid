// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { AlertTriangle, CloudOff, Inbox, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { cn, formatUtcTimestamp } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

export type DataPanelStatus =
  | "ready"
  | "loading"
  | "empty"
  | "stale"
  | "provider_unavailable"
  | "error";

export interface DataPanelProps {
  status: DataPanelStatus;
  children?: React.ReactNode;
  staleUpdatedAt?: string | null;
  emptyTitle?: string;
  emptyDescription?: string;
  emptyActionLabel?: string;
  onEmptyAction?: () => void;
  errorMessage?: string | null;
  requestId?: string | null;
  onRefresh?: () => void;
  onRetry?: () => void;
  loadingSkeletonCount?: number;
  minHeightClassName?: string;
  className?: string;
}

export function DataPanel({
  status,
  children,
  staleUpdatedAt,
  emptyTitle,
  emptyDescription,
  emptyActionLabel,
  onEmptyAction,
  errorMessage,
  requestId,
  onRefresh,
  onRetry,
  loadingSkeletonCount = 3,
  minHeightClassName = "min-h-[140px]",
  className,
}: DataPanelProps) {
  const t = useTranslations("states");
  const tc = useTranslations("common");

  if (status === "loading") {
    return (
      <div
        role="status"
        aria-label={t("loadingTitle")}
        className={cn("space-y-3", minHeightClassName, className)}
      >
        <p className="text-xs text-[var(--lg-ink-muted)]">{t("loadingTitle")}</p>
        {Array.from({ length: loadingSkeletonCount }).map((_, idx) => (
          <Skeleton key={idx} className="h-9 w-full" />
        ))}
      </div>
    );
  }

  if (status === "empty") {
    return (
      <div
        className={cn(
          "flex flex-col items-start justify-center gap-3 rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-5",
          minHeightClassName,
          className,
        )}
      >
        <div className="flex items-center gap-2 text-sm font-semibold text-[var(--lg-ink-primary)]">
          <Inbox className="h-4 w-4 text-[var(--lg-ink-muted)]" strokeWidth={1.75} aria-hidden="true" />
          <span>{emptyTitle ?? t("emptyTitle")}</span>
        </div>
        <p className="text-sm text-[var(--lg-ink-secondary)]">
          {emptyDescription ?? t("emptyBody")}
        </p>
        {emptyActionLabel && onEmptyAction ? (
          <Button variant="secondary" size="sm" onClick={onEmptyAction}>
            {emptyActionLabel}
          </Button>
        ) : null}
      </div>
    );
  }

  if (status === "provider_unavailable") {
    return (
      <div
        role="status"
        className={cn(
          "flex flex-col items-start justify-center gap-3 rounded-[12px] border border-[var(--lg-badge-insufficient-border)] bg-[var(--lg-badge-insufficient-bg)] p-5 text-[var(--lg-badge-insufficient-text)]",
          minHeightClassName,
          className,
        )}
      >
        <div className="flex items-center gap-2 text-sm font-semibold">
          <CloudOff className="h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
          <span>{t("providerUnavailableTitle")}</span>
        </div>
        <p className="text-sm">{t("providerUnavailableBody")}</p>
        {onRetry ? (
          <Button variant="secondary" size="sm" onClick={onRetry}>
            <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.75} />
            {tc("retry")}
          </Button>
        ) : null}
      </div>
    );
  }

  if (status === "error") {
    return (
      <div
        role="alert"
        className={cn(
          "flex min-w-0 flex-col items-start justify-center gap-3 rounded-[12px] border border-[var(--lg-badge-inspect-border)] bg-[var(--lg-badge-inspect-bg)] p-5 text-[var(--lg-badge-inspect-text)]",
          minHeightClassName,
          className,
        )}
      >
        <div className="flex items-center gap-2 text-sm font-semibold">
          <AlertTriangle className="h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
          <span>{t("errorTitle")}</span>
        </div>
        {errorMessage ? (
          <p className="w-full min-w-0 break-words [overflow-wrap:anywhere] text-sm">
            {errorMessage}
          </p>
        ) : null}
        {requestId ? (
          <p className="tabular-data w-full min-w-0 break-all [overflow-wrap:anywhere] text-xs">
            {t("requestIdLabel")}: {requestId}
          </p>
        ) : null}
        {onRetry ? (
          <Button variant="secondary" size="sm" onClick={onRetry}>
            <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.75} />
            {tc("retry")}
          </Button>
        ) : null}
      </div>
    );
  }

  if (status === "stale") {
    const formattedStaleAt = staleUpdatedAt ? formatUtcTimestamp(staleUpdatedAt) : null;
    return (
      <div className={cn("min-w-0 space-y-3", className)}>
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-[var(--lg-badge-provisional-border)] bg-[var(--lg-badge-provisional-bg)] px-3 py-2 text-xs text-[var(--lg-badge-provisional-text)]"
        >
          <span className="min-w-0 break-words [overflow-wrap:anywhere]">
            {t("stalePrefix")}{" "}
            <span className="tabular-data font-medium">
              {formattedStaleAt ?? t("staleFallbackTime")}
            </span>
            .
          </span>
          {onRefresh ? (
            <Button variant="secondary" size="sm" onClick={onRefresh}>
              <RefreshCw className="h-3 w-3" strokeWidth={1.75} />
              {tc("refresh")}
            </Button>
          ) : null}
        </div>
        {children}
      </div>
    );
  }

  return <div className={className}>{children}</div>;
}
