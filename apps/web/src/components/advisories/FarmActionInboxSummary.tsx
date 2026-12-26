// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, BellRing, CheckSquare } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type AdvisoryListResponse,
  type FieldTaskListResponse,
} from "@/lib/api/client";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import type { EpistemicBadgeVariant } from "@/lib/api/provenance";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export interface FarmActionInboxSummaryProps {
  farmId: string;
}

function safeBadge(raw: string): EpistemicBadgeVariant {
  if (
    raw === "ESTIMATED" ||
    raw === "MEASURED" ||
    raw === "SYNTHETIC" ||
    raw === "PROVISIONAL" ||
    raw === "INSUFFICIENT_INPUTS" ||
    raw === "UNAVAILABLE"
  ) {
    return raw;
  }
  return "PROVISIONAL";
}

export function FarmActionInboxSummary({ farmId }: FarmActionInboxSummaryProps) {
  const t = useTranslations("advisories");
  const tt = useTranslations("tasks");
  const [reloadSeq, setReloadSeq] = React.useState(0);
  const [snapshot, setSnapshot] = React.useState<{
    farmId: string;
    status: DataPanelStatus;
    errorMsg: string | null;
    advisories: AdvisoryListResponse | null;
    tasks: FieldTaskListResponse | null;
  } | null>(null);

  React.useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const [advRes, taskRes] = await Promise.all([
          apiClient.GET("/api/v1/farms/{farm_id}/advisories", {
            params: {
              path: { farm_id: farmId },
              query: { status: "open", limit: 3, offset: 0 },
            },
          }),
          apiClient.GET("/api/v1/farms/{farm_id}/tasks", {
            params: {
              path: { farm_id: farmId },
              query: { limit: 5, offset: 0 },
            },
          }),
        ]);
        if (cancelled) return;
        if (advRes.data && taskRes.data) {
          setSnapshot({
            farmId,
            status: "ready",
            errorMsg: null,
            advisories: advRes.data,
            tasks: taskRes.data,
          });
          return;
        }
        setSnapshot({
          farmId,
          status: "error",
          errorMsg: extractErrorMessage(advRes.error ?? taskRes.error, t("loadErrorFallback")),
          advisories: null,
          tasks: null,
        });
      } catch (err) {
        if (cancelled) return;
        setSnapshot({
          farmId,
          status: "error",
          errorMsg: extractErrorMessage(err, t("loadErrorFallback")),
          advisories: null,
          tasks: null,
        });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [farmId, reloadSeq, t]);

  const active = snapshot?.farmId === farmId ? snapshot : null;
  const status: DataPanelStatus = active ? active.status : "loading";
  const advisories = active?.advisories ?? null;
  const tasks = active?.tasks ?? null;
  const openTasksCount = (tasks?.todo_count ?? 0) + (tasks?.in_progress_count ?? 0);
  const openAdvisories = advisories?.items.slice(0, 3) ?? [];
  const openTasks =
    tasks?.items
      .filter((item) => item.status === "todo" || item.status === "in_progress")
      .slice(0, 3) ?? [];

  return (
    <Card data-testid="farm-action-inbox-summary">
      <CardHeader className="flex-wrap items-center justify-between gap-3">
        <div className="space-y-0.5">
          <CardTitle className="flex items-center gap-2">
            <BellRing className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            <span>{t("openSummaryTitle")}</span>
          </CardTitle>
          <p className="text-xs text-(--lg-ink-secondary)">{t("openSummarySubtitle")}</p>
        </div>

        <Link
          href="/app/advisories"
          className="inline-flex shrink-0 items-center gap-1 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 py-1.5 text-xs font-semibold text-(--lg-pine) transition-colors duration-150 hover:bg-(--lg-surface-muted)"
        >
          <span>{t("openInboxLink")}</span>
          <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
        </Link>
      </CardHeader>

      <CardContent>
        <DataPanel
          status={status}
          errorMessage={active?.errorMsg ?? null}
          onRetry={() => setReloadSeq((n) => n + 1)}
          minHeightClassName="min-h-[84px]"
        >
          <div className="space-y-3">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3 py-2.5">
                <div className="text-[11px] font-medium text-(--lg-ink-secondary)">
                  {t("openAdvisoriesMetric")}
                </div>
                <div className="mt-1 flex items-baseline justify-between gap-2">
                  <span className="tabular-data text-lg font-semibold text-(--lg-ink-primary)">
                    {advisories?.open_total ?? 0}
                  </span>
                  <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
                    {t("highModerateBreakdown", {
                      high: advisories?.open_high ?? 0,
                      moderate: advisories?.open_moderate ?? 0,
                    })}
                  </span>
                </div>
              </div>

              <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3 py-2.5">
                <div className="text-[11px] font-medium text-(--lg-ink-secondary)">
                  {t("dueOverdueTasksMetric")}
                </div>
                <div className="mt-1 flex items-baseline justify-between gap-2">
                  <span className="tabular-data text-lg font-semibold text-(--lg-ink-primary)">
                    {openTasksCount}
                  </span>
                  <span className="tabular-data inline-flex items-center gap-1 text-[11px] text-(--lg-ink-muted)">
                    <CheckSquare className="h-3 w-3 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                    {t("overdueCountLabel", { count: tasks?.overdue_count ?? 0 })}
                  </span>
                </div>
              </div>
            </div>

            {openAdvisories.length > 0 ? (
              <div className="divide-y divide-(--lg-border) rounded-[8px] border border-(--lg-border) bg-(--lg-surface)">
                {openAdvisories.map((item) => (
                  <div
                    key={item.id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs"
                  >
                    <div className="flex min-w-0 flex-1 items-center gap-2">
                      <EpistemicBadge badge={safeBadge(item.epistemic_badge)} />
                      <span className="truncate font-medium text-(--lg-ink-primary)">
                        {item.title}
                      </span>
                    </div>
                    <span
                      style={
                        item.severity === "high"
                          ? {
                              backgroundColor: "var(--lg-badge-inspect-bg)",
                              borderColor: "var(--lg-badge-inspect-border)",
                              color: "var(--lg-badge-inspect-text)",
                            }
                          : item.severity === "moderate"
                            ? {
                                backgroundColor: "var(--lg-badge-provisional-bg)",
                                borderColor: "var(--lg-badge-provisional-border)",
                                color: "var(--lg-badge-provisional-text)",
                              }
                            : {
                                backgroundColor: "var(--lg-surface-muted)",
                                borderColor: "var(--lg-border)",
                                color: "var(--lg-ink-secondary)",
                              }
                      }
                      className="inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold tracking-[0.03em]"
                    >
                      {t(`severity.${item.severity}`)}
                    </span>
                  </div>
                ))}
              </div>
            ) : null}

            {openTasks.length > 0 ? (
              <div className="divide-y divide-(--lg-border) rounded-[8px] border border-(--lg-border) bg-(--lg-surface)">
                {openTasks.map((task) => (
                  <div
                    key={task.id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs"
                  >
                    <div className="flex min-w-0 flex-1 items-center gap-2">
                      <span className="inline-flex shrink-0 items-center rounded-full border border-(--lg-border) bg-(--lg-surface-muted) px-2 py-0.5 text-[11px] font-medium text-(--lg-ink-secondary)">
                        {tt(`status.${task.status}`)}
                      </span>
                      <span className="truncate font-medium text-(--lg-ink-primary)">
                        {task.title}
                      </span>
                    </div>
                    <div className="tabular-data flex shrink-0 items-center gap-2 text-[11px] text-(--lg-ink-muted)">
                      {task.due_date ? (
                        <span>
                          {tt("dueDatePrefix")}: {task.due_date}
                        </span>
                      ) : null}
                      <span
                        style={
                          task.priority === "urgent" || task.priority === "high"
                            ? {
                                backgroundColor: "var(--lg-badge-inspect-bg)",
                                borderColor: "var(--lg-badge-inspect-border)",
                                color: "var(--lg-badge-inspect-text)",
                              }
                            : {
                                backgroundColor: "var(--lg-surface-muted)",
                                borderColor: "var(--lg-border)",
                                color: "var(--lg-ink-secondary)",
                              }
                        }
                        className="inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold tracking-[0.03em]"
                      >
                        {tt(`priority.${task.priority}`)}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            ) : null}

            {openAdvisories.length === 0 && openTasks.length === 0 ? (
              <p className="text-xs text-(--lg-ink-muted)">{t("summaryEmptyBody")}</p>
            ) : null}
          </div>
        </DataPanel>
      </CardContent>
    </Card>
  );
}
