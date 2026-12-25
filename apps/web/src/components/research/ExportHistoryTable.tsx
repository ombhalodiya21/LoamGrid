// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { Check, Clock, Copy, Download, RefreshCw, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ResearchExportDownloadResponse, ResearchExportResponse } from "@/lib/api/client";
import { AsyncJobPill } from "@/components/epistemic/AsyncJobPill";
import { DataPanel } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { InlineAlert } from "@/components/ui/inline-alert";
import { formatUtcTimestamp } from "@/lib/utils";

export interface ExportHistoryTableProps {
  exports: ResearchExportResponse[];
  isLoading: boolean;
  error: string | null;
  requestId: string | null;
  actionError?: string | null;
  actionErrorVariant?: "warning" | "error";
  currentUserId: string | null;
  canManageFarm: boolean;
  canExport: boolean;
  downloadingId: string | null;
  deletingId: string | null;
  onRefresh: () => void;
  onDownload: (exportId: string) => Promise<ResearchExportDownloadResponse | null>;
  onDelete: (exportId: string) => Promise<boolean>;
}

function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || bytes <= 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${kb.toFixed(1)} KB`;
  return `${(kb / 1024).toFixed(2)} MB`;
}

function sumRows(rowCounts: Record<string, number> | undefined): number {
  if (!rowCounts) return 0;
  return Object.values(rowCounts).reduce((acc, val) => acc + Number(val || 0), 0);
}

export function ExportHistoryTable({
  exports,
  isLoading,
  error,
  requestId,
  actionError,
  actionErrorVariant = "warning",
  currentUserId,
  canManageFarm,
  canExport,
  downloadingId,
  deletingId,
  onRefresh,
  onDownload,
  onDelete,
}: ExportHistoryTableProps) {
  const t = useTranslations("exports");
  const [copiedId, setCopiedId] = React.useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = React.useState<ResearchExportResponse | null>(null);

  const panelStatus = isLoading
    ? "loading"
    : error
      ? "error"
      : exports.length === 0
        ? "empty"
        : "ready";

  async function handleCopySha(exportId: string, sha: string) {
    try {
      await navigator.clipboard.writeText(sha);
      setCopiedId(exportId);
      setTimeout(() => {
        setCopiedId((prev) => (prev === exportId ? null : prev));
      }, 1800);
    } catch {
      // Clipboard unavailable in restricted contexts.
    }
  }

  async function handleTriggerDownload(item: ResearchExportResponse) {
    const res = await onDownload(item.id);
    if (!res) return;
    if (typeof window !== "undefined") {
      const anchor = document.createElement("a");
      anchor.href = res.download_url;
      anchor.download = res.filename;
      anchor.rel = "noopener noreferrer";
      document.body.appendChild(anchor);
      anchor.click();
      document.body.removeChild(anchor);
    }
  }

  async function handleConfirmDelete() {
    if (!pendingDelete) return;
    const ok = await onDelete(pendingDelete.id);
    if (ok) {
      setPendingDelete(null);
    }
  }

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>{t("historyTitle")}</CardTitle>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("historySubtitle")}</p>
        </div>
        <Button variant="secondary" size="sm" onClick={onRefresh} disabled={isLoading}>
          <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          {t("refreshHistory")}
        </Button>
      </CardHeader>

      <CardContent>
        {actionError ? (
          <InlineAlert variant={actionErrorVariant} className="mb-4">
            {actionError}
          </InlineAlert>
        ) : null}
        <DataPanel
          status={panelStatus}
          emptyTitle={t("emptyTitle")}
          emptyDescription={t("emptyBody")}
          errorMessage={error}
          requestId={requestId}
          onRetry={onRefresh}
        >
          <div className="max-w-full overflow-x-auto">
            <table className="w-full min-w-[760px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-(--lg-border) text-[11px] font-semibold tracking-[0.03em] uppercase text-(--lg-ink-secondary)">
                  <th className="py-2.5 pr-3">{t("colDataset")}</th>
                  <th className="px-3 py-2.5">{t("colFormat")}</th>
                  <th className="px-3 py-2.5">{t("colStatus")}</th>
                  <th className="px-3 py-2.5">{t("colRows")}</th>
                  <th className="px-3 py-2.5">{t("colSizeSha")}</th>
                  <th className="px-3 py-2.5">{t("colExpires")}</th>
                  <th className="py-2.5 pl-3 text-right">{t("colActions")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-(--lg-border)">
                {exports.map((item) => {
                  const totalRows = sumRows(item.row_counts);
                  const canDelete =
                    canManageFarm ||
                    (currentUserId !== null && item.requested_by_user_id === currentUserId);
                  const isReady = item.status === "succeeded";
                  const includesSynthetic = Boolean(item.filters?.include_simulated_telemetry);

                  return (
                    <tr key={item.id} className="align-top hover:bg-(--lg-canvas)">
                      <td className="py-3 pr-3">
                        <div className="font-semibold text-(--lg-ink-primary)">{item.title}</div>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5">
                          <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                            {formatUtcTimestamp(item.created_at)}
                          </span>
                          {includesSynthetic ? <EpistemicBadge badge="SYNTHETIC" /> : null}
                        </div>
                        {item.error_message ? (
                          <p className="mt-1 text-[11px] text-(--lg-destructive)">
                            {item.error_message}
                          </p>
                        ) : null}
                      </td>

                      <td className="px-3 py-3">
                        <Badge variant="neutral" className="tabular-data uppercase">
                          {item.format}
                        </Badge>
                      </td>

                      <td className="px-3 py-3">
                        {item.status === "expired" ? (
                          <span className="inline-flex items-center gap-1 rounded-full border border-(--lg-border) bg-(--lg-surface-muted) px-2.5 py-0.5 text-xs font-medium text-(--lg-ink-secondary)">
                            <Clock className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                            <span>{t("statusExpired")}</span>
                          </span>
                        ) : (
                          <AsyncJobPill status={item.status} />
                        )}
                      </td>

                      <td className="px-3 py-3">
                        <span className="tabular-data font-medium text-(--lg-ink-primary)">
                          {isReady ? totalRows.toLocaleString("en-US") : "—"}
                        </span>
                      </td>

                      <td className="px-3 py-3">
                        <div className="tabular-data text-(--lg-ink-primary)">
                          {formatBytes(item.byte_size)}
                        </div>
                        {item.sha256_checksum ? (
                          <div className="mt-0.5 flex items-center gap-1">
                            <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                              {item.sha256_checksum.slice(0, 12)}
                            </span>
                            <button
                              type="button"
                              onClick={() => void handleCopySha(item.id, item.sha256_checksum!)}
                              aria-label={t("copyShaLabel")}
                              className="inline-flex h-5 w-5 items-center justify-center rounded text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)"
                            >
                              {copiedId === item.id ? (
                                <Check className="h-3 w-3 text-(--lg-pine)" strokeWidth={1.75} />
                              ) : (
                                <Copy className="h-3 w-3" strokeWidth={1.75} />
                              )}
                            </button>
                          </div>
                        ) : null}
                      </td>

                      <td className="px-3 py-3">
                        <span className="tabular-data text-[11px] text-(--lg-ink-secondary)">
                          {item.expires_at ? formatUtcTimestamp(item.expires_at) : "—"}
                        </span>
                      </td>

                      <td className="py-3 pl-3 text-right">
                        <div className="inline-flex items-center justify-end gap-1.5">
                          {isReady && canExport ? (
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => void handleTriggerDownload(item)}
                              disabled={downloadingId === item.id}
                            >
                              <Download
                                className="h-3.5 w-3.5"
                                strokeWidth={1.75}
                                aria-hidden="true"
                              />
                              {downloadingId === item.id
                                ? t("downloadingButton")
                                : t("downloadButton")}
                            </Button>
                          ) : null}
                          {canDelete ? (
                            <Button
                              variant="ghost"
                              size="icon"
                              aria-label={t("deleteButtonLabel")}
                              onClick={() => setPendingDelete(item)}
                              disabled={deletingId === item.id}
                            >
                              <Trash2
                                className="h-4 w-4 text-(--lg-ink-secondary)"
                                strokeWidth={1.75}
                                aria-hidden="true"
                              />
                            </Button>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </DataPanel>
      </CardContent>

      <ConfirmDialog
        open={pendingDelete !== null}
        onOpenChange={(open) => {
          if (!open) setPendingDelete(null);
        }}
        title={t("confirmDeleteTitle")}
        description={
          pendingDelete ? t("confirmDeleteBody", { title: pendingDelete.title }) : undefined
        }
        confirmLabel={t("confirmDeleteButton")}
        variant="destructive"
        loading={pendingDelete !== null && deletingId === pendingDelete.id}
        onConfirm={handleConfirmDelete}
      />
    </Card>
  );
}
