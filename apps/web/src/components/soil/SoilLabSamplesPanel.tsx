// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { FileSpreadsheet, Plus, Trash2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ParcelSummary,
  type SoilAnalyteCode,
  type SoilLabResultInput,
  type SoilSampleItem,
  type SoilSampleListResponse,
} from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import { formatCoordinatePair } from "@/lib/map/units";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface SoilLabSamplesPanelProps {
  parcel: ParcelSummary;
  samplesResponse: SoilSampleListResponse | null;
  canWriteOperations: boolean;
  onSamplesUpdated: () => void;
  onOpenCsvImport: () => void;
}

const ANALYTE_CODES: readonly SoilAnalyteCode[] = [
  "ph",
  "organic_carbon_pct",
  "clay_pct",
  "sand_pct",
  "silt_pct",
  "bulk_density_g_cm3",
  "cec_cmol_kg",
  "nitrogen_ppm",
  "phosphorus_ppm",
  "potassium_ppm",
  "ec_ds_m",
];

function AddLabSampleForm({
  onOpenChange,
  parcel,
  onCreated,
}: {
  onOpenChange: (open: boolean) => void;
  parcel: ParcelSummary;
  onCreated: () => void;
}) {
  const tl = useTranslations("soilLab");
  const tc = useTranslations("common");

  const defaultLon = parcel.label_point?.longitude ?? parcel.centroid.lon;
  const defaultLat = parcel.label_point?.latitude ?? parcel.centroid.lat;

  const [sampleCode, setSampleCode] = React.useState("");
  const [sampledAt, setSampledAt] = React.useState("2026-03-15");
  const [longitude, setLongitude] = React.useState(String(Number(defaultLon.toFixed(5))));
  const [latitude, setLatitude] = React.useState(String(Number(defaultLat.toFixed(5))));
  const [depthTop, setDepthTop] = React.useState("0");
  const [depthBottom, setDepthBottom] = React.useState("15");
  const [labName, setLabName] = React.useState("");
  const [labMethod, setLabMethod] = React.useState("");
  const [notes, setNotes] = React.useState("");
  const [analyteValues, setAnalyteValues] = React.useState<Record<string, string>>({});
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setErrorMsg(null);

    const topNum = Number.parseInt(depthTop, 10);
    const bottomNum = Number.parseInt(depthBottom, 10);
    if (!Number.isFinite(topNum) || !Number.isFinite(bottomNum) || topNum >= bottomNum) {
      setErrorMsg(tl("validationDepthOrder"));
      return;
    }

    const lonNum = Number.parseFloat(longitude);
    const latNum = Number.parseFloat(latitude);
    const results: SoilLabResultInput[] = [];
    for (const code of ANALYTE_CODES) {
      const raw = (analyteValues[code] ?? "").trim();
      if (!raw) continue;
      const val = Number.parseFloat(raw);
      if (!Number.isFinite(val)) {
        setErrorMsg(tl("validationNeedAnalyte"));
        return;
      }
      results.push({
        analyte_code: code,
        measured_value: val,
        analytical_method: labMethod.trim() || null,
      });
    }

    if (results.length === 0) {
      setErrorMsg(tl("validationNeedAnalyte"));
      return;
    }

    setSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/parcels/{parcel_id}/soil/samples", {
        params: { path: { parcel_id: parcel.id } },
        body: {
          sample_code: sampleCode.trim(),
          longitude: lonNum,
          latitude: latNum,
          sampled_at: sampledAt,
          depth_top_cm: topNum,
          depth_bottom_cm: bottomNum,
          lab_name: labName.trim() || null,
          lab_method: labMethod.trim() || null,
          notes: notes.trim() || null,
          results,
        },
      });

      if (res.data) {
        setSampleCode("");
        setAnalyteValues({});
        setNotes("");
        onCreated();
        onOpenChange(false);
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, tl("saveErrorFallback")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, tl("saveErrorFallback")));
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
              <DialogPrimitive.Title className="font-display text-base font-semibold">
                {tl("dialogTitle")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Description className="mt-1 text-xs text-(--lg-ink-secondary)">
                {tl("dialogSubtitle")}
              </DialogPrimitive.Description>
            </div>
            <DialogPrimitive.Close
              aria-label={tc("close")}
              className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} />
            </DialogPrimitive.Close>
          </div>

          <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-3">
            {errorMsg ? <InlineAlert variant="error">{errorMsg}</InlineAlert> : null}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormField label={tl("sampleCodeLabel")} htmlFor="lab-sample-code" required>
                <Input
                  id="lab-sample-code"
                  required
                  value={sampleCode}
                  onChange={(e) => setSampleCode(e.target.value)}
                  placeholder={tl("sampleCodePlaceholder")}
                />
              </FormField>
              <FormField label={tl("sampledAtInputLabel")} htmlFor="lab-sampled-at" required>
                <Input
                  id="lab-sampled-at"
                  type="date"
                  required
                  value={sampledAt}
                  onChange={(e) => setSampledAt(e.target.value)}
                />
              </FormField>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <FormField label={tl("longitudeLabel")} htmlFor="lab-lon" required>
                <Input
                  id="lab-lon"
                  type="number"
                  step="any"
                  required
                  value={longitude}
                  onChange={(e) => setLongitude(e.target.value)}
                  className="tabular-data"
                />
              </FormField>
              <FormField label={tl("latitudeLabel")} htmlFor="lab-lat" required>
                <Input
                  id="lab-lat"
                  type="number"
                  step="any"
                  required
                  value={latitude}
                  onChange={(e) => setLatitude(e.target.value)}
                  className="tabular-data"
                />
              </FormField>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <FormField label={tl("depthTopLabel")} htmlFor="lab-depth-top" required>
                <Input
                  id="lab-depth-top"
                  type="number"
                  min={0}
                  max={299}
                  required
                  value={depthTop}
                  onChange={(e) => setDepthTop(e.target.value)}
                  className="tabular-data"
                />
              </FormField>
              <FormField label={tl("depthBottomLabel")} htmlFor="lab-depth-bottom" required>
                <Input
                  id="lab-depth-bottom"
                  type="number"
                  min={1}
                  max={300}
                  required
                  value={depthBottom}
                  onChange={(e) => setDepthBottom(e.target.value)}
                  className="tabular-data"
                />
              </FormField>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormField label={tl("labNameLabel")} htmlFor="lab-name">
                <Input
                  id="lab-name"
                  value={labName}
                  onChange={(e) => setLabName(e.target.value)}
                />
              </FormField>
              <FormField label={tl("labMethodLabel")} htmlFor="lab-method">
                <Input
                  id="lab-method"
                  value={labMethod}
                  onChange={(e) => setLabMethod(e.target.value)}
                />
              </FormField>
            </div>

            <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
              <div className="mb-2 text-xs font-semibold text-(--lg-ink-primary)">
                {tl("analytesHeading")}
              </div>
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
                {ANALYTE_CODES.map((code) => (
                  <FormField
                    key={code}
                    label={tl(`analytes.${code}`)}
                    htmlFor={`analyte-${code}`}
                  >
                    <Input
                      id={`analyte-${code}`}
                      type="number"
                      step="any"
                      value={analyteValues[code] ?? ""}
                      onChange={(e) =>
                        setAnalyteValues((prev) => ({ ...prev, [code]: e.target.value }))
                      }
                      className="h-8 text-xs tabular-data"
                    />
                  </FormField>
                ))}
              </div>
            </div>

            <FormField label={tl("notesLabel")} htmlFor="lab-notes">
              <Input
                id="lab-notes"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </FormField>

            <div className="flex justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={submitting}
                onClick={() => onOpenChange(false)}
              >
                {tc("cancel")}
              </Button>
              <Button type="submit" variant="primary" size="sm" disabled={submitting}>
                {submitting ? tl("savingButton") : tl("saveButton")}
              </Button>
            </div>
          </form>
        </DialogPrimitive.Content>
  );
}

