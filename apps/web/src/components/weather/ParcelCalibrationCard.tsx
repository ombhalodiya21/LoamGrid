// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { RotateCcw, SlidersHorizontal, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type CalibrationSource,
  type ErrorEnvelope,
  type ParcelCalibrationsResponse,
  type SeasonSummary,
  type SoilSampleItem,
} from "@/lib/api/client";
import { normalizeProvenance } from "@/lib/api/provenance";
import { formatDepthMm, formatUtcTimestamp, type UnitPreference } from "@/lib/utils";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface ParcelCalibrationCardProps {
  parcelId: string;
  activeYearSeason: SeasonSummary | null;
  preferredUnits: UnitPreference;
  canWriteOperations: boolean;
  onCalibrationChanged?: () => void;
}

const CALIBRATION_SOURCES: readonly CalibrationSource[] = [
  "lab_calibrated",
  "sensor_calibrated",
  "field_trial",
  "agronomist_override",
];

function parseOptionalNumber(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const val = Number(trimmed);
  return Number.isFinite(val) ? val : Number.NaN;
}

export function ParcelCalibrationCard({
  parcelId,
  activeYearSeason,
  preferredUnits,
  canWriteOperations,
  onCalibrationChanged,
}: ParcelCalibrationCardProps) {
  const t = useTranslations("calibrations");
  const tc = useTranslations("common");

  const [calResponse, setCalResponse] = React.useState<ParcelCalibrationsResponse | null>(null);
  const [soilSamples, setSoilSamples] = React.useState<SoilSampleItem[]>([]);
  const [isLoading, setIsLoading] = React.useState<boolean>(true);
  const [error, setError] = React.useState<string | null>(null);
  const [requestId, setRequestId] = React.useState<string | null>(null);

  const [dialogOpen, setDialogOpen] = React.useState<boolean>(false);
  const [scopeMode, setScopeMode] = React.useState<"parcel" | "season">("parcel");
  const [calibrationSource, setCalibrationSource] =
    React.useState<CalibrationSource>("lab_calibrated");
  const [tawInput, setTawInput] = React.useState<string>("");
  const [rootDepthInput, setRootDepthInput] = React.useState<string>("");
  const [kcIniInput, setKcIniInput] = React.useState<string>("");
  const [kcMidInput, setKcMidInput] = React.useState<string>("");
  const [kcEndInput, setKcEndInput] = React.useState<string>("");
  const [soilSampleId, setSoilSampleId] = React.useState<string>("");
  const [rationaleInput, setRationaleInput] = React.useState<string>("");
  const [formError, setFormError] = React.useState<string | null>(null);
  const [isSaving, setIsSaving] = React.useState<boolean>(false);

  const [revertOpen, setRevertOpen] = React.useState<boolean>(false);
  const [isReverting, setIsReverting] = React.useState<boolean>(false);
  const [actionError, setActionError] = React.useState<string | null>(null);

  const fetchCalibrationsSnapshot = React.useCallback(
    async (signal?: AbortSignal) => {
      try {
        const query = activeYearSeason ? { season_id: activeYearSeason.id } : {};
        const [calRes, samplesRes] = await Promise.all([
          apiClient.GET("/api/v1/parcels/{parcel_id}/calibrations", {
            params: { path: { parcel_id: parcelId }, query },
            signal,
          }),
          apiClient.GET("/api/v1/parcels/{parcel_id}/soil/samples", {
            params: { path: { parcel_id: parcelId } },
            signal,
          }),
        ]);
        if (signal?.aborted) return null;

        const nextSamples = samplesRes.data?.data?.items ?? null;
        if (calRes.error) {
          const errEnv = calRes.error as Partial<ErrorEnvelope>;
          return {
            calData: null,
            samples: nextSamples,
            error: extractErrorMessage(calRes.error, t("loadErrorFallback")),
            requestId: errEnv?.error?.request_id ?? null,
          };
        }
        return {
          calData: calRes.data ?? null,
          samples: nextSamples,
          error: null,
          requestId: null,
        };
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return null;
        return {
          calData: null,
          samples: null,
          error: extractErrorMessage(err, t("loadErrorFallback")),
          requestId: null,
        };
      }
    },
    [parcelId, activeYearSeason, t],
  );

  const loadCalibrations = React.useCallback(
    async (signal?: AbortSignal) => {
      const snap = await fetchCalibrationsSnapshot(signal);
      if (!snap || signal?.aborted) return;
      if (snap.error !== null) {
        setError(snap.error);
        setRequestId(snap.requestId);
      } else {
        setError(null);
        setCalResponse(snap.calData);
        setRequestId(null);
      }
      if (snap.samples !== null) {
        setSoilSamples(snap.samples);
      }
      setIsLoading(false);
    },
    [fetchCalibrationsSnapshot],
  );

  React.useEffect(() => {
    const controller = new AbortController();
    void fetchCalibrationsSnapshot(controller.signal).then((snap) => {
      if (!snap || controller.signal.aborted) return;
      if (snap.error !== null) {
        setError(snap.error);
        setRequestId(snap.requestId);
      } else {
        setError(null);
        setCalResponse(snap.calData);
        setRequestId(null);
      }
      if (snap.samples !== null) {
        setSoilSamples(snap.samples);
      }
      setIsLoading(false);
    });
    return () => {
      controller.abort();
    };
  }, [fetchCalibrationsSnapshot]);

  function openCalibrateDialog() {
    const active = calResponse?.data.active_calibration;
    setScopeMode(active?.season_id && activeYearSeason ? "season" : "parcel");
    setCalibrationSource(active?.calibration_source ?? "lab_calibrated");
    setTawInput(
      active?.taw_mm !== null && active?.taw_mm !== undefined ? String(active.taw_mm) : "",
    );
    setRootDepthInput(
      active?.root_depth_m !== null && active?.root_depth_m !== undefined
        ? String(active.root_depth_m)
        : "",
    );
    setKcIniInput(
      active?.kc_ini_override !== null && active?.kc_ini_override !== undefined
        ? String(active.kc_ini_override)
        : "",
    );
    setKcMidInput(
      active?.kc_mid_override !== null && active?.kc_mid_override !== undefined
        ? String(active.kc_mid_override)
        : "",
    );
    setKcEndInput(
      active?.kc_end_override !== null && active?.kc_end_override !== undefined
        ? String(active.kc_end_override)
        : "",
    );
    setSoilSampleId(active?.soil_sample_id ?? "");
    setRationaleInput(active?.rationale ?? "");
    setFormError(null);
    setDialogOpen(true);
  }

  async function handleSaveCalibration(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);

    const tawMm = parseOptionalNumber(tawInput);
    const rootDepthM = parseOptionalNumber(rootDepthInput);
    const kcIni = parseOptionalNumber(kcIniInput);
    const kcMid = parseOptionalNumber(kcMidInput);
    const kcEnd = parseOptionalNumber(kcEndInput);
    const cleanRationale = rationaleInput.trim();

    if (
      tawMm === null &&
      kcIni === null &&
      kcMid === null &&
      kcEnd === null
    ) {
      setFormError(t("validationNeedParam"));
      return;
    }
    if (tawMm !== null && (Number.isNaN(tawMm) || tawMm < 20 || tawMm > 350)) {
      setFormError(t("validationTawBounds"));
      return;
    }
    if (
      rootDepthM !== null &&
      (Number.isNaN(rootDepthM) || rootDepthM < 0.1 || rootDepthM > 3.0)
    ) {
      setFormError(t("validationRootDepthBounds"));
      return;
    }
    for (const val of [kcIni, kcMid, kcEnd]) {
      if (val !== null && (Number.isNaN(val) || val < 0.15 || val > 1.6)) {
        setFormError(t("validationKcBounds"));
        return;
      }
    }
    if (cleanRationale.length < 3) {
      setFormError(t("validationRationale"));
      return;
    }

    setIsSaving(true);
    try {
      const res = await apiClient.POST("/api/v1/parcels/{parcel_id}/calibrations", {
        params: { path: { parcel_id: parcelId } },
        body: {
          season_id:
            scopeMode === "season" && activeYearSeason ? activeYearSeason.id : null,
          calibration_source: calibrationSource,
          taw_mm: tawMm,
          root_depth_m: rootDepthM,
          kc_ini_override: kcIni,
          kc_mid_override: kcMid,
          kc_end_override: kcEnd,
          soil_sample_id: soilSampleId || null,
          rationale: cleanRationale,
        },
      });
      if (res.error) {
        setFormError(extractErrorMessage(res.error, t("saveErrorFallback")));
        return;
      }
      setDialogOpen(false);
      await loadCalibrations();
      onCalibrationChanged?.();
    } catch (err) {
      setFormError(extractErrorMessage(err, t("saveErrorFallback")));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleConfirmRevert() {
    const activeCal = calResponse?.data.active_calibration;
    if (!activeCal) return;
    setActionError(null);
    setIsReverting(true);
    try {
      const res = await apiClient.DELETE("/api/v1/calibrations/{calibration_id}", {
        params: { path: { calibration_id: activeCal.id } },
      });
      if (res.error) {
        setActionError(extractErrorMessage(res.error, t("revertErrorFallback")));
        return;
      }
      setRevertOpen(false);
      await loadCalibrations();
      onCalibrationChanged?.();
    } catch (err) {
      setActionError(extractErrorMessage(err, t("revertErrorFallback")));
    } finally {
      setIsReverting(false);
    }
  }

  const effective = calResponse?.data.effective ?? null;
  const activeCal = calResponse?.data.active_calibration ?? null;
  const history = calResponse?.data.history ?? [];

  let panelStatus: DataPanelStatus = "ready";
  if (isLoading && !calResponse) {
    panelStatus = "loading";
  } else if (error && !calResponse) {
    panelStatus = "error";
  }

  const kcSummary = effective
    ? `${effective.kc_ini_override ?? "—"} / ${effective.kc_mid_override ?? "—"} / ${effective.kc_end_override ?? "—"}`
    : "—";

  return (
    <section
      aria-label={t("title")}
      className="min-w-0 max-w-full overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)"
    >
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-(--lg-border) px-3.5 py-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
              {t("title")}
            </h3>
            {effective ? (
              effective.is_calibrated ? (
                <Badge variant="pine">{t("calibratedModeBadge")}</Badge>
              ) : (
                <Badge variant="neutral">{t("defaultModeBadge")}</Badge>
              )
            ) : null}
          </div>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("subtitle")}</p>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {effective ? (
            <EpistemicBadge badge={effective.is_calibrated ? "MEASURED" : "ESTIMATED"} />
          ) : null}
        </div>
      </div>

      <div className="space-y-3 p-3.5">
        {actionError ? <InlineAlert variant="error">{actionError}</InlineAlert> : null}

        <DataPanel
          status={panelStatus}
          errorMessage={error}
          requestId={requestId}
          onRetry={() => {
            setIsLoading(true);
            setError(null);
            void loadCalibrations();
          }}
          minHeightClassName="min-h-[96px]"
        >
          {effective ? (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5">
                  <div className="text-[11px] text-(--lg-ink-muted)">
                    {t("effectiveTawLabel")}
                  </div>
                  <div className="tabular-data mt-0.5 text-sm font-semibold text-(--lg-ink-primary)">
                    {formatDepthMm(effective.taw_mm, preferredUnits)}
                  </div>
                </div>
                <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5">
                  <div className="text-[11px] text-(--lg-ink-muted)">
                    {t("effectiveSourceLabel")}
                  </div>
                  <div className="mt-0.5 font-semibold text-(--lg-ink-primary)">
                    {effective.calibration_source in t.raw("sources")
                      ? t(`sources.${effective.calibration_source}` as Parameters<typeof t>[0])
                      : effective.calibration_source}
                  </div>
                </div>
                <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5">
                  <div className="text-[11px] text-(--lg-ink-muted)">
                    {t("effectiveKcLabel")}
                  </div>
                  <div className="tabular-data mt-0.5 font-semibold text-(--lg-ink-primary)">
                    {kcSummary}
                  </div>
                </div>
                <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5">
                  <div className="text-[11px] text-(--lg-ink-muted)">
                    {t("linkedSampleLabel")}
                  </div>
                  <div className="tabular-data mt-0.5 font-semibold text-(--lg-ink-primary)">
                    {effective.soil_sample_code ?? "—"}
                  </div>
                </div>
              </div>

              {effective.rationale ? (
                <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3 py-2 text-xs">
                  <div className="text-[11px] font-semibold text-(--lg-ink-muted)">
                    {t("rationaleLabel")}
                  </div>
                  <p className="mt-0.5 leading-relaxed text-(--lg-ink-primary)">
                    {effective.rationale}
                  </p>
                </div>
              ) : null}

              {canWriteOperations ? (
                <div className="flex flex-wrap items-center gap-2 pt-0.5">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={openCalibrateDialog}
                  >
                    <SlidersHorizontal
                      className="h-3.5 w-3.5 text-(--lg-pine)"
                      strokeWidth={1.75}
                      aria-hidden="true"
                    />
                    {t("calibrateButton")}
                  </Button>
                  {activeCal ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setRevertOpen(true)}
                      className="text-(--lg-destructive)"
                    >
                      <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                      {t("revertButton")}
                    </Button>
                  ) : null}
                </div>
              ) : (
                <p className="text-[11px] text-(--lg-ink-muted)">{t("readOnlyHint")}</p>
              )}

              {history.length > 0 ? (
                <details className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3 py-2 text-xs">
                  <summary className="cursor-pointer font-semibold text-(--lg-ink-secondary)">
                    {t("historyHeading", { count: history.length })}
                  </summary>
                  <ul className="mt-2 divide-y divide-(--lg-border)">
                    {history.map((item) => (
                      <li key={item.id} className="space-y-0.5 py-2 first:pt-0 last:pb-0">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-medium text-(--lg-ink-primary)">
                            {t(`sources.${item.calibration_source}` as Parameters<typeof t>[0])}
                          </span>
                          <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                            {formatUtcTimestamp(item.created_at)}
                          </span>
                        </div>
                        <div className="tabular-data text-[11px] text-(--lg-ink-secondary)">
                          TAW: {item.taw_mm !== null ? `${item.taw_mm} mm` : "default"} · Kc:{" "}
                          {item.kc_ini_override ?? "—"} / {item.kc_mid_override ?? "—"} /{" "}
                          {item.kc_end_override ?? "—"}
                        </div>
                        <p className="text-[11px] text-(--lg-ink-muted)">{item.rationale}</p>
                      </li>
                    ))}
                  </ul>
                </details>
              ) : null}
            </div>
          ) : null}
        </DataPanel>
      </div>

      {calResponse ? (
        <ProvenanceStrip provenance={normalizeProvenance(calResponse.provenance)} />
      ) : null}

      {/* Calibration Editor Dialog */}
      <DialogPrimitive.Root open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
          <DialogPrimitive.Content className="fixed top-1/2 left-1/2 z-[55] max-h-[90vh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 font-sans text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none">
            <div className="flex items-start justify-between gap-3">
              <div>
                <DialogPrimitive.Title className="font-display text-base font-semibold text-(--lg-ink-primary)">
                  {t("dialogTitle")}
                </DialogPrimitive.Title>
                <DialogPrimitive.Description className="mt-1 text-xs text-(--lg-ink-secondary)">
                  {t("dialogSubtitle")}
                </DialogPrimitive.Description>
              </div>
              <DialogPrimitive.Close
                aria-label={tc("close")}
                className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.75} />
              </DialogPrimitive.Close>
            </div>

            <form onSubmit={(e) => void handleSaveCalibration(e)} className="mt-4 space-y-3.5 text-xs">
              {formError ? <InlineAlert variant="error">{formError}</InlineAlert> : null}

              <div className="space-y-1">
                <label htmlFor="cal-scope" className="block font-semibold text-(--lg-ink-primary)">
                  {t("scopeLabel")}
                </label>
                <select
                  id="cal-scope"
                  value={scopeMode}
                  onChange={(e) => setScopeMode(e.target.value as "parcel" | "season")}
                  className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  <option value="parcel">{t("scopeParcelWide")}</option>
                  {activeYearSeason ? (
                    <option value="season">
                      {t("scopeActiveSeason", {
                        year: activeYearSeason.season_year,
                        crop: activeYearSeason.crop_name,
                      })}
                    </option>
                  ) : null}
                </select>
              </div>

              <div className="space-y-1">
                <label htmlFor="cal-source" className="block font-semibold text-(--lg-ink-primary)">
                  {t("sourceLabel")}
                </label>
                <select
                  id="cal-source"
                  value={calibrationSource}
                  onChange={(e) => setCalibrationSource(e.target.value as CalibrationSource)}
                  className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  {CALIBRATION_SOURCES.map((src) => (
                    <option key={src} value={src}>
                      {t(`sources.${src}`)}
                    </option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <label htmlFor="cal-taw" className="block font-semibold text-(--lg-ink-primary)">
                    {t("tawLabel")}
                  </label>
                  <Input
                    id="cal-taw"
                    type="number"
                    step="0.1"
                    min="20"
                    max="350"
                    value={tawInput}
                    onChange={(e) => setTawInput(e.target.value)}
                    placeholder="145"
                    className="tabular-data"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="cal-root-depth" className="block font-semibold text-(--lg-ink-primary)">
                    {t("rootDepthLabel")}
                  </label>
                  <Input
                    id="cal-root-depth"
                    type="number"
                    step="0.05"
                    min="0.1"
                    max="3.0"
                    value={rootDepthInput}
                    onChange={(e) => setRootDepthInput(e.target.value)}
                    placeholder="1.2"
                    className="tabular-data"
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2.5">
                <div className="space-y-1">
                  <label htmlFor="cal-kc-ini" className="block font-semibold text-(--lg-ink-primary)">
                    {t("kcIniLabel")}
                  </label>
                  <Input
                    id="cal-kc-ini"
                    type="number"
                    step="0.01"
                    min="0.15"
                    max="1.60"
                    value={kcIniInput}
                    onChange={(e) => setKcIniInput(e.target.value)}
                    placeholder="0.40"
                    className="tabular-data"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="cal-kc-mid" className="block font-semibold text-(--lg-ink-primary)">
                    {t("kcMidLabel")}
                  </label>
                  <Input
                    id="cal-kc-mid"
                    type="number"
                    step="0.01"
                    min="0.15"
                    max="1.60"
                    value={kcMidInput}
                    onChange={(e) => setKcMidInput(e.target.value)}
                    placeholder="1.22"
                    className="tabular-data"
                  />
                </div>
                <div className="space-y-1">
                  <label htmlFor="cal-kc-end" className="block font-semibold text-(--lg-ink-primary)">
                    {t("kcEndLabel")}
                  </label>
                  <Input
                    id="cal-kc-end"
                    type="number"
                    step="0.01"
                    min="0.15"
                    max="1.60"
                    value={kcEndInput}
                    onChange={(e) => setKcEndInput(e.target.value)}
                    placeholder="0.30"
                    className="tabular-data"
                  />
                </div>
              </div>

              <div className="space-y-1">
                <label htmlFor="cal-sample" className="block font-semibold text-(--lg-ink-primary)">
                  {t("soilSampleLabel")}
                </label>
                <select
                  id="cal-sample"
                  value={soilSampleId}
                  onChange={(e) => setSoilSampleId(e.target.value)}
                  className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                >
                  <option value="">{t("noSampleOption")}</option>
                  {soilSamples.map((smp) => (
                    <option key={smp.id} value={smp.id}>
                      {smp.sample_code} ({smp.sampled_at} · {smp.depth_top_cm}-{smp.depth_bottom_cm} cm)
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1">
                <label htmlFor="cal-rationale" className="block font-semibold text-(--lg-ink-primary)">
                  {t("rationaleInputLabel")}
                </label>
                <textarea
                  id="cal-rationale"
                  rows={3}
                  value={rationaleInput}
                  onChange={(e) => setRationaleInput(e.target.value)}
                  placeholder={t("rationalePlaceholder")}
                  className="w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) p-2.5 text-xs text-(--lg-ink-primary)"
                />
              </div>

              <div className="flex items-center justify-end gap-2 border-t border-(--lg-border) pt-3">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => setDialogOpen(false)}
                  disabled={isSaving}
                >
                  {tc("cancel")}
                </Button>
                <Button type="submit" variant="primary" size="sm" disabled={isSaving}>
                  {isSaving ? t("savingButton") : t("saveButton")}
                </Button>
              </div>
            </form>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>

      <ConfirmDialog
        open={revertOpen}
        onOpenChange={setRevertOpen}
        title={t("revertConfirmTitle")}
        description={t("revertConfirmBody")}
        confirmLabel={t("revertConfirmAction")}
        variant="destructive"
        loading={isReverting}
        onConfirm={handleConfirmRevert}
      />
    </section>
  );
}
