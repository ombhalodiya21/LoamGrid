// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { Play, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ErrorEnvelope,
  type ResearchExperimentItem,
} from "@/lib/api/client";
import { formatUtcTimestamp } from "@/lib/utils";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { InlineAlert } from "@/components/ui/inline-alert";

export interface SavedExperimentsListProps {
  farmId: string;
  refreshToken: number;
  currentUserId: string | null;
  canManageFarm: boolean;
  canExport: boolean;
  onLoadExperiment: (experiment: ResearchExperimentItem) => void;
}

export function SavedExperimentsList({
  farmId,
  refreshToken,
  currentUserId,
  canManageFarm,
  canExport,
  onLoadExperiment,
}: SavedExperimentsListProps) {
  const t = useTranslations("comparisons");

  const [experiments, setExperiments] = React.useState<ResearchExperimentItem[]>([]);
  const [isLoading, setIsLoading] = React.useState<boolean>(true);
  const [error, setError] = React.useState<string | null>(null);
  const [requestId, setRequestId] = React.useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = React.useState<ResearchExperimentItem | null>(null);
  const [isDeleting, setIsDeleting] = React.useState<boolean>(false);
  const [deleteError, setDeleteError] = React.useState<string | null>(null);

  const fetchExperimentsSnapshot = React.useCallback(
    async (signal?: AbortSignal) => {
      try {
        const res = await apiClient.GET("/api/v1/farms/{farm_id}/research/experiments", {
          params: { path: { farm_id: farmId } },
          signal,
        });
        if (signal?.aborted) return null;
        if (res.error) {
          const errEnv = res.error as Partial<ErrorEnvelope>;
          return {
            items: null,
            error: extractErrorMessage(res.error, t("savedLoadError")),
            requestId: errEnv?.error?.request_id ?? null,
          };
        }
        return {
          items: res.data?.items ?? [],
          error: null,
          requestId: null,
        };
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return null;
        return {
          items: null,
          error: extractErrorMessage(err, t("savedLoadError")),
          requestId: null,
        };
      }
    },
    [farmId, t],
  );

  const loadExperiments = React.useCallback(
    async (signal?: AbortSignal) => {
      const snap = await fetchExperimentsSnapshot(signal);
      if (!snap || signal?.aborted) return;
      if (snap.error !== null) {
        setError(snap.error);
        setRequestId(snap.requestId);
      } else {
        setError(null);
        setExperiments(snap.items ?? []);
        setRequestId(null);
      }
      setIsLoading(false);
    },
    [fetchExperimentsSnapshot],
  );

  React.useEffect(() => {
    const controller = new AbortController();
    void fetchExperimentsSnapshot(controller.signal).then((snap) => {
      if (!snap || controller.signal.aborted) return;
      if (snap.error !== null) {
        setError(snap.error);
        setRequestId(snap.requestId);
      } else {
        setError(null);
        setExperiments(snap.items ?? []);
        setRequestId(null);
      }
      setIsLoading(false);
    });
    return () => {
      controller.abort();
    };
  }, [fetchExperimentsSnapshot, refreshToken]);

  async function handleConfirmDelete() {
    if (!deleteTarget) return;
    setDeleteError(null);
    setIsDeleting(true);
    try {
      const res = await apiClient.DELETE("/api/v1/research/experiments/{experiment_id}", {
        params: { path: { experiment_id: deleteTarget.id } },
      });
      if (res.error) {
        setDeleteError(extractErrorMessage(res.error, t("savedDeleteError")));
        return;
      }
      setDeleteTarget(null);
      await loadExperiments();
    } catch (err) {
      setDeleteError(extractErrorMessage(err, t("savedDeleteError")));
    } finally {
      setIsDeleting(false);
    }
  }

  let status: DataPanelStatus = "ready";
  if (isLoading && experiments.length === 0) status = "loading";
  else if (error && experiments.length === 0) status = "error";
  else if (!isLoading && experiments.length === 0) status = "empty";

  return (
    <Card className="min-w-0 max-w-full overflow-hidden">
      <CardHeader>
        <div>
          <CardTitle>{t("savedTitle")}</CardTitle>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("savedSubtitle")}</p>
        </div>
      </CardHeader>
      <CardContent>
        {deleteError ? <InlineAlert variant="error" className="mb-3">{deleteError}</InlineAlert> : null}

        <DataPanel
          status={status}
          emptyTitle={t("savedEmptyTitle")}
          emptyDescription={t("savedEmptyBody")}
          errorMessage={error}
          requestId={requestId}
          onRetry={() => {
            setIsLoading(true);
            setError(null);
            void loadExperiments();
          }}
          minHeightClassName="min-h-[110px]"
        >
          <div className="divide-y divide-(--lg-border) rounded-[12px] border border-(--lg-border) bg-(--lg-surface)">
            {experiments.map((exp) => {
              const archivedCount = exp.archived_parcel_ids?.length ?? 0;
              const activeCount =
                exp.active_parcel_ids && exp.active_parcel_ids.length > 0
                  ? exp.active_parcel_ids.length
                  : Math.max(0, exp.parcel_ids.length - archivedCount);
              const canDelete =
                canExport &&
                (canManageFarm ||
                  (currentUserId !== null && exp.created_by_user_id === currentUserId));
              return (
                <div
                  key={exp.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-(--lg-ink-primary)">{exp.title}</span>
                      <Badge variant="neutral">
                        <span className="tabular-data">{activeCount} parcels</span>
                      </Badge>
                      {archivedCount > 0 ? (
                        <Badge
                          variant="neutral"
                          className="border-(--lg-badge-insufficient-border) bg-(--lg-badge-insufficient-bg) text-(--lg-badge-insufficient-text)"
                        >
                          <span className="tabular-data">
                            {t("savedArchivedBadge", { count: archivedCount })}
                          </span>
                        </Badge>
                      ) : null}
                      {exp.include_simulated_telemetry ? (
                        <EpistemicBadge badge="SYNTHETIC" />
                      ) : null}
                    </div>
                    {exp.hypothesis_notes ? (
                      <p className="text-(--lg-ink-secondary)">{exp.hypothesis_notes}</p>
                    ) : null}
                    <div className="tabular-data flex flex-wrap gap-3 text-[11px] text-(--lg-ink-muted)">
                      <span>
                        {exp.start_date || exp.end_date
                          ? `${exp.start_date ?? "..."} -> ${exp.end_date ?? "..."}`
                          : "All dates"}
                      </span>
                      <span>{exp.metrics.join(", ")}</span>
                      <span>{formatUtcTimestamp(exp.created_at)}</span>
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={() => onLoadExperiment(exp)}
                    >
                      <Play
                        className="h-3.5 w-3.5 text-(--lg-pine)"
                        strokeWidth={1.75}
                        aria-hidden="true"
                      />
                      {t("loadExperimentButton")}
                    </Button>
                    {canDelete ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => setDeleteTarget(exp)}
                        className="text-(--lg-destructive)"
                      >
                        <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                        {t("deleteExperimentButton")}
                      </Button>
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>
        </DataPanel>
      </CardContent>

      <ConfirmDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        title={t("deleteConfirmTitle")}
        description={
          deleteTarget ? t("deleteConfirmBody", { title: deleteTarget.title }) : undefined
        }
        confirmLabel={t("deleteConfirmAction")}
        variant="destructive"
        loading={isDeleting}
        onConfirm={handleConfirmDelete}
      />
    </Card>
  );
}
