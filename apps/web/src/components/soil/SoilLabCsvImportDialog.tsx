// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { Download, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type CsvRowErrorItem,
  type ImportLabCsvData,
} from "@/lib/api/client";
import { getInMemoryAccessToken } from "@/lib/auth/token-store";
import { clientEnv } from "@/lib/env";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";

export interface SoilLabCsvImportDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  parcelId: string;
  onImported: () => void;
}

function SoilLabCsvImportContent({
  onOpenChange,
  parcelId,
  onImported,
}: Omit<SoilLabCsvImportDialogProps, "open">) {
  const t = useTranslations("soilCsv");
  const tc = useTranslations("common");

  const [csvText, setCsvText] = React.useState("");
  const [allOrNothing, setAllOrNothing] = React.useState(true);
  const [busy, setBusy] = React.useState(false);
  const [topError, setTopError] = React.useState<string | null>(null);
  const [preview, setPreview] = React.useState<ImportLabCsvData | null>(null);
  const [errors, setErrors] = React.useState<CsvRowErrorItem[]>([]);

  function handleFileChange(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setCsvText(reader.result);
        setPreview(null);
        setErrors([]);
        setTopError(null);
      }
    };
    reader.readAsText(file);
  }

  async function handleDownloadTemplate() {
    const token = getInMemoryAccessToken();
    const base = clientEnv.NEXT_PUBLIC_API_BASE_URL.replace(/\/+$/, "");
    const resp = await fetch(`${base}/api/v1/soil/lab-csv-template`, {
      credentials: "include",
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    });
    if (!resp.ok) {
      setTopError(t("errorFallback"));
      return;
    }
    const text = await resp.text();
    const blob = new Blob([text], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "loamgrid_soil_lab_template.csv";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
  }

  async function runImport(dryRun: boolean) {
    if (!csvText.trim()) return;
    setBusy(true);
    setTopError(null);
    try {
      const res = await apiClient.POST("/api/v1/parcels/{parcel_id}/soil/samples/import-csv", {
        params: { path: { parcel_id: parcelId } },
        body: {
          csv_text: csvText,
          dry_run: dryRun,
          all_or_nothing: allOrNothing,
        },
      });
      if (res.data) {
        const resultData = res.data.data;
        setPreview(resultData);
        setErrors(resultData.errors ?? []);
        if (!dryRun && resultData.imported_count > 0) {
          onImported();
          if ((resultData.errors ?? []).length === 0) {
            onOpenChange(false);
          }
        }
        return;
      }
      setTopError(extractErrorMessage(res.error, t("errorFallback")));
    } catch (err) {
      setTopError(extractErrorMessage(err, t("errorFallback")));
    } finally {
      setBusy(false);
    }
  }

  const canCommit = Boolean(
    preview && preview.valid_count > 0 && (!allOrNothing || errors.length === 0),
  );

  return (
    <DialogPrimitive.Content
      onEscapeKeyDown={(e) => busy && e.preventDefault()}
      onPointerDownOutside={(e) => busy && e.preventDefault()}
      className="fixed top-1/2 left-1/2 z-[55] max-h-[90dvh] w-[calc(100%-2rem)] max-w-xl -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none"
    >
          <div className="flex items-start justify-between gap-3">
            <div>
              <DialogPrimitive.Title className="font-display text-base font-semibold">
                {t("title")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Description className="mt-1 text-xs text-(--lg-ink-secondary)">
                {t("subtitle")}
              </DialogPrimitive.Description>
            </div>
            <DialogPrimitive.Close
              aria-label={tc("close")}
              className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} />
            </DialogPrimitive.Close>
          </div>

          <div className="mt-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => void handleDownloadTemplate()}
              >
                <Download className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                {t("downloadTemplate")}
              </Button>
            </div>

            {topError ? <InlineAlert variant="error">{topError}</InlineAlert> : null}

            <FormField label={t("fileLabel")} htmlFor="soil-csv-file">
              <input
                id="soil-csv-file"
                type="file"
                accept=".csv,text/csv"
                onChange={handleFileChange}
                className="block w-full text-xs text-(--lg-ink-secondary) file:mr-3 file:rounded-[8px] file:border file:border-(--lg-border) file:bg-(--lg-surface-muted) file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-(--lg-ink-primary)"
              />
            </FormField>

            <FormField label={t("pasteLabel")} htmlFor="soil-csv-textarea">
              <textarea
                id="soil-csv-textarea"
                rows={6}
                value={csvText}
                onChange={(e) => {
                  setCsvText(e.target.value);
                  setPreview(null);
                  setErrors([]);
                }}
                placeholder="sample_code,sampled_at,longitude,latitude,depth_top_cm,depth_bottom_cm,ph"
                className="tabular-data w-full rounded-[8px] border border-(--lg-border) bg-(--lg-surface) p-2.5 text-xs text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
              />
            </FormField>

            <label className="flex cursor-pointer items-center gap-2 text-xs text-(--lg-ink-secondary)">
              <input
                type="checkbox"
                checked={allOrNothing}
                onChange={(e) => setAllOrNothing(e.target.checked)}
                className="h-4 w-4 accent-(--lg-pine)"
              />
              <span>{t("allOrNothingLabel")}</span>
            </label>

            {preview && errors.length === 0 ? (
              <InlineAlert variant="success">
                {preview.dry_run
                  ? t("readySummary", { count: preview.valid_count })
                  : t("importedSummary", { count: preview.imported_count })}
              </InlineAlert>
            ) : null}

            {errors.length > 0 ? (
              <InlineAlert variant="error">
                <div className="space-y-2">
                  <div className="font-semibold">
                    {t("errorSummary", { count: errors.length })}
                  </div>
                  <div className="max-h-40 min-w-0 max-w-full overflow-x-auto overflow-y-auto rounded-[6px] border border-(--lg-border) bg-(--lg-surface)">
                    <table className="w-full text-left text-[11px] text-(--lg-ink-primary)">
                      <thead className="border-b border-(--lg-border) bg-(--lg-canvas)">
                        <tr>
                          <th className="px-2 py-1">{t("colRow")}</th>
                          <th className="px-2 py-1">{t("colColumn")}</th>
                          <th className="px-2 py-1">{t("colIssue")}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-(--lg-border)">
                        {errors.map((err, idx) => (
                          <tr key={`${err.row_number}:${err.column}:${idx}`}>
                            <td className="tabular-data px-2 py-1 font-medium">{err.row_number}</td>
                            <td className="tabular-data px-2 py-1">{err.column}</td>
                            <td className="px-2 py-1">{err.message}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </InlineAlert>
            ) : null}

            <div className="flex flex-wrap justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={busy}
                onClick={() => onOpenChange(false)}
              >
                {tc("cancel")}
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={busy || !csvText.trim()}
                onClick={() => void runImport(true)}
              >
                {busy ? t("validatingButton") : t("dryRunButton")}
              </Button>
              <Button
                type="button"
                variant="primary"
                size="sm"
                disabled={busy || !canCommit}
                onClick={() => void runImport(false)}
              >
                {busy ? t("committingButton") : t("commitButton")}
              </Button>
            </div>
          </div>
        </DialogPrimitive.Content>
  );
}

export function SoilLabCsvImportDialog({
  open,
  onOpenChange,
  parcelId,
  onImported,
}: SoilLabCsvImportDialogProps) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
        {open ? (
          <SoilLabCsvImportContent
            onOpenChange={onOpenChange}
            parcelId={parcelId}
            onImported={onImported}
          />
        ) : null}
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
