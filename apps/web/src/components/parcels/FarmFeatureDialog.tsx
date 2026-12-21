// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { MapPin, Minus, Pentagon, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type FarmFeatureCategory,
  type FarmFeatureSummary,
} from "@/lib/api/client";
import type { DrawnGeoJsonGeometry } from "@/components/map/FarmLivingMap";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface FeatureGeometryPickerDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onChooseGeometryType: (geomType: "Point" | "LineString" | "Polygon") => void;
}

export function FeatureGeometryPickerDialog({
  open,
  onOpenChange,
  onChooseGeometryType,
}: FeatureGeometryPickerDialogProps) {
  const tf = useTranslations("features");
  const tc = useTranslations("common");

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
        <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] w-[calc(100%-2rem)] max-w-sm -translate-x-1/2 -translate-y-1/2 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none">
          <div className="flex items-start justify-between gap-3">
            <div>
              <DialogPrimitive.Title className="font-display text-base font-semibold tracking-[-0.01em]">
                {tf("chooseGeometryTitle")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Description className="mt-1 text-xs leading-relaxed text-(--lg-ink-secondary)">
                {tf("chooseGeometrySubtitle")}
              </DialogPrimitive.Description>
            </div>
            <DialogPrimitive.Close
              aria-label={tc("close")}
              className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} />
            </DialogPrimitive.Close>
          </div>

          <div className="mt-4 space-y-2">
            <button
              type="button"
              onClick={() => {
                onOpenChange(false);
                onChooseGeometryType("Point");
              }}
              className="flex min-h-11 w-full items-center gap-3 rounded-[10px] border border-(--lg-border) bg-(--lg-surface) px-3.5 py-2.5 text-left text-xs font-medium text-(--lg-ink-primary) transition-colors hover:bg-(--lg-surface-muted)"
            >
              <MapPin className="h-4 w-4 shrink-0 text-(--lg-pine)" strokeWidth={1.75} />
              <span>{tf("modePoint")}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                onOpenChange(false);
                onChooseGeometryType("LineString");
              }}
              className="flex min-h-11 w-full items-center gap-3 rounded-[10px] border border-(--lg-border) bg-(--lg-surface) px-3.5 py-2.5 text-left text-xs font-medium text-(--lg-ink-primary) transition-colors hover:bg-(--lg-surface-muted)"
            >
              <Minus className="h-4 w-4 shrink-0 text-(--lg-pine)" strokeWidth={1.75} />
              <span>{tf("modeLine")}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                onOpenChange(false);
                onChooseGeometryType("Polygon");
              }}
              className="flex min-h-11 w-full items-center gap-3 rounded-[10px] border border-(--lg-border) bg-(--lg-surface) px-3.5 py-2.5 text-left text-xs font-medium text-(--lg-ink-primary) transition-colors hover:bg-(--lg-surface-muted)"
            >
              <Pentagon className="h-4 w-4 shrink-0 text-(--lg-pine)" strokeWidth={1.75} />
              <span>{tf("modePolygon")}</span>
            </button>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

export interface SaveFarmFeatureDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  farmId: string;
  geometry: DrawnGeoJsonGeometry | null;
  onSaved: (feature: FarmFeatureSummary) => void;
}

const FEATURE_CATEGORIES: FarmFeatureCategory[] = [
  "bore_well",
  "irrigation_pipe",
  "drain",
  "gate",
  "storage_shed",
  "access_track",
  "power_hazard",
  "other",
];

function SaveFarmFeatureForm({
  onOpenChange,
  farmId,
  geometry,
  onSaved,
}: Omit<SaveFarmFeatureDialogProps, "open">) {
  const tf = useTranslations("features");
  const tc = useTranslations("common");

  const defaultCat: FarmFeatureCategory =
    geometry?.type === "LineString"
      ? "access_track"
      : geometry?.type === "Polygon"
        ? "storage_shed"
        : "bore_well";

  const [name, setName] = React.useState("");
  const [category, setCategory] = React.useState<FarmFeatureCategory>(defaultCat);
  const [notes, setNotes] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!geometry || !name.trim()) return;
    setSubmitting(true);
    setErrorMsg(null);

    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/features", {
        params: { path: { farm_id: farmId } },
        body: {
          name: name.trim(),
          category,
          geometry: {
            type: geometry.type,
            coordinates: geometry.coordinates,
          },
          notes: notes.trim() || null,
        },
      });
      if (res.data) {
        onSaved(res.data);
        onOpenChange(false);
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, tf("saveSubmit")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, tf("saveSubmit")));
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
        <DialogPrimitive.Title className="font-display text-base font-semibold tracking-[-0.01em]">
          {tf("saveTitle")}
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

        <FormField label={tf("nameLabel")} htmlFor="feature-save-name" required>
          <Input
            id="feature-save-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={tf("namePlaceholder")}
            required
            autoFocus
          />
        </FormField>

        <FormField label={tf("categoryLabel")} htmlFor="feature-save-category">
          <select
            id="feature-save-category"
            value={category}
            onChange={(e) => setCategory(e.target.value as FarmFeatureCategory)}
            className="flex h-10 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
          >
            {FEATURE_CATEGORIES.map((cat) => (
              <option key={cat} value={cat}>
                {tf(`categories.${cat}`)}
              </option>
            ))}
          </select>
        </FormField>

        <FormField label={tf("notesLabel")} htmlFor="feature-save-notes">
          <Input
            id="feature-save-notes"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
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
            disabled={submitting || !name.trim() || !geometry}
          >
            {submitting ? tf("savingSubmit") : tf("saveSubmit")}
          </Button>
        </div>
      </form>
    </DialogPrimitive.Content>
  );
}

export function SaveFarmFeatureDialog({
  open,
  onOpenChange,
  farmId,
  geometry,
  onSaved,
}: SaveFarmFeatureDialogProps) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        {open ? (
          <>
            <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
            <SaveFarmFeatureForm
              key={geometry?.type ?? "none"}
              onOpenChange={onOpenChange}
              farmId={farmId}
              geometry={geometry}
              onSaved={onSaved}
            />
          </>
        ) : null}
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
