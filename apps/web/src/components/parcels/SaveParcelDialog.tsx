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
  type ParcelSummary,
} from "@/lib/api/client";
import type { DrawnGeoJsonGeometry } from "@/components/map/FarmLivingMap";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface SaveParcelDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  farmId: string;
  seasonYear: number;
  geometry: DrawnGeoJsonGeometry | null;
  cropPresets: CropPresetSummary[];
  onSaved: (parcel: ParcelSummary) => void;
}

function SaveParcelForm({
  onOpenChange,
  farmId,
  seasonYear,
  geometry,
  cropPresets,
  onSaved,
}: Omit<SaveParcelDialogProps, "open">) {
  const tp = useTranslations("parcels");
  const tc = useTranslations("common");

  const [name, setName] = React.useState("");
  const [parcelCode, setParcelCode] = React.useState("");
  const [cropPresetId, setCropPresetId] = React.useState("");
  const [sowingDate, setSowingDate] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!geometry || !name.trim()) return;

    setSubmitting(true);
    setErrorMsg(null);

    const selectedPreset = cropPresets.find((p) => p.id === cropPresetId) ?? null;
    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/parcels", {
        params: { path: { farm_id: farmId } },
        body: {
          name: name.trim(),
          parcel_code: parcelCode.trim() ? parcelCode.trim() : null,
          status: "active",
          boundary: {
            type: "Polygon",
            coordinates: geometry.coordinates,
          },
          initial_season: selectedPreset
            ? {
                season_year: seasonYear,
                crop_name: selectedPreset.name,
                crop_preset_id: selectedPreset.id,
                sowing_date: sowingDate || null,
                irrigation_method: "rainfed",
                status: "active",
              }
            : null,
        },
      });

      if (res.data) {
        onSaved(res.data);
        onOpenChange(false);
        return;
      }

      setErrorMsg(extractErrorMessage(res.error, tp("saveParcelSubmit")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, tp("saveParcelSubmit")));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <DialogPrimitive.Content
      onEscapeKeyDown={(e) => submitting && e.preventDefault()}
      onPointerDownOutside={(e) => submitting && e.preventDefault()}
      className="fixed top-1/2 left-1/2 z-[55] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <DialogPrimitive.Title className="font-display text-base font-semibold tracking-[-0.01em]">
            {tp("saveDialogTitle")}
          </DialogPrimitive.Title>
          <DialogPrimitive.Description className="mt-1 text-xs leading-relaxed text-(--lg-ink-secondary)">
            {tp("saveDialogSubtitle")}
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

      <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-3.5">
        {errorMsg ? <InlineAlert variant="error">{errorMsg}</InlineAlert> : null}

        <FormField label={tp("nameLabel")} htmlFor="parcel-save-name" required>
          <Input
            id="parcel-save-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={tp("namePlaceholder")}
            required
            autoFocus
          />
        </FormField>

        <FormField label={tp("codeOptionalLabel")} htmlFor="parcel-save-code">
          <Input
            id="parcel-save-code"
            value={parcelCode}
            onChange={(e) => setParcelCode(e.target.value)}
            placeholder={tp("codePlaceholder")}
            maxLength={32}
          />
        </FormField>

        <FormField label={tp("cropPresetOptionalLabel")} htmlFor="parcel-save-preset">
          <select
            id="parcel-save-preset"
            value={cropPresetId}
            onChange={(e) => setCropPresetId(e.target.value)}
            className="flex h-10 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
          >
            <option value="">{tp("cropPresetNoneOption")}</option>
            {cropPresets.map((preset) => (
              <option key={preset.id} value={preset.id}>
                {preset.name} (Kc {preset.kc_mid.toFixed(2)})
              </option>
            ))}
          </select>
        </FormField>

        {cropPresetId ? (
          <FormField label={tp("sowingDateOptionalLabel")} htmlFor="parcel-save-sowing">
            <Input
              id="parcel-save-sowing"
              type="date"
              value={sowingDate}
              onChange={(e) => setSowingDate(e.target.value)}
            />
          </FormField>
        ) : null}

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
            disabled={submitting || !name.trim() || !geometry}
          >
            {submitting ? tp("savingParcelSubmit") : tp("saveParcelSubmit")}
          </Button>
        </div>
      </form>
    </DialogPrimitive.Content>
  );
}

export function SaveParcelDialog({
  open,
  onOpenChange,
  farmId,
  seasonYear,
  geometry,
  cropPresets,
  onSaved,
}: SaveParcelDialogProps) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        {open ? (
          <>
            <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
            <SaveParcelForm
              onOpenChange={onOpenChange}
              farmId={farmId}
              seasonYear={seasonYear}
              geometry={geometry}
              cropPresets={cropPresets}
              onSaved={onSaved}
            />
          </>
        ) : null}
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
