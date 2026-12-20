// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { AlertCircle, AlertTriangle, CheckCircle2, Info } from "lucide-react";
import { cn } from "@/lib/utils";

export type InlineAlertVariant = "error" | "warning" | "success" | "info";

export interface InlineAlertProps extends React.HTMLAttributes<HTMLDivElement> {
  variant?: InlineAlertVariant;
  title?: string;
}

const ALERT_STYLES: Record<
  InlineAlertVariant,
  {
    bgVar: string;
    borderVar: string;
    textVar: string;
    defaultRole: "alert" | "status";
    Icon: typeof AlertTriangle;
  }
> = {
  error: {
    bgVar: "var(--lg-badge-inspect-bg)",
    borderVar: "var(--lg-badge-inspect-border)",
    textVar: "var(--lg-badge-inspect-text)",
    defaultRole: "alert",
    Icon: AlertTriangle,
  },
  warning: {
    bgVar: "var(--lg-badge-provisional-bg)",
    borderVar: "var(--lg-badge-provisional-border)",
    textVar: "var(--lg-badge-provisional-text)",
    defaultRole: "alert",
    Icon: AlertCircle,
  },
  success: {
    bgVar: "var(--lg-badge-measured-bg)",
    borderVar: "var(--lg-badge-measured-border)",
    textVar: "var(--lg-badge-measured-text)",
    defaultRole: "status",
    Icon: CheckCircle2,
  },
  info: {
    bgVar: "var(--lg-badge-estimated-bg)",
    borderVar: "var(--lg-badge-estimated-border)",
    textVar: "var(--lg-badge-estimated-text)",
    defaultRole: "status",
    Icon: Info,
  },
};

export function InlineAlert({
  variant = "info",
  title,
  children,
  role,
  className,
  style,
  ...props
}: InlineAlertProps) {
  const cfg = ALERT_STYLES[variant];
  const Icon = cfg.Icon;

  return (
    <div
      role={role ?? cfg.defaultRole}
      data-alert-variant={variant}
      style={{
        backgroundColor: cfg.bgVar,
        borderColor: cfg.borderVar,
        color: cfg.textVar,
        ...style,
      }}
      className={cn(
        "flex min-w-0 items-start gap-2.5 rounded-[12px] border px-3.5 py-3 text-sm",
        className,
      )}
      {...props}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
      <div className="min-w-0 flex-1 space-y-0.5">
        {title ? (
          <div className="font-semibold leading-snug break-words [overflow-wrap:anywhere]">
            {title}
          </div>
        ) : null}
        <div className="text-xs leading-relaxed break-words [overflow-wrap:anywhere]">
          {children}
        </div>
      </div>
    </div>
  );
}