function AddLabSampleDialog({
  open,
  onOpenChange,
  parcel,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  parcel: ParcelSummary;
  onCreated: () => void;
}) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
        {open ? (
          <AddLabSampleForm
            key={parcel.id}
            onOpenChange={onOpenChange}
            parcel={parcel}
            onCreated={onCreated}
          />
        ) : null}
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

export function SoilLabSamplesPanel({
  parcel,
  samplesResponse,
  canWriteOperations,
  onSamplesUpdated,
  onOpenCsvImport,
}: SoilLabSamplesPanelProps) {
  const tl = useTranslations("soilLab");
  const [addOpen, setAddOpen] = React.useState(false);
  const [archivingSample, setArchivingSample] = React.useState<SoilSampleItem | null>(null);
  const [archiveBusy, setArchiveBusy] = React.useState(false);

  const items = samplesResponse?.data.items ?? [];

  async function handleConfirmArchive() {
    if (!archivingSample) return;
    setArchiveBusy(true);
    try {
      const res = await apiClient.DELETE("/api/v1/soil/samples/{sample_id}", {
        params: { path: { sample_id: archivingSample.id } },
      });
      if (res.data?.archived) {
        setArchivingSample(null);
        onSamplesUpdated();
      }
    } finally {
      setArchiveBusy(false);
    }
  }

  return (
    <section
      aria-label={tl("title")}
      className="min-w-0 max-w-full overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)"
    >
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-(--lg-border) px-3.5 py-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
              {tl("title")}
            </h3>
            <EpistemicBadge badge="MEASURED" />
          </div>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{tl("subtitle")}</p>
        </div>

        {canWriteOperations ? (
          <div className="flex flex-wrap items-center gap-1.5">
            <Button variant="secondary" size="sm" onClick={onOpenCsvImport}>
              <FileSpreadsheet className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              {tl("importCsvButton")}
            </Button>
            <Button variant="primary" size="sm" onClick={() => setAddOpen(true)}>
              <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              {tl("addButton")}
            </Button>
          </div>
        ) : null}
      </div>

      <div className="p-3.5">
        {items.length === 0 ? (
          <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-4 text-xs">
            <div className="font-semibold text-(--lg-ink-primary)">{tl("emptyTitle")}</div>
            <p className="mt-1 leading-relaxed text-(--lg-ink-secondary)">{tl("emptyBody")}</p>
          </div>
        ) : (
          <div className="space-y-2.5">
            {items.map((sample) => (
              <div
                key={sample.id}
                className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3 text-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                        {sample.sample_code}
                      </span>
                      <EpistemicBadge badge="MEASURED" />
                      <Badge variant={sample.within_parcel_boundary ? "pine" : "neutral"}>
                        {sample.within_parcel_boundary
                          ? tl("withinBoundary")
                          : tl("withinDriftBuffer")}
                      </Badge>
                    </div>
                    <div className="tabular-data mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-(--lg-ink-muted)">
                      <span>
                        {tl("sampledAtLabel")}: {sample.sampled_at}
                      </span>
                      <span>
                        {tl("depthLabel")}: {sample.depth_top_cm}-{sample.depth_bottom_cm} cm
                      </span>
                      <span>
                        {tl("gpsLabel")}: {formatCoordinatePair(sample.longitude, sample.latitude)}
                      </span>
                    </div>
                  </div>

                  {canWriteOperations ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setArchivingSample(sample)}
                      className="h-7 px-2 text-[11px] text-(--lg-destructive)"
                    >
                      <Trash2 className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                      {tl("archiveButton")}
                    </Button>
                  ) : null}
                </div>

                {sample.lab_name || sample.lab_method ? (
                  <div className="mt-1.5 text-[11px] text-(--lg-ink-secondary)">
                    {[sample.lab_name, sample.lab_method].filter(Boolean).join(" · ")}
                  </div>
                ) : null}

                <div className="mt-2 flex flex-wrap gap-1.5">
                  {(sample.results ?? []).map((res) => (
                    <span
                      key={res.id}
                      className="tabular-data inline-flex items-center gap-1 rounded-[6px] border border-(--lg-border) bg-(--lg-surface) px-2 py-0.5 text-[11px] text-(--lg-ink-primary)"
                    >
                      <span className="text-(--lg-ink-secondary)">
                        {tl(`analytes.${res.analyte_code}`)}:
                      </span>
                      <span className="font-semibold">
                        {res.measured_value} {res.unit}
                      </span>
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {samplesResponse && items.length > 0 ? (
        <ProvenanceStrip provenance={normalizeProvenance(samplesResponse.provenance)} />
      ) : null}

      <AddLabSampleDialog
        open={addOpen}
        onOpenChange={setAddOpen}
        parcel={parcel}
        onCreated={onSamplesUpdated}
      />

      <ConfirmDialog
        open={Boolean(archivingSample)}
        onOpenChange={(open) => !open && setArchivingSample(null)}
        title={
          archivingSample ? tl("archiveConfirmTitle", { code: archivingSample.sample_code }) : ""
        }
        description={
          archivingSample ? tl("archiveConfirmBody", { code: archivingSample.sample_code }) : ""
        }
        confirmLabel={tl("archiveConfirmAction")}
        variant="destructive"
        loading={archiveBusy}
        onConfirm={handleConfirmArchive}
      />
    </section>
  );
}
