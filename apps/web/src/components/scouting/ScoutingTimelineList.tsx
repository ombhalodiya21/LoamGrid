// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { AlertTriangle, Clock, Pencil, RotateCcw, ShieldCheck, Trash2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import type {
  FieldEventCategory,
  FieldEventItem,
  FieldEventSeverity,
  LocationSource,
} from "@/lib/api/client";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import type {
  CreateFieldEventPayload,
  PendingAttachmentRecord,
  PendingCreateOp,
  PendingEditOp,
  UpdateFieldEventPayload,
} from "@/lib/pwa/offline-db";
import type { MergedTimelineItem } from "@/lib/pwa/use-offline-scouting";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { GpsAccuracyBadge } from "@/components/scouting/GpsAccuracyBadge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

const EDIT_CATEGORIES: readonly FieldEventCategory[] = [
  "scouting",
  "pest_disease",
  "water_irrigation",
  "crop_stage",
  "soil_observation",
  "damage_weather",
  "maintenance",
  "general_note",
];

const EDIT_SEVERITIES: readonly FieldEventSeverity[] = [
  "info",
  "low",
  "moderate",
  "high",
];

function PendingAttachmentChip({
  att,
  pendingLabel,
}: {
  att: PendingAttachmentRecord;
  pendingLabel: string;
}) {
  const [previewUrl, setPreviewUrl] = React.useState<string>("");

  React.useEffect(() => {
    if (typeof URL.createObjectURL !== "function") {
      return undefined;
    }
    let active = true;
    const url = URL.createObjectURL(att.blob);
    queueMicrotask(() => {
      if (active) {
        setPreviewUrl(url);
      }
    });
    return () => {
      active = false;
      if (url.startsWith("blob:")) {
        URL.revokeObjectURL(url);
      }
    };
  }, [att.blob]);

  return (
    <div className="flex items-center gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-surface) p-1.5 text-[11px] text-(--lg-ink-secondary)">
      {previewUrl ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={previewUrl}
          alt={att.filename}
          className="h-9 w-9 shrink-0 rounded-[5px] border border-(--lg-border) object-cover"
        />
      ) : null}
      <span className="max-w-[180px] truncate">
        {att.filename} · {pendingLabel}
      </span>
    </div>
  );
}

export interface ScoutingTimelineListProps {
  items: MergedTimelineItem[];
  provenance: ProvenanceEnvelope | null;
  canWriteOperations: boolean;
  onEditEvent: (event: FieldEventItem, patch: UpdateFieldEventPayload) => Promise<void>;
  onRetryPendingCreate?: (
    op: PendingCreateOp,
    updates: Partial<
      Pick<
        CreateFieldEventPayload,
        "title" | "category" | "severity" | "notes" | "longitude" | "latitude" | "location_source"
      >
    >,
  ) => Promise<void>;
  onRetryPendingEdit?: (op: PendingEditOp, patchUpdates: UpdateFieldEventPayload) => Promise<void>;
  onDiscardPendingEdit?: (op: PendingEditOp) => Promise<void>;
  onArchiveSynced: (eventId: string) => Promise<boolean>;
  onDiscardPending: (op: PendingCreateOp) => Promise<void>;
  onGetCleanUrl: (attachmentId: string) => Promise<string | null>;
}

