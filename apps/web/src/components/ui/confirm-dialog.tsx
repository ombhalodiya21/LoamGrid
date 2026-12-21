// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { AlertTriangle, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children?: React.ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  variant?: "primary" | "destructive";
  loading?: boolean;
  disabled?: boolean;
  onConfirm: () => void | Promise<void>;
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  confirmLabel,
  cancelLabel,
  variant = "primary",
  loading = false,
  disabled = false,
  onConfirm,
}: ConfirmDialogProps) {
  const tc = useTranslations("common");

  function handleOpenChange(nextOpen: boolean) {
    if (loading && !nextOpen) return;
    onOpenChange(nextOpen);
  }

  return (
    <DialogPrimitive.Root open={open} onOpenChange={handleOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-[var(--lg-z-popover)] bg-[rgba(20,28,22,0.24)] transition-opacity duration-150 ease-[cubic-bezier(0.2,0,0,1)]" />
        <DialogPrimitive.Content
          onEscapeKeyDown={(event) => {
            if (loading) event.preventDefault();
          }}
          onPointerDownOutside={(event) => {
            if (loading) event.preventDefault();
          }}
          className={cn(
            "fixed top-1/2 left-1/2 z-[var(--lg-z-popover)] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2",
            "rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)] p-6 shadow-[var(--lg-overlay-shadow)]",
            "font-[family-name:var(--font-sans)] text-[var(--lg-ink-primary)] outline-none",
          )}
        >
          <div className="flex items-start justify-between gap-3">
            <div className="flex min-w-0 items-start gap-2.5">
              {variant === "destructive" ? (
                <span className="mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[var(--lg-badge-inspect-border)] bg-[var(--lg-badge-inspect-bg)] text-[var(--lg-destructive)]">
                  <AlertTriangle className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
                </span>
              ) : null}
              <div className="min-w-0">
                <DialogPrimitive.Title className="font-[family-name:var(--font-display)] text-base font-semibold tracking-[-0.01em] text-[var(--lg-ink-primary)]">
                  {title}
                </DialogPrimitive.Title>
                {description ? (
                  <DialogPrimitive.Description className="mt-1 text-xs leading-relaxed text-[var(--lg-ink-secondary)]">
                    {description}
                  </DialogPrimitive.Description>
                ) : null}
              </div>
            </div>

            <DialogPrimitive.Close
              disabled={loading}
              aria-label={tc("close")}
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-surface)] text-[var(--lg-ink-secondary)] transition-colors duration-150 hover:bg-[var(--lg-surface-muted)] hover:text-[var(--lg-ink-primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--lg-pine)] disabled:pointer-events-none disabled:opacity-50"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} />
            </DialogPrimitive.Close>
          </div>

          {children ? (
            <div className="mt-4 text-xs leading-relaxed text-[var(--lg-ink-secondary)]">
              {children}
            </div>
          ) : null}

          <div className="mt-5 flex flex-wrap items-center justify-end gap-2">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => handleOpenChange(false)}
              disabled={loading}
            >
              {cancelLabel ?? tc("cancel")}
            </Button>
            <Button
              variant={variant === "destructive" ? "destructive" : "primary"}
              size="sm"
              onClick={() => void onConfirm()}
              disabled={loading || disabled}
            >
              {loading ? tc("loading") : (confirmLabel ?? tc("confirm"))}
            </Button>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
