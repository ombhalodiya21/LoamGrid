// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { AlertTriangle, X } from "lucide-react";
import { useTranslations } from "next-intl";
import type { SyncConflictRecord } from "@/lib/pwa/offline-db";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export interface SyncConflictDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  conflict: SyncConflictRecord | null;
  busy?: boolean;
  onResolve: (conflictId: string, choice: "keep_mine" | "keep_server") => Promise<void>;
}

export function SyncConflictDialog({
  open,
  onOpenChange,
  conflict,
  busy = false,
  onResolve,
}: SyncConflictDialogProps) {
  const tc = useTranslations("conflicts");
  const tcommon = useTranslations("common");
  const ts = useTranslations("scouting");

  if (!conflict) {
    return null;
  }

  const localTitle = conflict.local_patch.title ?? conflict.server_record.title;
  const localCategory = conflict.local_patch.category ?? conflict.server_record.category;
  const localSeverity = conflict.local_patch.severity ?? conflict.server_record.severity;
  const localNotes =
    conflict.local_patch.notes !== undefined
      ? conflict.local_patch.notes
      : conflict.server_record.notes;
  const localTags = conflict.local_patch.tags ?? conflict.server_record.tags ?? [];

  return (
    <DialogPrimitive.Root open={open} onOpenChange={(next) => !busy && onOpenChange(next)}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.28)]" />
        <DialogPrimitive.Content
          className={cn(
            "fixed top-1/2 left-1/2 z-[55] w-[calc(100%-1.5rem)] max-w-xl -translate-x-1/2 -translate-y-1/2",
            "max-h-[90dvh] overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-5 shadow-(--lg-overlay-shadow)",
            "font-sans text-(--lg-ink-primary) outline-none",
          )}
        >
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start gap-2.5">
              <span className="mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-(--lg-badge-inspect-border) bg-(--lg-badge-inspect-bg) text-(--lg-destructive)">
                <AlertTriangle className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
              </span>
              <div>
                <DialogPrimitive.Title className="font-display text-base font-semibold text-(--lg-ink-primary)">
                  {tc("dialogTitle")}
                </DialogPrimitive.Title>
                <DialogPrimitive.Description className="mt-1 text-xs leading-relaxed text-(--lg-ink-secondary)">
                  {tc("dialogSubtitle")}
                </DialogPrimitive.Description>
              </div>
            </div>
            <DialogPrimitive.Close
              disabled={busy}
              aria-label={tcommon("close")}
              className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
            >
              <X className="h-4 w-4" strokeWidth={1.75} />
            </DialogPrimitive.Close>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
            {/* Local offline edit */}
            <div className="rounded-[10px] border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg)/40 p-3 text-xs">
              <div className="font-display font-semibold text-(--lg-ink-primary)">
                {tc("yoursColumn")}
              </div>
              <dl className="mt-2.5 space-y-2">
                <div>
                  <dt className="text-[11px] text-(--lg-ink-muted)">{tc("fieldTitle")}</dt>
                  <dd className="font-medium text-(--lg-ink-primary)">{localTitle}</dd>
                </div>
                <div>
                  <dt className="text-[11px] text-(--lg-ink-muted)">{tc("fieldCategory")}</dt>
                  <dd className="text-(--lg-ink-secondary)">{ts(`categories.${localCategory}`)}</dd>
                </div>
                <div>
                  <dt className="text-[11px] text-(--lg-ink-muted)">{tc("fieldSeverity")}</dt>
                  <dd className="text-(--lg-ink-secondary)">{ts(`severities.${localSeverity}`)}</dd>
                </div>
                <div>
                  <dt className="text-[11px] text-(--lg-ink-muted)">{tc("fieldNotes")}</dt>
                  <dd className="whitespace-pre-wrap text-(--lg-ink-secondary)">
                    {localNotes || tc("emptyNotes")}
                  </dd>
                </div>
                <div>
                  <dt className="text-[11px] text-(--lg-ink-muted)">{tc("fieldTags")}</dt>
                  <dd className="tabular-data text-(--lg-ink-secondary)">
                    {localTags.length > 0 ? localTags.join(", ") : tc("emptyNotes")}
                  </dd>
                </div>
              </dl>
            </div>

            {/* Latest server version */}
            <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3 text-xs">
              <div className="tabular-data font-display font-semibold text-(--lg-ink-primary)">
                {tc("serverColumn", { version: conflict.server_record.version })}
              </div>
              <dl className="mt-2.5 space-y-2">
                <div>
                  <dt className="text-[11px] text-(--lg-ink-muted)">{tc("fieldTitle")}</dt>
                  <dd className="font-medium text-(--lg-ink-primary)">
                    {conflict.server_record.title}
                  </dd>
                </div>
                <div>
                  <dt className="text-[11px] text-(--lg-ink-muted)">{tc("fieldCategory")}</dt>
                  <dd className="text-(--lg-ink-secondary)">
                    {ts(`categories.${conflict.server_record.category}`)}
                  </dd>
                </div>
                <div>
                  <dt className="text-[11px] text-(--lg-ink-muted)">{tc("fieldSeverity")}</dt>
                  <dd className="text-(--lg-ink-secondary)">
                    {ts(`severities.${conflict.server_record.severity}`)}
                  </dd>
                </div>
                <div>
                  <dt className="text-[11px] text-(--lg-ink-muted)">{tc("fieldNotes")}</dt>
                  <dd className="whitespace-pre-wrap text-(--lg-ink-secondary)">
                    {conflict.server_record.notes || tc("emptyNotes")}
                  </dd>
                </div>
                <div>
                  <dt className="text-[11px] text-(--lg-ink-muted)">{tc("fieldTags")}</dt>
                  <dd className="tabular-data text-(--lg-ink-secondary)">
                    {(conflict.server_record.tags ?? []).length > 0
                      ? (conflict.server_record.tags ?? []).join(", ")
                      : tc("emptyNotes")}
                  </dd>
                </div>
              </dl>
            </div>
          </div>

          <div className="mt-5 flex flex-wrap items-center justify-end gap-2">
            <Button
              variant="secondary"
              size="sm"
              disabled={busy}
              onClick={() => void onResolve(conflict.conflict_id, "keep_server")}
              className="min-h-11"
            >
              {tc("keepServerButton")}
            </Button>
            <Button
              variant="primary"
              size="sm"
              disabled={busy}
              onClick={() => void onResolve(conflict.conflict_id, "keep_mine")}
              className="min-h-11"
            >
              {tc("keepMineButton")}
            </Button>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
