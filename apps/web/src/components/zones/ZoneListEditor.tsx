// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { Merge, Pencil, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ManagementZoneItem,
  type ZoneMapDetailResponse,
} from "@/lib/api/client";
import { DAYLIGHT_ZONE_SWATCHES } from "@/lib/map/cartography";
import { formatArea, type PreferredUnitSystem } from "@/lib/map/units";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface ZoneListEditorProps {
  zoneMapId: string;
  zones: ManagementZoneItem[];
  primaryIndex: string;
  preferredUnits: PreferredUnitSystem;
  canWriteOperations: boolean;
  highlightedZoneId: string | null;
  onHoverZone: (zoneId: string | null) => void;
  onSelectZone: (zoneId: string) => void;
  onZoneMapUpdated: (detail: ZoneMapDetailResponse) => void;
}

function EditZoneDialog({
  zoneMapId,
  zone,
  open,
  onOpenChange,
  onSaved,
}: {
  zoneMapId: string;
  zone: ManagementZoneItem;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSaved: (detail: ZoneMapDetailResponse) => void;
}) {
  const te = useTranslations("zoneEditor");
  const tc = useTranslations("common");

  const [label, setLabel] = React.useState(zone.label);
  const [colorHex, setColorHex] = React.useState(zone.color_hex);
  const [notes, setNotes] = React.useState(zone.notes ?? "");
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!label.trim()) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.PATCH("/api/v1/zone-maps/{zone_map_id}/zones/{zone_id}", {
        params: { path: { zone_map_id: zoneMapId, zone_id: zone.id } },
        body: {
          label: label.trim(),
          color_hex: colorHex,
          notes: notes.trim() ? notes.trim() : null,
        },
      });
      if (res.data) {
        onSaved(res.data);
        onOpenChange(false);
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, te("editErrorFallback")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, te("editErrorFallback")));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
        <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] max-h-[90vh] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none">
          <div className="flex items-start justify-between gap-3">
            <div>
              <DialogPrimitive.Title className="font-display text-base font-semibold">
                {te("editDialogTitle", { code: zone.zone_code })}
              </DialogPrimitive.Title>
              <DialogPrimitive.Description className="mt-1 text-xs text-(--lg-ink-secondary)">
                {te("editDialogSubtitle")}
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

            <FormField label={te("labelInput")} htmlFor="zone-edit-label" required>
              <Input
                id="zone-edit-label"
                value={label}
                onChange={(e) => setLabel(e.target.value)}
                maxLength={80}
                required
              />
            </FormField>

            <div>
              <div className="mb-1.5 text-xs font-medium text-(--lg-ink-primary)">
                {te("colorInput")}
              </div>
              <div className="flex flex-wrap gap-2">
                {DAYLIGHT_ZONE_SWATCHES.map((hex) => {
                  const selected = colorHex.toUpperCase() === hex;
                  return (
                    <button
                      key={hex}
                      type="button"
                      aria-label={`Color ${hex}`}
                      aria-pressed={selected}
                      onClick={() => setColorHex(hex)}
                      style={{ backgroundColor: hex }}
                      className={cn(
                        "h-7 w-7 rounded-[6px] border transition-transform duration-150",
                        selected
                          ? "scale-105 border-(--lg-ink-primary) ring-2 ring-(--lg-pine) ring-offset-1"
                          : "border-[rgba(20,28,22,0.25)]",
                      )}
                    />
                  );
                })}
              </div>
            </div>

            <FormField label={te("notesInput")} htmlFor="zone-edit-notes">
              <textarea
                id="zone-edit-notes"
                rows={3}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder={te("notesPlaceholder")}
                className="w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 py-2 text-xs text-(--lg-ink-primary) placeholder:text-(--lg-ink-muted) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine)"
              />
            </FormField>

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
                {submitting ? te("savingButton") : te("saveButton")}
              </Button>
            </div>
          </form>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

