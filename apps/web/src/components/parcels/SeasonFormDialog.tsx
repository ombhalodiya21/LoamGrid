// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type CropPresetSummary,
  type IrrigationMethod,
  type SeasonStatus,
  type SeasonSummary,
} from "@/lib/api/client";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface SeasonFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  parcelId: string;
  defaultSeasonYear: number;
  editingSeason: SeasonSummary | null;
  cropPresets: CropPresetSummary[];
  onSaved: (season: SeasonSummary) => void;
}

const IRRIGATION_OPTIONS: IrrigationMethod[] = [
  "rainfed",
  "drip",
  "sprinkler",
  "furrow",
  "flood",
  "pivot",
  "other",
];

const STATUS_OPTIONS: SeasonStatus[] = ["planned", "active", "harvested"];

function SeasonFormBody({
  onOpenChange,
  parcelId,
  defaultSeasonYear,
  editingSeason,
  cropPresets,
  onSaved,
}: Omit<SeasonFormDialogProps, "open">) {
  const ts = useTranslations("seasons");
  const tc = useTranslations("common");

  const [seasonYear, setSeasonYear] = React.useState(
    editingSeason ? String(editingSeason.season_year) : String(defaultSeasonYear),
  );
  const [cropPresetId, setCropPresetId] = React.useState(
    editingSeason?.crop_preset_id ?? "",
  );
  const [cropName, setCropName] = React.useState(editingSeason?.crop_name ?? "");
  const [variety, setVariety] = React.useState(editingSeason?.variety ?? "");
  const [sowingDate, setSowingDate] = React.useState(editingSeason?.sowing_date ?? "");
  const [expectedHarvestDate, setExpectedHarvestDate] = React.useState(
    editingSeason?.expected_harvest_date ?? "",
  );
  const [irrigationMethod, setIrrigationMethod] = React.useState<IrrigationMethod>(
    editingSeason?.irrigation_method ?? "rainfed",
  );
  const [status, setStatus] = React.useState<SeasonStatus>(
    editingSeason
      ? editingSeason.status === "archived"
        ? "active"
        : editingSeason.status
      : "active",
  );
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  const selectedPreset = React.useMemo(
    () => cropPresets.find((p) => p.id === cropPresetId) ?? null,
    [cropPresets, cropPresetId],
  );

  function handlePresetChange(nextId: string) {
    setCropPresetId(nextId);
    const found = cropPresets.find((p) => p.id === nextId);
    if (found && (!cropName.trim() || cropPresets.some((p) => p.name === cropName))) {
      setCropName(found.name);
    }
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setErrorMsg(null);

    if (sowingDate && expectedHarvestDate && expectedHarvestDate < sowingDate) {
      setErrorMsg(ts("dateOrderError"));
      return;
    }

    const parsedYear = Number.parseInt(seasonYear, 10);
    if (!Number.isFinite(parsedYear) || parsedYear < 1900 || parsedYear > 2100) {
      setErrorMsg("Season year must be between 1900 and 2100.");
      return;
    }

    setSubmitting(true);
    try {
      if (editingSeason) {
        const res = await apiClient.PATCH("/api/v1/seasons/{season_id}", {
          params: { path: { season_id: editingSeason.id } },
          body: {
            season_year: parsedYear,
            crop_name: cropName.trim(),
            variety: variety.trim() || null,
            crop_preset_id: cropPresetId || null,
            sowing_date: sowingDate || null,
            expected_harvest_date: expectedHarvestDate || null,
            irrigation_method: irrigationMethod,
            status,
            notes: editingSeason.notes ?? null,
          },
        });
        if (res.data) {
          onSaved(res.data);
          onOpenChange(false);
          return;
        }
        setErrorMsg(extractErrorMessage(res.error, ts("saveButton")));
      } else {
        const res = await apiClient.POST("/api/v1/parcels/{parcel_id}/seasons", {
          params: { path: { parcel_id: parcelId } },
          body: {
            season_year: parsedYear,
            crop_name: cropName.trim(),
            variety: variety.trim() || null,
            crop_preset_id: cropPresetId || null,
            sowing_date: sowingDate || null,
            expected_harvest_date: expectedHarvestDate || null,
            irrigation_method: irrigationMethod,
            status,
            notes: null,
          },
        });
        if (res.data) {
          onSaved(res.data);
          onOpenChange(false);
          return;
        }
        setErrorMsg(extractErrorMessage(res.error, ts("saveButton")));
      }
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, ts("saveButton")));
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
        <DialogPrimitive.Title className="font-display text-base font-semibold tracking-[-0.01em]">
          {editingSeason ? ts("dialogEditTitle") : ts("dialogAddTitle")}
        </DialogPrimitive.Title>
        <DialogPrimitive.Close
          disabled={submitting}
          aria-label={tc("close")}
          className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
        >
          <X className="h-3.5 w-3.5" strokeWidth={1.75} />
        </DialogPrimitive.Close>
      </div>

      <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-3.5">
        {errorMsg ? <InlineAlert variant="error">{errorMsg}</InlineAlert> : null}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <FormField label={ts("yearLabel")} htmlFor="season-year-input" required>
            <Input
              id="season-year-input"
              type="number"
              min={1900}
              max={2100}
              value={seasonYear}
              onChange={(e) => setSeasonYear(e.target.value)}
              required
            />
          </FormField>

          <FormField label={ts("statusLabel")} htmlFor="season-status-select">
            <select
              id="season-status-select"
              value={status}
              onChange={(e) => setStatus(e.target.value as SeasonStatus)}
              className="flex h-10 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
            >
              {STATUS_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {ts(`statuses.${opt}`)}
                </option>
              ))}
            </select>
          </FormField>
        </div>

        <FormField label={ts("presetLabel")} htmlFor="season-preset-select">
          <select
            id="season-preset-select"
            value={cropPresetId}
            onChange={(e) => handlePresetChange(e.target.value)}
            className="flex h-10 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
          >
            <option value="">{ts("presetCustomOption")}</option>
            {cropPresets.map((preset) => (
              <option key={preset.id} value={preset.id}>
                {preset.name}
              </option>
            ))}
          </select>
        </FormField>

        {selectedPreset ? (
          <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3 text-xs">
            <div className="font-semibold text-(--lg-ink-primary)">
              {ts("presetPreviewTitle")}
            </div>
            <div className="tabular-data mt-1 flex flex-wrap gap-x-4 gap-y-1 text-(--lg-ink-secondary)">
              <span>
                Kc: {selectedPreset.kc_ini.toFixed(2)} / {selectedPreset.kc_mid.toFixed(2)} /{" "}
                {selectedPreset.kc_end.toFixed(2)}
              </span>
              <span>
                Tbase–Tupper: {selectedPreset.base_temp_c}°C–{selectedPreset.upper_temp_c}°C
              </span>
            </div>
            <p className="mt-1.5 text-[11px] text-(--lg-ink-muted)">
              {selectedPreset.source_citation}
            </p>
          </div>
        ) : null}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <FormField label={ts("cropNameLabel")} htmlFor="season-crop-input" required>
            <Input
              id="season-crop-input"
              value={cropName}
              onChange={(e) => setCropName(e.target.value)}
              placeholder={ts("cropNamePlaceholder")}
              required
            />
          </FormField>

          <FormField label={ts("varietyLabel")} htmlFor="season-variety-input">
            <Input
              id="season-variety-input"
              value={variety}
              onChange={(e) => setVariety(e.target.value)}
              placeholder={ts("varietyPlaceholder")}
            />
          </FormField>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <FormField label={ts("sowingDateLabel")} htmlFor="season-sowing-input">
            <Input
              id="season-sowing-input"
              type="date"
              value={sowingDate}
              onChange={(e) => setSowingDate(e.target.value)}
            />
          </FormField>

          <FormField label={ts("harvestDateLabel")} htmlFor="season-harvest-input">
            <Input
              id="season-harvest-input"
              type="date"
              value={expectedHarvestDate}
              onChange={(e) => setExpectedHarvestDate(e.target.value)}
            />
          </FormField>
        </div>

        <FormField label={ts("irrigationLabel")} htmlFor="season-irrigation-select">
          <select
            id="season-irrigation-select"
            value={irrigationMethod}
            onChange={(e) => setIrrigationMethod(e.target.value as IrrigationMethod)}
            className="flex h-10 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
          >
            {IRRIGATION_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {ts(`irrigationMethods.${opt}`)}
              </option>
            ))}
          </select>
        </FormField>

        <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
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
            disabled={submitting || !cropName.trim()}
          >
            {submitting ? ts("savingButton") : ts("saveButton")}
          </Button>
        </div>
      </form>
    </DialogPrimitive.Content>
  );
}

export function SeasonFormDialog({
  open,
  onOpenChange,
  parcelId,
  defaultSeasonYear,
  editingSeason,
  cropPresets,
  onSaved,
}: SeasonFormDialogProps) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        {open ? (
          <>
            <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
            <SeasonFormBody
              key={editingSeason?.id ?? `new-${defaultSeasonYear}`}
              onOpenChange={onOpenChange}
              parcelId={parcelId}
              defaultSeasonYear={defaultSeasonYear}
              editingSeason={editingSeason}
              cropPresets={cropPresets}
              onSaved={onSaved}
            />
          </>
        ) : null}
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
