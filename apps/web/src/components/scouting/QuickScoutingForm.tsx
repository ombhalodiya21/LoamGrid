// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { Camera, Crosshair, MapPin, ShieldCheck, X } from "lucide-react";
import { useTranslations } from "next-intl";
import type {
  FarmRole,
  FieldEventCategory,
  FieldEventSeverity,
  LocationSource,
  ParcelSummary,
} from "@/lib/api/client";
import { MAX_PENDING_ATTACHMENT_TOTAL_BYTES } from "@/lib/pwa/offline-db";
import type { CreateScoutingEventInput, ScoutingPhotoDraft } from "@/lib/pwa/use-offline-scouting";
import { GpsAccuracyBadge } from "@/components/scouting/GpsAccuracyBadge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { InlineAlert } from "@/components/ui/inline-alert";
import { cn } from "@/lib/utils";

const CATEGORY_OPTIONS: readonly FieldEventCategory[] = [
  "scouting",
  "pest_disease",
  "water_irrigation",
  "crop_stage",
  "soil_observation",
  "damage_weather",
  "maintenance",
  "general_note",
];

const SEVERITY_OPTIONS: readonly FieldEventSeverity[] = [
  "info",
  "low",
  "moderate",
  "high",
];

const ALLOWED_PHOTO_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);
const MAX_PHOTOS = 5;
const MAX_PHOTO_BYTES = 10 * 1024 * 1024;

export interface QuickScoutingFormProps {
  parcel: ParcelSummary;
  canWriteOperations: boolean;
  userRole: FarmRole | null;
  pendingAttachmentBytes?: number;
  maxPendingAttachmentBytes?: number;
  onSubmit: (input: CreateScoutingEventInput, photos: File[]) => Promise<void>;
  compact?: boolean;
}

export function QuickScoutingForm(props: QuickScoutingFormProps) {
  return <QuickScoutingFormInner key={props.parcel.id} {...props} />;
}