function MergeZonesDialog({
  zoneMapId,
  zones,
  preferredUnits,
  open,
  onOpenChange,
  onMerged,
}: {
  zoneMapId: string;
  zones: ManagementZoneItem[];
  preferredUnits: PreferredUnitSystem;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onMerged: (detail: ZoneMapDetailResponse) => void;
}) {
  const te = useTranslations("zoneEditor");
  const tc = useTranslations("common");

  const [sourceZoneId, setSourceZoneId] = React.useState(zones[0]?.id ?? "");
  const [targetZoneId, setTargetZoneId] = React.useState(zones[1]?.id ?? "");
  const [mergedLabel, setMergedLabel] = React.useState("");
  const [mergedColorHex, setMergedColorHex] = React.useState(
    zones[1]?.color_hex ?? DAYLIGHT_ZONE_SWATCHES[2]!,
  );
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  const sourceZone = zones.find((z) => z.id === sourceZoneId) ?? null;
  const targetZone = zones.find((z) => z.id === targetZoneId) ?? null;
  const sameZone = Boolean(sourceZoneId && targetZoneId && sourceZoneId === targetZoneId);

  async function handleMerge(event: React.FormEvent) {
    event.preventDefault();
    if (!sourceZoneId || !targetZoneId || sameZone) {
      setErrorMsg(te("sameZoneError"));
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.POST("/api/v1/zone-maps/{zone_map_id}/merge-zones", {
        params: { path: { zone_map_id: zoneMapId } },
        body: {
          source_zone_id: sourceZoneId,
          target_zone_id: targetZoneId,
          merged_label: mergedLabel.trim() ? mergedLabel.trim() : null,
          merged_color_hex: mergedColorHex,
        },
      });
      if (res.data) {
        onMerged(res.data);
        onOpenChange(false);
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, te("mergeErrorFallback")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, te("mergeErrorFallback")));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
        <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] max-h-[90vh] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none">
          <div className="flex items-start justify-between gap-3">
            <div>
              <DialogPrimitive.Title className="font-display text-base font-semibold">
                {te("mergeDialogTitle")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Description className="mt-1 text-xs leading-relaxed text-(--lg-ink-secondary)">
                {te("mergeDialogSubtitle")}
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

          <form onSubmit={(e) => void handleMerge(e)} className="mt-4 space-y-3.5">
            {errorMsg ? <InlineAlert variant="error">{errorMsg}</InlineAlert> : null}

            <FormField label={te("sourceZoneLabel")} htmlFor="merge-source-zone">
              <select
                id="merge-source-zone"
                value={sourceZoneId}
                onChange={(e) => setSourceZoneId(e.target.value)}
                className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs text-(--lg-ink-primary)"
              >
                {zones.map((z) => (
                  <option key={z.id} value={z.id}>
                    {z.zone_code} · {z.label} ({z.area_ha.toFixed(2)} ha)
                  </option>
                ))}
              </select>
            </FormField>

            <FormField label={te("targetZoneLabel")} htmlFor="merge-target-zone">
              <select
                id="merge-target-zone"
                value={targetZoneId}
                onChange={(e) => {
                  const nextId = e.target.value;
                  setTargetZoneId(nextId);
                  const found = zones.find((z) => z.id === nextId);
                  if (found) setMergedColorHex(found.color_hex);
                }}
                className="flex h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs text-(--lg-ink-primary)"
              >
                {zones.map((z) => (
                  <option key={z.id} value={z.id}>
                    {z.zone_code} · {z.label} ({z.area_ha.toFixed(2)} ha)
                  </option>
                ))}
              </select>
            </FormField>

            {sameZone ? (
              <InlineAlert variant="error">{te("sameZoneError")}</InlineAlert>
            ) : sourceZone && targetZone ? (
              <div className="tabular-data max-w-full min-w-0 overflow-x-auto rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3 py-2 text-xs font-medium text-(--lg-ink-primary)">
                {te("previewCombinedLabel", {
                  area: formatArea(sourceZone.area_ha + targetZone.area_ha, preferredUnits),
                  pct: (sourceZone.area_pct + targetZone.area_pct).toFixed(1),
                })}
              </div>
            ) : null}

            <FormField label={te("mergedLabelInput")} htmlFor="merge-label-input">
              <Input
                id="merge-label-input"
                value={mergedLabel}
                onChange={(e) => setMergedLabel(e.target.value)}
                placeholder={targetZone?.label ?? ""}
                maxLength={80}
              />
            </FormField>

            <div>
              <div className="mb-1.5 text-xs font-medium text-(--lg-ink-primary)">
                {te("mergedColorInput")}
              </div>
              <div className="flex flex-wrap gap-2">
                {DAYLIGHT_ZONE_SWATCHES.map((hex) => {
                  const selected = mergedColorHex.toUpperCase() === hex;
                  return (
                    <button
                      key={hex}
                      type="button"
                      aria-label={`Merged color ${hex}`}
                      aria-pressed={selected}
                      onClick={() => setMergedColorHex(hex)}
                      style={{ backgroundColor: hex }}
                      className={cn(
                        "h-6 w-6 rounded-[6px] border",
                        selected
                          ? "border-(--lg-ink-primary) ring-2 ring-(--lg-pine) ring-offset-1"
                          : "border-[rgba(20,28,22,0.25)]",
                      )}
                    />
                  );
                })}
              </div>
            </div>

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
              <Button type="submit" variant="primary" size="sm" disabled={submitting || sameZone}>
                {submitting ? te("mergingSubmitButton") : te("mergeSubmitButton")}
              </Button>
            </div>
          </form>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

export function ZoneListEditor({
  zoneMapId,
  zones,
  primaryIndex,
  preferredUnits,
  canWriteOperations,
  highlightedZoneId,
  onHoverZone,
  onSelectZone,
  onZoneMapUpdated,
}: ZoneListEditorProps) {
  const te = useTranslations("zoneEditor");
  const tz = useTranslations("zones");
  const [editingZone, setEditingZone] = React.useState<ManagementZoneItem | null>(null);
  const [mergeOpen, setMergeOpen] = React.useState(false);

  const canMerge = canWriteOperations && zones.length > 2;

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="font-display text-xs font-semibold text-(--lg-ink-primary)">
          {te("zonesHeading", { count: zones.length })}
        </div>

        {canWriteOperations ? (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={!canMerge}
            title={!canMerge ? te("minTwoError") : undefined}
            onClick={() => setMergeOpen(true)}
            className="h-7 px-2.5 text-[11px]"
          >
            <Merge className="h-3 w-3 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            {te("mergeTwoButton")}
          </Button>
        ) : null}
      </div>

      <div className="max-w-full min-w-0 overflow-x-auto divide-y divide-(--lg-border) rounded-[12px] border border-(--lg-border) bg-(--lg-surface)">
        {zones.map((zone) => {
          const highlighted = highlightedZoneId === zone.id;
          return (
            <div
              key={zone.id}
              data-testid={`zone-row-${zone.zone_code}`}
              onMouseEnter={() => onHoverZone(zone.id)}
              onMouseLeave={() => onHoverZone(null)}
              onClick={() => onSelectZone(zone.id)}
              className={cn(
                "cursor-pointer px-3 py-2.5 text-xs transition-colors duration-150",
                highlighted ? "bg-(--lg-pine-soft)" : "hover:bg-(--lg-canvas)",
              )}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex min-w-0 items-start gap-2">
                  <span
                    aria-hidden="true"
                    style={{ backgroundColor: zone.color_hex }}
                    className="mt-0.5 h-3.5 w-3.5 shrink-0 rounded-[4px] border border-[rgba(20,28,22,0.25)]"
                  />
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                        {zone.zone_code}
                      </span>
                      <span className="truncate font-medium text-(--lg-ink-primary)">
                        {zone.label}
                      </span>
                      {zone.is_user_edited ? (
                        <Badge variant="neutral" className="px-1.5 py-0 text-[10px]">
                          {tz("editedBadge")}
                        </Badge>
                      ) : null}
                    </div>

                    <div className="tabular-data mt-1 flex flex-wrap gap-x-2.5 gap-y-0.5 text-[11px] text-(--lg-ink-secondary)">
                      <span>
                        {formatArea(zone.area_ha, preferredUnits)} ({zone.area_pct.toFixed(1)}%)
                      </span>
                      {zone.primary_index_mean !== null && zone.primary_index_mean !== undefined ? (
                        <span>
                          {primaryIndex.toUpperCase()}{" "}
                          {zone.primary_index_mean.toFixed(3)}
                          {zone.primary_index_std !== null && zone.primary_index_std !== undefined
                            ? ` +- ${zone.primary_index_std.toFixed(3)}`
                            : ""}
                        </span>
                      ) : null}
                    </div>

                    {zone.primary_index_p10 !== null &&
                    zone.primary_index_p10 !== undefined &&
                    zone.primary_index_p90 !== null &&
                    zone.primary_index_p90 !== undefined ? (
                      <div className="tabular-data mt-0.5 text-[10px] text-(--lg-ink-muted)">
                        {te("spreadLabel", {
                          p10: zone.primary_index_p10.toFixed(2),
                          p90: zone.primary_index_p90.toFixed(2),
                        })}
                      </div>
                    ) : null}

                    {zone.merged_from_codes && zone.merged_from_codes.length > 1 ? (
                      <div className="tabular-data mt-0.5 text-[10px] text-(--lg-ink-muted)">
                        {te("mergedFromBadge", {
                          codes: zone.merged_from_codes.join(" + "),
                        })}
                      </div>
                    ) : null}

                    {zone.notes ? (
                      <p className="mt-1 text-[11px] leading-snug text-(--lg-ink-secondary)">
                        {zone.notes}
                      </p>
                    ) : null}
                  </div>
                </div>

                {canWriteOperations ? (
                  <button
                    type="button"
                    aria-label={`${te("editButton")} ${zone.zone_code}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      setEditingZone(zone);
                    }}
                    className="inline-flex h-7 shrink-0 items-center gap-1 rounded-[6px] border border-(--lg-border) bg-(--lg-surface) px-2 text-[11px] font-medium text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)"
                  >
                    <Pencil className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                    <span>{te("editButton")}</span>
                  </button>
                ) : null}
              </div>
            </div>
          );
        })}
      </div>

      {editingZone ? (
        <EditZoneDialog
          key={editingZone.id}
          zoneMapId={zoneMapId}
          zone={editingZone}
          open={Boolean(editingZone)}
          onOpenChange={(open) => !open && setEditingZone(null)}
          onSaved={onZoneMapUpdated}
        />
      ) : null}

      {mergeOpen ? (
        <MergeZonesDialog
          key={`merge-${zoneMapId}-${zones.length}`}
          zoneMapId={zoneMapId}
          zones={zones}
          preferredUnits={preferredUnits}
          open={mergeOpen}
          onOpenChange={setMergeOpen}
          onMerged={onZoneMapUpdated}
        />
      ) : null}
    </div>
  );
}
