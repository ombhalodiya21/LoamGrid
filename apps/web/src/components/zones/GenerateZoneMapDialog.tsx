// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type SpectralIndexCode,
  type ZoneMapSummaryItem,
} from "@/lib/api/client";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface GenerateZoneMapDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  parcelId: string;
  onCreated: (zoneMap: ZoneMapSummaryItem) => void;
}

type CompositePresetKey = "ndvi" | "ndmi" | "ndvi_ndmi" | "ndre";

const COMPOSITE_PRESETS: ReadonlyArray<{
  key: CompositePresetKey;
  codes: SpectralIndexCode[];
  is20m: boolean;
}> = [
  { key: "ndvi", codes: ["ndvi"], is20m: false },
  { key: "ndmi", codes: ["ndmi"], is20m: true },
  { key: "ndvi_ndmi", codes: ["ndvi", "ndmi"], is20m: true },
  { key: "ndre", codes: ["ndre"], is20m: true },
];

function defaultDateRange(): { startDate: string; endDate: string } {
  const end = new Date();
  const start = new Date(end.getTime() - 180 * 24 * 60 * 60 * 1000);
  return {
    startDate: start.toISOString().slice(0, 10),
    endDate: end.toISOString().slice(0, 10),
  };
}

function GenerateZoneMapForm({
  onOpenChange,
  parcelId,
  onCreated,
}: Omit<GenerateZoneMapDialogProps, "open">) {
  const td = useTranslations("zones.dialog");
  const tz = useTranslations("zones");
  const tc = useTranslations("common");

  const initialDates = React.useMemo(() => defaultDateRange(), []);
  const [title, setTitle] = React.useState("");
  const [targetZoneCount, setTargetZoneCount] = React.useState<3 | 4 | 5>(3);
  const [compositeKey, setCompositeKey] = React.useState<CompositePresetKey>("ndvi");
  const [startDate, setStartDate] = React.useState(initialDates.startDate);
  const [endDate, setEndDate] = React.useState(initialDates.endDate);
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (endDate < startDate) {
      setErrorMsg(td("dateRangeError"));
      return;
    }

    const preset = COMPOSITE_PRESETS.find((p) => p.key === compositeKey) ?? COMPOSITE_PRESETS[0]!;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.POST("/api/v1/parcels/{parcel_id}/zone-maps", {
        params: { path: { parcel_id: parcelId } },
        body: {
          title: title.trim() ? title.trim() : null,
          target_zone_count: targetZoneCount,
          index_codes: preset.codes,
          start_date: startDate,
          end_date: endDate,
          min_valid_pixel_fraction: 0.5,
          despeckle_passes: 2,
        },
      });
      if (res.data?.data.zone_map) {
        onCreated(res.data.data.zone_map);
        onOpenChange(false);
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, tz("createErrorFallback")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, tz("createErrorFallback")));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <DialogPrimitive.Content
      onEscapeKeyDown={(e) => submitting && e.preventDefault()}
      onPointerDownOutside={(e) => submitting && e.preventDefault()}
      className="fixed top-1/2 left-1/2 z-[55] max-h-[90vh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <DialogPrimitive.Title className="font-display text-base font-semibold tracking-[-0.01em]">
            {td("title")}
          </DialogPrimitive.Title>
          <DialogPrimitive.Description className="mt-1 text-xs leading-relaxed text-(--lg-ink-secondary)">
            {td("subtitle")}
          </DialogPrimitive.Description>
        </div>
        <DialogPrimitive.Close
          disabled={submitting}
          aria-label={tc("close")}
          className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
        >
          <X className="h-3.5 w-3.5" strokeWidth={1.75} />
        </DialogPrimitive.Close>
      </div>

      <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-4">
        {errorMsg ? <InlineAlert variant="error">{errorMsg}</InlineAlert> : null}

        <FormField label={td("mapTitleLabel")} htmlFor="zone-map-title-input">
          <Input
            id="zone-map-title-input"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder={td("mapTitlePlaceholder")}
            maxLength={140}
          />
        </FormField>

        <div>
          <div className="mb-1.5 text-xs font-medium text-(--lg-ink-primary)">
            {td("zoneCountLabel")}
          </div>
          <div className="grid grid-cols-3 gap-2">
            {([3, 4, 5] as const).map((cnt) => {
              const active = targetZoneCount === cnt;
              return (
                <button
                  key={cnt}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setTargetZoneCount(cnt)}
                  className={`tabular-data rounded-[8px] border px-3 py-2 text-xs font-semibold transition-colors duration-150 ${
                    active
                      ? "border-(--lg-pine) bg-(--lg-pine-soft) text-(--lg-pine)"
                      : "border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:border-(--lg-border-strong)"
                  }`}
                >
                  {td("zoneCountOption", { count: cnt })}
                </button>
              );
            })}
          </div>
        </div>

        <fieldset className="space-y-2">
          <legend className="text-xs font-medium text-(--lg-ink-primary)">
            {td("compositeLabel")}
          </legend>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {COMPOSITE_PRESETS.map((preset) => {
              const selected = compositeKey === preset.key;
              return (
                <label
                  key={preset.key}
                  className={`cursor-pointer rounded-[8px] border p-2.5 text-xs transition-colors duration-150 ${
                    selected
                      ? "border-(--lg-pine) bg-(--lg-pine-soft)"
                      : "border-(--lg-border) bg-(--lg-canvas) hover:border-(--lg-border-strong)"
                  }`}
                >
                  <div className="flex items-start gap-2">
                    <input
                      type="radio"
                      name="zone-composite"
                      value={preset.key}
                      checked={selected}
                      onChange={() => setCompositeKey(preset.key)}
                      className="mt-0.5 accent-(--lg-pine)"
                    />
                    <div className="min-w-0">
                      <div className="font-semibold text-(--lg-ink-primary)">
                        {td(`composites.${preset.key}.label`)}
                      </div>
                      <div className="mt-0.5 text-[11px] leading-snug text-(--lg-ink-secondary)">
                        {td(`composites.${preset.key}.desc`)}
                      </div>
                    </div>
                  </div>
                </label>
              );
            })}
          </div>
        </fieldset>

        <div className="grid grid-cols-2 gap-3">
          <FormField label={td("startDateLabel")} htmlFor="zone-start-date">
            <Input
              id="zone-start-date"
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="tabular-data"
              required
            />
          </FormField>
          <FormField label={td("endDateLabel")} htmlFor="zone-end-date">
            <Input
              id="zone-end-date"
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="tabular-data"
              required
            />
          </FormField>
        </div>

        <InlineAlert variant="info">{td("requirementNote")}</InlineAlert>

        <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => onOpenChange(false)}
            disabled={submitting}
          >
            {tc("cancel")}
          </Button>
          <Button type="submit" variant="primary" size="sm" disabled={submitting}>
            {submitting ? td("submittingButton") : td("submitButton")}
          </Button>
        </div>
      </form>
    </DialogPrimitive.Content>
  );
}

export function GenerateZoneMapDialog(props: GenerateZoneMapDialogProps) {
  return (
    <DialogPrimitive.Root open={props.open} onOpenChange={props.onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
        {props.open ? (
          <GenerateZoneMapForm
            parcelId={props.parcelId}
            onOpenChange={props.onOpenChange}
            onCreated={props.onCreated}
          />
        ) : null}
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