function QuickScoutingFormInner({
  parcel,
  canWriteOperations,
  userRole,
  pendingAttachmentBytes = 0,
  maxPendingAttachmentBytes = MAX_PENDING_ATTACHMENT_TOTAL_BYTES,
  onSubmit,
  compact = false,
}: QuickScoutingFormProps) {
  const ts = useTranslations("scouting");
  const defaultLon = parcel.label_point?.longitude ?? parcel.centroid.lon;
  const defaultLat = parcel.label_point?.latitude ?? parcel.centroid.lat;

  const [category, setCategory] = React.useState<FieldEventCategory>("scouting");
  const [severity, setSeverity] = React.useState<FieldEventSeverity>("info");
  const [title, setTitle] = React.useState("");
  const [notes, setNotes] = React.useState("");
  const [tagsRaw, setTagsRaw] = React.useState("");
  const [longitude, setLongitude] = React.useState<string>(defaultLon.toFixed(6));
  const [latitude, setLatitude] = React.useState<string>(defaultLat.toFixed(6));
  const [gpsAccuracyM, setGpsAccuracyM] = React.useState<number | null>(null);
  const [locationSource, setLocationSource] = React.useState<LocationSource>("parcel_label_point");
  const [capturingGps, setCapturingGps] = React.useState(false);
  const [gpsMessage, setGpsMessage] = React.useState<string | null>(null);
  const [photos, setPhotos] = React.useState<ScoutingPhotoDraft[]>([]);
  const [formError, setFormError] = React.useState<string | null>(null);
  const [submitting, setSubmitting] = React.useState(false);
  const photosRef = React.useRef<ScoutingPhotoDraft[]>([]);

  React.useEffect(() => {
    photosRef.current = photos;
  }, [photos]);

  React.useEffect(() => {
    return () => {
      for (const draft of photosRef.current) {
        if (draft.previewUrl.startsWith("blob:")) {
          URL.revokeObjectURL(draft.previewUrl);
        }
      }
    };
  }, []);

  if (!canWriteOperations) {
    return (
      <InlineAlert variant="info">
        {ts("readOnlyNotice", { role: userRole ?? "researcher" })}
      </InlineAlert>
    );
  }

  function handleCaptureGps() {
    setGpsMessage(null);
    if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
      setGpsMessage(ts("gpsUnsupported"));
      setLocationSource("parcel_label_point");
      setGpsAccuracyM(null);
      return;
    }

    setCapturingGps(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLongitude(pos.coords.longitude.toFixed(6));
        setLatitude(pos.coords.latitude.toFixed(6));
        setGpsAccuracyM(
          Number.isFinite(pos.coords.accuracy) ? Math.round(pos.coords.accuracy) : null,
        );
        setLocationSource("gps_live");
        setCapturingGps(false);
      },
      () => {
        setCapturingGps(false);
        setGpsMessage(ts("gpsDenied"));
      },
      { enableHighAccuracy: true, timeout: 10_000, maximumAge: 15_000 },
    );
  }

  function handleUseParcelPin() {
    setGpsMessage(null);
    setLongitude(defaultLon.toFixed(6));
    setLatitude(defaultLat.toFixed(6));
    setGpsAccuracyM(null);
    setLocationSource("parcel_label_point");
  }

  function handlePhotoFilesSelected(event: React.ChangeEvent<HTMLInputElement>) {
    setFormError(null);
    const chosen = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (chosen.length === 0) return;

    const next = [...photos];
    let draftBytes = next.reduce((sum, p) => sum + p.file.size, 0);
    for (const file of chosen) {
      if (next.length >= MAX_PHOTOS) {
        setFormError(ts("photoLimitError"));
        break;
      }
      if (!ALLOWED_PHOTO_TYPES.has(file.type.toLowerCase())) {
        setFormError(ts("photoTypeError", { name: file.name }));
        continue;
      }
      if (file.size <= 0 || file.size > MAX_PHOTO_BYTES) {
        setFormError(ts("photoSizeError", { name: file.name }));
        continue;
      }
      if (pendingAttachmentBytes + draftBytes + file.size > maxPendingAttachmentBytes) {
        setFormError(
          ts("pendingQuotaWarning", {
            usedMb: ((pendingAttachmentBytes + draftBytes + file.size) / (1024 * 1024)).toFixed(1),
            maxMb: (maxPendingAttachmentBytes / (1024 * 1024)).toFixed(0),
          }),
        );
        break;
      }
      const previewUrl =
        typeof URL.createObjectURL === "function" ? URL.createObjectURL(file) : "";
      draftBytes += file.size;
      next.push({
        id: `${Date.now()}-${Math.random().toString(16).slice(2)}`,
        file,
        previewUrl,
      });
    }
    setPhotos(next);
  }

  function handleRemovePhoto(draftId: string) {
    setPhotos((prev) => {
      const removed = prev.find((p) => p.id === draftId);
      if (removed?.previewUrl.startsWith("blob:")) {
        URL.revokeObjectURL(removed.previewUrl);
      }
      return prev.filter((p) => p.id !== draftId);
    });
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setFormError(null);

    const trimmedTitle = title.trim();
    if (!trimmedTitle) {
      setFormError("Enter an observation title.");
      return;
    }
    const lonNum = Number(longitude);
    const latNum = Number(latitude);
    if (!Number.isFinite(lonNum) || !Number.isFinite(latNum)) {
      setFormError("Coordinates must be valid numbers.");
      return;
    }

    const tags = tagsRaw
      .split(",")
      .map((t) => t.trim().toLowerCase().replace(/\s+/g, "_"))
      .filter(Boolean)
      .slice(0, 10);

    const totalProjectedBytes =
      pendingAttachmentBytes + photos.reduce((sum, p) => sum + p.file.size, 0);
    if (totalProjectedBytes > maxPendingAttachmentBytes) {
      setFormError(
        ts("pendingQuotaWarning", {
          usedMb: (totalProjectedBytes / (1024 * 1024)).toFixed(1),
          maxMb: (maxPendingAttachmentBytes / (1024 * 1024)).toFixed(0),
        }),
      );
      return;
    }

    setSubmitting(true);
    try {
      await onSubmit(
        {
          parcelId: parcel.id,
          farmId: parcel.farm_id,
          category,
          severity,
          title: trimmedTitle,
          notes: notes.trim() || null,
          tags,
          longitude: lonNum,
          latitude: latNum,
          gps_accuracy_m: gpsAccuracyM,
          location_source: locationSource,
          observed_at: new Date().toISOString(),
          season_id: parcel.active_season?.id ?? null,
        },
        photos.map((p) => p.file),
      );
      setTitle("");
      setNotes("");
      setTagsRaw("");
      for (const p of photos) {
        if (p.previewUrl.startsWith("blob:")) {
          URL.revokeObjectURL(p.previewUrl);
        }
      }
      setPhotos([]);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Unable to save field observation.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form
      onSubmit={(e) => void handleSubmit(e)}
      className="space-y-4 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-4"
    >
      <div>
        <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
          {ts("formTitle")}
        </h3>
        <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{ts("formSubtitle")}</p>
      </div>

      {formError ? <InlineAlert variant="error">{formError}</InlineAlert> : null}

      {/* Category Pills (>= 48px touch targets) */}
      <div>
        <span className="block text-xs font-medium text-(--lg-ink-secondary)">
          {ts("categoryLabel")}
        </span>
        <div className="mt-1.5 flex flex-wrap gap-1.5">
          {CATEGORY_OPTIONS.map((cat) => (
            <button
              key={cat}
              type="button"
              onClick={() => setCategory(cat)}
              aria-pressed={category === cat}
              className={cn(
                "min-h-12 rounded-[10px] border px-3 py-2 text-xs font-medium transition-colors duration-150",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)",
                category === cat
                  ? "border-(--lg-pine) bg-(--lg-pine) text-(--lg-ink-inverse)"
                  : "border-(--lg-border) bg-(--lg-canvas) text-(--lg-ink-primary) hover:bg-(--lg-surface-muted)",
              )}
            >
              {ts(`categories.${cat}`)}
            </button>
          ))}
        </div>
      </div>

      {/* Severity Selector */}
      <div>
        <span className="block text-xs font-medium text-(--lg-ink-secondary)">
          {ts("severityLabel")}
        </span>
        <div className="mt-1.5 grid grid-cols-4 gap-1.5">
          {SEVERITY_OPTIONS.map((sev) => (
            <button
              key={sev}
              type="button"
              onClick={() => setSeverity(sev)}
              aria-pressed={severity === sev}
              className={cn(
                "min-h-12 rounded-[10px] border px-2 py-2 text-xs font-semibold transition-colors duration-150",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)",
                severity === sev
                  ? sev === "high"
                    ? "border-(--lg-destructive) bg-(--lg-destructive) text-(--lg-ink-inverse)"
                    : "border-(--lg-pine) bg-(--lg-pine-soft) text-(--lg-pine)"
                  : "border-(--lg-border) bg-(--lg-canvas) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)",
              )}
            >
              {ts(`severities.${sev}`)}
            </button>
          ))}
        </div>
      </div>

      {/* Title & Notes */}
      <div className="space-y-3">
        <div>
          <label
            htmlFor="scouting-title"
            className="block text-xs font-medium text-(--lg-ink-secondary)"
          >
            {ts("titleLabel")}
          </label>
          <Input
            id="scouting-title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder={ts("titlePlaceholder")}
            maxLength={140}
            required
            className="mt-1 min-h-12 text-sm"
          />
        </div>

        <div>
          <label
            htmlFor="scouting-notes"
            className="block text-xs font-medium text-(--lg-ink-secondary)"
          >
            {ts("notesLabel")}
          </label>
          <textarea
            id="scouting-notes"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder={ts("notesPlaceholder")}
            rows={compact ? 2 : 3}
            maxLength={4000}
            className="mt-1 w-full rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-3 py-2.5 text-sm text-(--lg-ink-primary) placeholder:text-(--lg-ink-muted) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
          />
        </div>

        {!compact ? (
          <div>
            <label
              htmlFor="scouting-tags"
              className="block text-xs font-medium text-(--lg-ink-secondary)"
            >
              {ts("tagsLabel")}
            </label>
            <Input
              id="scouting-tags"
              value={tagsRaw}
              onChange={(e) => setTagsRaw(e.target.value)}
              placeholder={ts("tagsPlaceholder")}
              className="mt-1 min-h-12 text-xs"
            />
          </div>
        ) : null}
      </div>

      {/* Location & GPS Accuracy */}
      <div className="space-y-2 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-medium text-(--lg-ink-secondary)">
            {ts("locationLabel")}
          </span>
          <GpsAccuracyBadge accuracyM={gpsAccuracyM} locationSource={locationSource} />
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={handleCaptureGps}
            disabled={capturingGps}
            className="min-h-12 flex-1"
          >
            <Crosshair className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            <span>{capturingGps ? ts("capturingGpsButton") : ts("captureGpsButton")}</span>
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={handleUseParcelPin}
            className="min-h-12"
          >
            <MapPin className="h-4 w-4 text-(--lg-ink-secondary)" strokeWidth={1.75} aria-hidden="true" />
            <span>{ts("useParcelCenterButton")}</span>
          </Button>
        </div>

        {gpsMessage ? (
          <p className="text-[11px] text-(--lg-badge-provisional-text)">{gpsMessage}</p>
        ) : null}

        <div className="grid grid-cols-2 gap-2">
          <div>
            <label
              htmlFor="scouting-lon"
              className="block text-[11px] text-(--lg-ink-muted)"
            >
              {ts("longitudeLabel")}
            </label>
            <Input
              id="scouting-lon"
              value={longitude}
              onChange={(e) => {
                setLongitude(e.target.value);
                setLocationSource("map_pin");
                setGpsAccuracyM(null);
              }}
              className="tabular-data mt-1 min-h-12 text-xs"
            />
          </div>
          <div>
            <label
              htmlFor="scouting-lat"
              className="block text-[11px] text-(--lg-ink-muted)"
            >
              {ts("latitudeLabel")}
            </label>
            <Input
              id="scouting-lat"
              value={latitude}
              onChange={(e) => {
                setLatitude(e.target.value);
                setLocationSource("map_pin");
                setGpsAccuracyM(null);
              }}
              className="tabular-data mt-1 min-h-12 text-xs"
            />
          </div>
        </div>
      </div>

      {/* Photo Attachments */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-medium text-(--lg-ink-secondary)">
            {ts("photosLabel")}
          </span>
          <label className="inline-flex min-h-12 cursor-pointer items-center gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-3.5 py-2 text-xs font-medium text-(--lg-ink-primary) hover:bg-(--lg-surface-muted)">
            <Camera className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            <span>{ts("photosPickerButton")}</span>
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              capture="environment"
              multiple
              onChange={handlePhotoFilesSelected}
              className="sr-only"
            />
          </label>
        </div>

        {pendingAttachmentBytes > maxPendingAttachmentBytes * 0.8 ? (
          <InlineAlert variant="warning">
            {ts("pendingQuotaWarning", {
              usedMb: (pendingAttachmentBytes / (1024 * 1024)).toFixed(1),
              maxMb: (maxPendingAttachmentBytes / (1024 * 1024)).toFixed(0),
            })}
          </InlineAlert>
        ) : null}

        <p className="flex items-center gap-1.5 text-[11px] text-(--lg-ink-muted)">
          <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
          <span>{ts("exifNotice")}</span>
        </p>

        {photos.length > 0 ? (
          <div className="flex flex-wrap gap-2 pt-1">
            {photos.map((draft) => (
              <div
                key={draft.id}
                className="relative h-16 w-16 overflow-hidden rounded-[8px] border border-(--lg-border) bg-(--lg-canvas)"
              >
                {draft.previewUrl ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={draft.previewUrl}
                    alt={draft.file.name}
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <span className="flex h-full w-full items-center justify-center p-1 text-center text-[10px] text-(--lg-ink-muted)">
                    {draft.file.name}
                  </span>
                )}
                <button
                  type="button"
                  aria-label={`Remove ${draft.file.name}`}
                  onClick={() => handleRemovePhoto(draft.id)}
                  className="absolute top-0.5 right-0.5 inline-flex h-5 w-5 items-center justify-center rounded-full bg-(--lg-surface) text-(--lg-ink-primary) shadow-sm"
                >
                  <X className="h-3 w-3" strokeWidth={2} />
                </button>
              </div>
            ))}
          </div>
        ) : null}
      </div>

      <Button
        type="submit"
        variant="primary"
        disabled={submitting}
        className="min-h-12 w-full text-sm font-semibold"
      >
        {submitting ? ts("submittingButton") : ts("submitButton")}
      </Button>
    </form>
  );
}
