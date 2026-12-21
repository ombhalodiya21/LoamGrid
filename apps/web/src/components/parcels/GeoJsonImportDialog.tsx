// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ImportFeatureError,
} from "@/lib/api/client";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";

export interface GeoJsonImportDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  farmId: string;
  seasonYear: number;
  onImported: (createdIds: string[]) => void;
}

function GeoJsonImportForm({
  onOpenChange,
  farmId,
  seasonYear,
  onImported,
}: Omit<GeoJsonImportDialogProps, "open">) {
  const tp = useTranslations("parcels");
  const tc = useTranslations("common");

  const [rawJson, setRawJson] = React.useState("");
  const [allOrNothing, setAllOrNothing] = React.useState(true);
  const [submitting, setSubmitting] = React.useState(false);
  const [topError, setTopError] = React.useState<string | null>(null);
  const [featureErrors, setFeatureErrors] = React.useState<ImportFeatureError[]>([]);

  function handleFileChange(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setRawJson(reader.result);
        setTopError(null);
        setFeatureErrors([]);
      }
    };
    reader.readAsText(file);
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setTopError(null);
    setFeatureErrors([]);

    let parsed: Record<string, unknown>;
    try {
      const val = JSON.parse(rawJson) as unknown;
      if (!val || typeof val !== "object" || Array.isArray(val)) {
        setTopError(tp("importInvalidJson"));
        return;
      }
      parsed = val as Record<string, unknown>;
    } catch {
      setTopError(tp("importInvalidJson"));
      return;
    }

    setSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/parcels/import", {
        params: { path: { farm_id: farmId } },
        body: {
          geojson: parsed,
          season_year: seasonYear,
          all_or_nothing: allOrNothing,
        },
      });

      if (res.data) {
        if (res.data.errors.length > 0) {
          setFeatureErrors(res.data.errors);
          setTopError(tp("importErrorSummary", { rejected: res.data.rejected_count }));
          if (res.data.imported_count > 0) {
            onImported(res.data.created_parcel_ids);
          }
          return;
        }
        onImported(res.data.created_parcel_ids);
        onOpenChange(false);
        return;
      }

      setTopError(extractErrorMessage(res.error, tp("importInvalidJson")));
    } catch (err) {
      setTopError(extractErrorMessage(err, tp("importInvalidJson")));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <DialogPrimitive.Content
      onEscapeKeyDown={(e) => submitting && e.preventDefault()}
      onPointerDownOutside={(e) => submitting && e.preventDefault()}
      className="fixed top-1/2 left-1/2 z-[55] max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <DialogPrimitive.Title className="font-display text-base font-semibold tracking-[-0.01em]">
            {tp("importDialogTitle")}
          </DialogPrimitive.Title>
          <DialogPrimitive.Description className="mt-1 text-xs leading-relaxed text-(--lg-ink-secondary)">
            {tp("importDialogSubtitle")}
          </DialogPrimitive.Description>
        </div>
        <DialogPrimitive.Close
          disabled={submitting}
          aria-label={tc("close")}
          className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
        >
          <X className="h-3.5 w-3.5" strokeWidth={1.75} />
        </DialogPrimitive.Close>
      </div>

      <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-4">
        {topError ? (
          <InlineAlert variant="error" title={topError}>
            {featureErrors.length > 0 ? (
              <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs">
                {featureErrors.map((err) => (
                  <li key={`${err.feature_index}-${err.code}`} className="tabular-data">
                    <span className="font-semibold">
                      #{err.feature_index + 1}
                      {err.feature_name ? ` (${err.feature_name})` : ""}:
                    </span>{" "}
                    {err.message}
                  </li>
                ))}
              </ul>
            ) : null}
          </InlineAlert>
        ) : null}

        <FormField label={tp("importFileLabel")} htmlFor="geojson-file-input">
          <input
            id="geojson-file-input"
            type="file"
            accept=".geojson,.json,application/geo+json,application/json"
            onChange={handleFileChange}
            className="block w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 py-2 text-xs text-(--lg-ink-primary) file:mr-3 file:rounded-[6px] file:border file:border-(--lg-border) file:bg-(--lg-surface-muted) file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-(--lg-ink-primary)"
          />
        </FormField>

        <FormField label={tp("importPasteLabel")} htmlFor="geojson-paste-input">
          <textarea
            id="geojson-paste-input"
            rows={6}
            value={rawJson}
            onChange={(e) => setRawJson(e.target.value)}
            placeholder='{"type":"FeatureCollection","features":[...]}'
            className="tabular-data w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) p-3 text-xs text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
          />
        </FormField>

        <label className="flex cursor-pointer items-center gap-2 text-xs text-(--lg-ink-secondary)">
          <input
            type="checkbox"
            checked={allOrNothing}
            onChange={(e) => setAllOrNothing(e.target.checked)}
            className="h-4 w-4 accent-(--lg-pine)"
          />
          <span>{tp("importAllOrNothingLabel")}</span>
        </label>

        <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => onOpenChange(false)}
            disabled={submitting}
          >
            {tc("cancel")}
          </Button>
          <Button
            type="submit"
            variant="primary"
            size="sm"
            disabled={submitting || !rawJson.trim()}
          >
            {submitting ? tp("importingSubmit") : tp("importSubmit")}
          </Button>
        </div>
      </form>
    </DialogPrimitive.Content>
  );
}

export function GeoJsonImportDialog({
  open,
  onOpenChange,
  farmId,
  seasonYear,
  onImported,
}: GeoJsonImportDialogProps) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        {open ? (
          <>
            <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
            <GeoJsonImportForm
              onOpenChange={onOpenChange}
              farmId={farmId}
              seasonYear={seasonYear}
              onImported={onImported}
            />
          </>
        ) : null}
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