export function ScoutingTimelineList({
  items,
  provenance,
  canWriteOperations,
  onEditEvent,
  onRetryPendingCreate,
  onRetryPendingEdit,
  onDiscardPendingEdit,
  onArchiveSynced,
  onDiscardPending,
  onGetCleanUrl,
}: ScoutingTimelineListProps) {
  const ts = useTranslations("scouting");
  const toff = useTranslations("offline");
  const tatt = useTranslations("attachments");
  const tc = useTranslations("common");

  const [editingEvent, setEditingEvent] = React.useState<FieldEventItem | null>(null);
  const [editingPendingCreate, setEditingPendingCreate] = React.useState<PendingCreateOp | null>(null);
  const [editingPendingEdit, setEditingPendingEdit] = React.useState<PendingEditOp | null>(null);
  const [editTitle, setEditTitle] = React.useState("");
  const [editCategory, setEditCategory] = React.useState<FieldEventCategory>("scouting");
  const [editSeverity, setEditSeverity] = React.useState<FieldEventSeverity>("info");
  const [editNotes, setEditNotes] = React.useState("");
  const [editLongitude, setEditLongitude] = React.useState("");
  const [editLatitude, setEditLatitude] = React.useState("");
  const [savingEdit, setSavingEdit] = React.useState(false);

  const [archivingEvent, setArchivingEvent] = React.useState<FieldEventItem | null>(null);
  const [archiveBusy, setArchiveBusy] = React.useState(false);

  const [lightboxUrl, setLightboxUrl] = React.useState<string | null>(null);
  const [lightboxLoading, setLightboxLoading] = React.useState(false);

  function openEditDialog(ev: FieldEventItem) {
    setEditingPendingCreate(null);
    setEditingPendingEdit(null);
    setEditingEvent(ev);
    setEditTitle(ev.title);
    setEditCategory(ev.category);
    setEditSeverity(ev.severity);
    setEditNotes(ev.notes ?? "");
  }

  function openPendingCreateEditDialog(op: PendingCreateOp) {
    setEditingEvent(null);
    setEditingPendingEdit(null);
    setEditingPendingCreate(op);
    setEditTitle(op.payload.title);
    setEditCategory(op.payload.category);
    setEditSeverity(op.payload.severity);
    setEditNotes(op.payload.notes ?? "");
    setEditLongitude(op.payload.longitude.toFixed(6));
    setEditLatitude(op.payload.latitude.toFixed(6));
  }

  function openPendingEditRetryDialog(ev: FieldEventItem, op: PendingEditOp) {
    setEditingEvent(null);
    setEditingPendingCreate(null);
    setEditingPendingEdit(op);
    setEditTitle(op.patch.title ?? ev.title);
    setEditCategory(op.patch.category ?? ev.category);
    setEditSeverity(op.patch.severity ?? ev.severity);
    setEditNotes(op.patch.notes !== undefined ? (op.patch.notes ?? "") : (ev.notes ?? ""));
  }

  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!editTitle.trim()) return;
    setSavingEdit(true);
    try {
      if (editingPendingCreate && onRetryPendingCreate) {
        const lonNum = Number(editLongitude);
        const latNum = Number(editLatitude);
        const coordsValid = Number.isFinite(lonNum) && Number.isFinite(latNum);
        const coordsChanged =
          coordsValid &&
          (Math.abs(lonNum - editingPendingCreate.payload.longitude) > 1e-7 ||
            Math.abs(latNum - editingPendingCreate.payload.latitude) > 1e-7);
        const nextSource: LocationSource = coordsChanged
          ? "map_pin"
          : editingPendingCreate.payload.location_source;
        await onRetryPendingCreate(editingPendingCreate, {
          title: editTitle.trim(),
          category: editCategory,
          severity: editSeverity,
          notes: editNotes.trim() || null,
          ...(coordsValid ? { longitude: lonNum, latitude: latNum, location_source: nextSource } : {}),
        });
        setEditingPendingCreate(null);
      } else if (editingPendingEdit && onRetryPendingEdit) {
        await onRetryPendingEdit(editingPendingEdit, {
          title: editTitle.trim(),
          category: editCategory,
          severity: editSeverity,
          notes: editNotes.trim() || null,
        });
        setEditingPendingEdit(null);
      } else if (editingEvent) {
        await onEditEvent(editingEvent, {
          title: editTitle.trim(),
          category: editCategory,
          severity: editSeverity,
          notes: editNotes.trim() || null,
        });
        setEditingEvent(null);
      }
    } finally {
      setSavingEdit(false);
    }
  }

  async function handleConfirmArchive() {
    if (!archivingEvent) return;
    setArchiveBusy(true);
    try {
      await onArchiveSynced(archivingEvent.id);
      setArchivingEvent(null);
    } finally {
      setArchiveBusy(false);
    }
  }

  async function handleOpenPhoto(attachmentId: string) {
    setLightboxLoading(true);
    setLightboxUrl(null);
    try {
      const url = await onGetCleanUrl(attachmentId);
      if (url) {
        setLightboxUrl(url);
      }
    } finally {
      setLightboxLoading(false);
    }
  }

  if (items.length === 0) {
    return (
      <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-5 text-xs">
        <div className="font-display text-sm font-semibold text-(--lg-ink-primary)">
          {ts("emptyTitle")}
        </div>
        <p className="mt-1 leading-relaxed text-(--lg-ink-secondary)">{ts("emptyBody")}</p>
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)">
      <div className="border-b border-(--lg-border) px-4 py-3">
        <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
          {ts("timelineTitle")}
        </h3>
        <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{ts("timelineSubtitle")}</p>
      </div>

      <div className="divide-y divide-(--lg-border)">
        {items.map((entry) => {
          if (entry.kind === "pending_create") {
            const { op, attachments } = entry;
            const needsAttention = (op.status ?? "queued") === "needs_attention";
            return (
              <article
                key={entry.key}
                data-testid={`pending-event-${op.client_event_id}`}
                data-sync-status={op.status ?? "queued"}
                className={cn(
                  "space-y-2.5 p-4 text-xs",
                  needsAttention
                    ? "bg-(--lg-badge-inspect-bg)/20"
                    : "bg-(--lg-badge-provisional-bg)/25",
                )}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {needsAttention ? (
                      <span className="inline-flex items-center gap-1 rounded-full border border-(--lg-badge-inspect-border) bg-(--lg-badge-inspect-bg) px-2 py-0.5 text-[11px] font-semibold text-(--lg-badge-inspect-text)">
                        <AlertTriangle className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                        {toff("needsAttentionBadge")}
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-2 py-0.5 text-[11px] font-semibold text-(--lg-badge-provisional-text)">
                        <Clock className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                        {toff("pendingSyncBadge")}
                      </span>
                    )}
                    <span className="rounded-full border border-(--lg-border) bg-(--lg-surface) px-2 py-0.5 text-[11px] font-medium text-(--lg-ink-secondary)">
                      {ts(`categories.${op.payload.category}`)}
                    </span>
                    <GpsAccuracyBadge
                      accuracyM={op.payload.gps_accuracy_m}
                      locationSource={op.payload.location_source}
                    />
                  </div>
                  <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                    {op.payload.observed_at.slice(0, 16).replace("T", " ")} UTC
                  </span>
                </div>

                <div>
                  <h4 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
                    {op.payload.title}
                  </h4>
                  {op.payload.notes ? (
                    <p className="mt-1 whitespace-pre-wrap leading-relaxed text-(--lg-ink-secondary)">
                      {op.payload.notes}
                    </p>
                  ) : null}
                </div>

                {op.last_error ? (
                  <p className="rounded-[8px] border border-(--lg-badge-inspect-border) bg-(--lg-badge-inspect-bg)/50 px-2.5 py-1.5 text-[11px] text-(--lg-destructive)">
                    {op.last_error}
                  </p>
                ) : null}

                {attachments.length > 0 ? (
                  <div className="flex flex-wrap gap-2">
                    {attachments.map((att) => (
                      <PendingAttachmentChip
                        key={att.attachment_op_id}
                        att={att}
                        pendingLabel={tatt("pendingUpload")}
                      />
                    ))}
                  </div>
                ) : null}

                {canWriteOperations ? (
                  <div className="flex flex-wrap items-center justify-end gap-2">
                    {needsAttention && onRetryPendingCreate ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => openPendingCreateEditDialog(op)}
                        className="min-h-12"
                      >
                        <RotateCcw className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                        <span>{ts("editAndRetryButton")}</span>
                      </Button>
                    ) : null}
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => void onDiscardPending(op)}
                      className="min-h-12 text-(--lg-destructive)"
                    >
                      <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                      <span>{ts("discardButton")}</span>
                    </Button>
                  </div>
                ) : null}
              </article>
            );
          }

          const { event, pendingEdit } = entry;
          const displayTitle = pendingEdit?.patch.title ?? event.title;
          const displayNotes =
            pendingEdit?.patch.notes !== undefined ? pendingEdit.patch.notes : event.notes;
          const displayCategory = pendingEdit?.patch.category ?? event.category;
          const displaySeverity = pendingEdit?.patch.severity ?? event.severity;

          return (
            <article
              key={entry.key}
              data-testid={`synced-event-${event.id}`}
              className="space-y-2.5 p-4 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <EpistemicBadge badge="MEASURED" />
                  {pendingEdit ? (
                    (pendingEdit.status ?? "queued") === "needs_attention" ? (
                      <span className="inline-flex items-center gap-1 rounded-full border border-(--lg-badge-inspect-border) bg-(--lg-badge-inspect-bg) px-2 py-0.5 text-[11px] font-semibold text-(--lg-badge-inspect-text)">
                        <AlertTriangle className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                        {toff("needsAttentionBadge")}
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-2 py-0.5 text-[11px] font-semibold text-(--lg-badge-provisional-text)">
                        {toff("pendingEditBadge")}
                      </span>
                    )
                  ) : null}
                  <span className="rounded-full border border-(--lg-border) bg-(--lg-canvas) px-2 py-0.5 text-[11px] font-medium text-(--lg-ink-secondary)">
                    {ts(`categories.${displayCategory}`)}
                  </span>
                  <span
                    className={cn(
                      "rounded-full border px-2 py-0.5 text-[11px] font-medium",
                      displaySeverity === "high"
                        ? "border-(--lg-badge-inspect-border) bg-(--lg-badge-inspect-bg) text-(--lg-badge-inspect-text)"
                        : "border-(--lg-border) bg-(--lg-surface-muted) text-(--lg-ink-secondary)",
                    )}
                  >
                    {ts(`severities.${displaySeverity}`)}
                  </span>
                  <GpsAccuracyBadge
                    accuracyM={event.gps_accuracy_m}
                    locationSource={event.location_source}
                  />
                </div>

                <div className="tabular-data flex items-center gap-2 text-[11px] text-(--lg-ink-muted)">
                  <span>{ts("versionLabel", { version: event.version })}</span>
                  <span>{event.observed_at.slice(0, 16).replace("T", " ")} UTC</span>
                </div>
              </div>

              <div>
                <h4 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
                  {displayTitle}
                </h4>
                {displayNotes ? (
                  <p className="mt-1 whitespace-pre-wrap leading-relaxed text-(--lg-ink-secondary)">
                    {displayNotes}
                  </p>
                ) : null}
                <div className="tabular-data mt-1.5 flex flex-wrap items-center gap-2 text-[11px] text-(--lg-ink-muted)">
                  <span>
                    {event.latitude.toFixed(5)}, {event.longitude.toFixed(5)}
                  </span>
                  <span>
                    {event.within_parcel_boundary
                      ? ts("withinBoundaryTag")
                      : ts("withinBufferTag")}
                  </span>
                  {(event.tags ?? []).map((tag) => (
                    <span
                      key={tag}
                      className="rounded border border-(--lg-border) bg-(--lg-canvas) px-1.5 py-0.5"
                    >
                      #{tag}
                    </span>
                  ))}
                </div>
              </div>

              {pendingEdit && (pendingEdit.status ?? "queued") === "needs_attention" && pendingEdit.last_error ? (
                <p className="rounded-[8px] border border-(--lg-badge-inspect-border) bg-(--lg-badge-inspect-bg)/50 px-2.5 py-1.5 text-[11px] text-(--lg-destructive)">
                  {pendingEdit.last_error}
                </p>
              ) : null}

              {(event.attachments ?? []).length > 0 ? (
                <div className="flex flex-wrap gap-2 pt-1">
                  {(event.attachments ?? []).map((att) => (
                    <div
                      key={att.id}
                      className="flex items-center gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-1.5"
                    >
                      {att.status === "ready" && att.thumbnail_url ? (
                        <button
                          type="button"
                          onClick={() => void handleOpenPhoto(att.id)}
                          className="group relative h-14 w-14 overflow-hidden rounded-[6px] border border-(--lg-border)"
                        >
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img
                            src={att.thumbnail_url}
                            alt={att.original_filename}
                            className="h-full w-full object-cover"
                          />
                        </button>
                      ) : null}
                      <div className="space-y-0.5 pr-1 text-[11px]">
                        <div className="max-w-[140px] truncate font-medium text-(--lg-ink-primary)">
                          {att.original_filename}
                        </div>
                        {att.status === "processing_exif" ? (
                          <span className="inline-block rounded-full border border-(--lg-badge-provisional-border) bg-(--lg-badge-provisional-bg) px-1.5 py-0.5 text-[10px] font-medium text-(--lg-badge-provisional-text)">
                            {tatt("processingExif")}
                          </span>
                        ) : att.status === "ready" ? (
                          <span className="inline-flex items-center gap-1 text-[10px] font-medium text-(--lg-badge-measured-text)">
                            <ShieldCheck className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                            {tatt("readyExifStripped")}
                          </span>
                        ) : att.status === "rejected" ? (
                          <span className="text-[10px] font-medium text-(--lg-destructive)">
                            {tatt("rejected", { reason: att.rejection_reason ?? "invalid" })}
                          </span>
                        ) : (
                          <span className="text-[10px] text-(--lg-ink-muted)">
                            {tatt("pendingUpload")}
                          </span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              ) : null}

              {canWriteOperations ? (
                <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                  {pendingEdit && (pendingEdit.status ?? "queued") === "needs_attention" ? (
                    <>
                      {onRetryPendingEdit ? (
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => openPendingEditRetryDialog(event, pendingEdit)}
                          className="min-h-12"
                        >
                          <RotateCcw className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                          <span>{ts("editAndRetryButton")}</span>
                        </Button>
                      ) : null}
                      {onDiscardPendingEdit ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => void onDiscardPendingEdit(pendingEdit)}
                          className="min-h-12 text-(--lg-destructive)"
                        >
                          <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                          <span>{ts("discardButton")}</span>
                        </Button>
                      ) : null}
                    </>
                  ) : (
                    <>
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => openEditDialog(event)}
                        className="min-h-12"
                      >
                        <Pencil className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                        <span>{ts("editButton")}</span>
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setArchivingEvent(event)}
                        className="min-h-12 text-(--lg-destructive)"
                      >
                        <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                        <span>{ts("archiveButton")}</span>
                      </Button>
                    </>
                  )}
                </div>
              ) : null}
            </article>
          );
        })}
      </div>

      {provenance ? <ProvenanceStrip provenance={provenance} /> : null}

      {/* Edit / Retry Observation Dialog */}
      <DialogPrimitive.Root
        open={Boolean(editingEvent || editingPendingCreate || editingPendingEdit)}
        onOpenChange={(open) => {
          if (!savingEdit && !open) {
            setEditingEvent(null);
            setEditingPendingCreate(null);
            setEditingPendingEdit(null);
          }
        }}
      >
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
          <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-5 shadow-(--lg-overlay-shadow) outline-none">
            <div className="flex items-center justify-between gap-2">
              <DialogPrimitive.Title className="font-display text-base font-semibold text-(--lg-ink-primary)">
                {editingPendingCreate || editingPendingEdit
                  ? ts("editPendingDialogTitle")
                  : ts("editDialogTitle")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Close
                disabled={savingEdit}
                aria-label={tc("close")}
                className="inline-flex h-8 w-8 items-center justify-center rounded-[8px] border border-(--lg-border) text-(--lg-ink-secondary)"
              >
                <X className="h-4 w-4" strokeWidth={1.75} />
              </DialogPrimitive.Close>
            </div>

            <form onSubmit={(e) => void handleSaveEdit(e)} className="mt-4 space-y-3 text-xs">
              <div>
                <label className="block font-medium text-(--lg-ink-secondary)">
                  {ts("titleLabel")}
                </label>
                <Input
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  required
                  maxLength={140}
                  className="mt-1 min-h-12"
                />
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block font-medium text-(--lg-ink-secondary)">
                    {ts("categoryLabel")}
                  </label>
                  <select
                    value={editCategory}
                    onChange={(e) => setEditCategory(e.target.value as FieldEventCategory)}
                    className="mt-1 h-12 w-full rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                  >
                    {EDIT_CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {ts(`categories.${c}`)}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block font-medium text-(--lg-ink-secondary)">
                    {ts("severityLabel")}
                  </label>
                  <select
                    value={editSeverity}
                    onChange={(e) => setEditSeverity(e.target.value as FieldEventSeverity)}
                    className="mt-1 h-12 w-full rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                  >
                    {EDIT_SEVERITIES.map((s) => (
                      <option key={s} value={s}>
                        {ts(`severities.${s}`)}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {editingPendingCreate ? (
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block font-medium text-(--lg-ink-secondary)">
                      {ts("longitudeLabel")}
                    </label>
                    <Input
                      value={editLongitude}
                      onChange={(e) => setEditLongitude(e.target.value)}
                      className="tabular-data mt-1 min-h-12 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block font-medium text-(--lg-ink-secondary)">
                      {ts("latitudeLabel")}
                    </label>
                    <Input
                      value={editLatitude}
                      onChange={(e) => setEditLatitude(e.target.value)}
                      className="tabular-data mt-1 min-h-12 text-xs"
                    />
                  </div>
                </div>
              ) : null}

              <div>
                <label className="block font-medium text-(--lg-ink-secondary)">
                  {ts("notesLabel")}
                </label>
                <textarea
                  value={editNotes}
                  onChange={(e) => setEditNotes(e.target.value)}
                  rows={3}
                  maxLength={4000}
                  className="mt-1 w-full rounded-[8px] border border-(--lg-border) bg-(--lg-surface) p-2.5 text-xs text-(--lg-ink-primary)"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    setEditingEvent(null);
                    setEditingPendingCreate(null);
                    setEditingPendingEdit(null);
                  }}
                  className="min-h-12"
                >
                  {tc("cancel")}
                </Button>
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  disabled={savingEdit}
                  className="min-h-12"
                >
                  {savingEdit
                    ? ts("submittingButton")
                    : editingPendingCreate || editingPendingEdit
                      ? ts("editDialogRetry")
                      : ts("editDialogSave")}
                </Button>
              </div>
            </form>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>

      {/* Lightbox Modal for Clean EXIF-Stripped Image */}
      <DialogPrimitive.Root
        open={Boolean(lightboxUrl || lightboxLoading)}
        onOpenChange={(open) => {
          if (!open) {
            setLightboxUrl(null);
            setLightboxLoading(false);
          }
        }}
      >
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.45)]" />
          <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] w-[calc(100%-2rem)] max-w-2xl -translate-x-1/2 -translate-y-1/2 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-4 shadow-(--lg-overlay-shadow) outline-none">
            <div className="flex items-center justify-between gap-2 pb-3">
              <DialogPrimitive.Title className="font-display text-sm font-semibold text-(--lg-ink-primary)">
                {tatt("previewTitle")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Close
                aria-label={tatt("closePreview")}
                className="inline-flex h-8 w-8 items-center justify-center rounded-[8px] border border-(--lg-border) text-(--lg-ink-secondary)"
              >
                <X className="h-4 w-4" strokeWidth={1.75} />
              </DialogPrimitive.Close>
            </div>
            {lightboxLoading ? (
              <div className="py-12 text-center text-xs text-(--lg-ink-secondary)">
                {tatt("loadingImage")}
              </div>
            ) : lightboxUrl ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={lightboxUrl}
                alt={tatt("previewTitle")}
                className="max-h-[70dvh] w-full rounded-[8px] object-contain"
              />
            ) : null}
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>

      <ConfirmDialog
        open={Boolean(archivingEvent)}
        onOpenChange={(open) => !open && setArchivingEvent(null)}
        title={ts("archiveConfirmTitle")}
        description={
          archivingEvent ? ts("archiveConfirmBody", { title: archivingEvent.title }) : undefined
        }
        confirmLabel={ts("archiveConfirmAction")}
        variant="destructive"
        loading={archiveBusy}
        onConfirm={handleConfirmArchive}
      />
    </div>
  );
}
