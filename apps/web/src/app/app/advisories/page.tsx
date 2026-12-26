// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { BellRing, Mail, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type AdvisorySeverity,
  type AdvisoryStatus,
  type AdvisorySchema,
  type ErrorEnvelope,
  type FieldTaskSchema,
  type ParcelSummary,
} from "@/lib/api/client";
import { useFarms } from "@/lib/workspace/farm-context";
import { useFarmPermissions } from "@/lib/workspace/permissions";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { AdvisoryCard } from "@/components/advisories/AdvisoryCard";
import { FieldTaskList } from "@/components/advisories/FieldTaskList";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

function ActionInboxInner() {
  const t = useTranslations("advisories");
  const tf = useTranslations("farms");
  const searchParams = useSearchParams();
  const initialParcelFilter = searchParams.get("parcelId") ?? "";

  const {
    farms,
    activeFarm,
    activeFarmId,
    isLoading: farmsLoading,
    error: farmsError,
    refreshFarms,
  } = useFarms();
  const permissions = useFarmPermissions();

  const [activeTab, setActiveTab] = React.useState<"advisories" | "tasks">("advisories");
  const [statusFilter, setStatusFilter] = React.useState<string>("");
  const [severityFilter, setSeverityFilter] = React.useState<string>("");
  const [parcelFilter, setParcelFilter] = React.useState<string>(initialParcelFilter);
  const [includeSnoozed, setIncludeSnoozed] = React.useState(false);

  const [evaluating, setEvaluating] = React.useState(false);
  const [evalMessage, setEvalMessage] = React.useState<string | null>(null);
  const [evalError, setEvalError] = React.useState<string | null>(null);

  const [reloadSeq, setReloadSeq] = React.useState(0);
  const [snapshot, setSnapshot] = React.useState<{
    farmId: string;
    status: DataPanelStatus;
    errorMsg: string | null;
    requestId: string | null;
    advisories: AdvisorySchema[];
    openHigh: number;
    openModerate: number;
    openTotal: number;
    tasks: FieldTaskSchema[];
    todoCount: number;
    overdueCount: number;
    parcels: ParcelSummary[];
  } | null>(null);

  const reloadAll = React.useCallback(() => {
    setReloadSeq((n) => n + 1);
  }, []);

  React.useEffect(() => {
    if (!activeFarmId) return;
    let cancelled = false;
    void (async () => {
      try {
        const [advRes, taskRes, parcelRes] = await Promise.all([
          apiClient.GET("/api/v1/farms/{farm_id}/advisories", {
            params: {
              path: { farm_id: activeFarmId },
              query: {
                parcel_id: parcelFilter || undefined,
                status: (statusFilter || undefined) as AdvisoryStatus | undefined,
                severity: (severityFilter || undefined) as AdvisorySeverity | undefined,
                include_snoozed: includeSnoozed,
                limit: 100,
                offset: 0,
              },
            },
          }),
          apiClient.GET("/api/v1/farms/{farm_id}/tasks", {
            params: {
              path: { farm_id: activeFarmId },
              query: {
                parcel_id: parcelFilter || undefined,
                limit: 100,
                offset: 0,
              },
            },
          }),
          apiClient.GET("/api/v1/farms/{farm_id}/parcels", {
            params: {
              path: { farm_id: activeFarmId },
              query: { limit: 100, offset: 0 },
            },
          }),
        ]);

        if (cancelled) return;
        if (advRes.data && taskRes.data) {
          setSnapshot({
            farmId: activeFarmId,
            status: "ready",
            errorMsg: null,
            requestId: null,
            advisories: advRes.data.items,
            openHigh: advRes.data.open_high,
            openModerate: advRes.data.open_moderate,
            openTotal: advRes.data.open_total,
            tasks: taskRes.data.items,
            todoCount: taskRes.data.todo_count + taskRes.data.in_progress_count,
            overdueCount: taskRes.data.overdue_count,
            parcels: parcelRes.data?.items ?? [],
          });
          return;
        }
        const errPayload = advRes.error ?? taskRes.error;
        const errEnv = errPayload as Partial<ErrorEnvelope> | undefined;
        setSnapshot({
          farmId: activeFarmId,
          status: "error",
          errorMsg: extractErrorMessage(errPayload, t("loadErrorFallback")),
          requestId: errEnv?.error?.request_id ?? null,
          advisories: [],
          openHigh: 0,
          openModerate: 0,
          openTotal: 0,
          tasks: [],
          todoCount: 0,
          overdueCount: 0,
          parcels: [],
        });
      } catch (err) {
        if (cancelled) return;
        setSnapshot({
          farmId: activeFarmId,
          status: "provider_unavailable",
          errorMsg: extractErrorMessage(err, t("loadErrorFallback")),
          requestId: null,
          advisories: [],
          openHigh: 0,
          openModerate: 0,
          openTotal: 0,
          tasks: [],
          todoCount: 0,
          overdueCount: 0,
          parcels: [],
        });
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [activeFarmId, parcelFilter, statusFilter, severityFilter, includeSnoozed, reloadSeq, t]);

  async function handleEvaluateNow() {
    if (!activeFarmId) return;
    setEvaluating(true);
    setEvalMessage(null);
    setEvalError(null);
    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/advisories/evaluate", {
        params: { path: { farm_id: activeFarmId } },
        body: { parcel_id: parcelFilter || null, async_mode: false },
      });
      if (res.data) {
        setEvalMessage(
          t("evaluateSummarySuccess", {
            created: res.data.created,
            updated: res.data.updated,
            resolved: res.data.resolved,
          }),
        );
        reloadAll();
        return;
      }
      setEvalError(extractErrorMessage(res.error, t("evaluateErrorFallback")));
    } catch (err) {
      setEvalError(extractErrorMessage(err, t("evaluateErrorFallback")));
    } finally {
      setEvaluating(false);
    }
  }

  const active = activeFarmId && snapshot?.farmId === activeFarmId ? snapshot : null;
  const dataStatus: DataPanelStatus = active ? active.status : "loading";
  const advisories = active?.advisories ?? [];
  const tasks = active?.tasks ?? [];
  const parcels = active?.parcels ?? [];

  return (
    <div className="min-w-0 max-w-full space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-display flex items-center gap-2 text-2xl font-semibold tracking-[-0.02em] text-(--lg-ink-primary)">
              <BellRing className="h-5 w-5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              <span>{t("pageTitle")}</span>
            </h1>
            {activeFarm ? (
              <>
                <Badge variant="neutral">{activeFarm.name}</Badge>
                <Badge variant="pine">{tf(`roles.${activeFarm.my_role}`)}</Badge>
              </>
            ) : null}
          </div>
          <p className="text-sm text-(--lg-ink-secondary)">{t("pageSubtitle")}</p>
        </div>

        {activeFarm ? (
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/app/settings/profile"
              className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs font-medium text-(--lg-ink-primary) transition-colors duration-150 hover:bg-(--lg-surface-muted)"
            >
              <Mail className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              <span>{t("digestSettingsLink")}</span>
            </Link>

            {permissions.canWriteOperations ? (
              <Button
                type="button"
                variant="primary"
                size="sm"
                disabled={evaluating}
                onClick={() => void handleEvaluateNow()}
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${evaluating ? "animate-spin" : ""}`}
                  strokeWidth={1.75}
                  aria-hidden="true"
                />
                {evaluating ? t("evaluatingButton") : t("evaluateNowButton")}
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>

      <DataPanel
        status={farmsLoading ? "loading" : farmsError ? "error" : "ready"}
        errorMessage={farmsError}
        onRetry={() => void refreshFarms()}
      >
        {farms.length === 0 || !activeFarm ? (
          <Card className="max-w-xl">
            <CardHeader>
              <CardTitle>{t("noFarmTitle")}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm text-(--lg-ink-secondary)">{t("noFarmBody")}</p>
              <Link
                href="/app"
                className="inline-flex h-9 items-center rounded-[8px] bg-(--lg-pine) px-4 text-sm font-medium text-(--lg-ink-inverse) hover:bg-(--lg-pine-hover)"
              >
                {t("goToFarmsButton")}
              </Link>
            </CardContent>
          </Card>
        ) : (
          <div className="space-y-5">
            {!permissions.canWriteOperations ? (
              <InlineAlert variant="info">
                {t("readOnlyBanner", { role: activeFarm.my_role })}
              </InlineAlert>
            ) : null}

            {evalMessage ? <InlineAlert variant="success">{evalMessage}</InlineAlert> : null}
            {evalError ? <InlineAlert variant="error">{evalError}</InlineAlert> : null}

            <DataPanel
              status={dataStatus}
              errorMessage={active?.errorMsg ?? null}
              requestId={active?.requestId ?? null}
              onRetry={reloadAll}
              loadingSkeletonCount={3}
            >
              <Tabs
                value={activeTab}
                onValueChange={(v) => setActiveTab(v as "advisories" | "tasks")}
              >
                <TabsList className="flex w-full overflow-x-auto">
                  <TabsTrigger value="advisories" className="shrink-0 gap-1.5">
                    <span>{t("tabAdvisories")}</span>
                    <span className="tabular-data rounded-full bg-(--lg-surface-muted) px-2 py-0.5 text-[11px] font-semibold">
                      {active?.openTotal ?? 0}
                    </span>
                  </TabsTrigger>
                  <TabsTrigger value="tasks" className="shrink-0 gap-1.5">
                    <span>{t("tabTasks")}</span>
                    <span className="tabular-data rounded-full bg-(--lg-surface-muted) px-2 py-0.5 text-[11px] font-semibold">
                      {active?.todoCount ?? 0}
                    </span>
                  </TabsTrigger>
                </TabsList>

                <TabsContent value="advisories" className="space-y-4 pt-2">
                  {/* Filters */}
                  <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
                    <select
                      aria-label={t("filterStatusLabel")}
                      value={statusFilter}
                      onChange={(e) => setStatusFilter(e.target.value)}
                      className="h-9 min-w-0 max-w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                    >
                      <option value="">{t("allStatusesOption")}</option>
                      <option value="open">{t("status.open")}</option>
                      <option value="acknowledged">{t("status.acknowledged")}</option>
                      <option value="resolved">{t("status.resolved")}</option>
                      <option value="dismissed">{t("status.dismissed")}</option>
                    </select>

                    <select
                      aria-label={t("filterSeverityLabel")}
                      value={severityFilter}
                      onChange={(e) => setSeverityFilter(e.target.value)}
                      className="h-9 min-w-0 max-w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                    >
                      <option value="">{t("allSeveritiesOption")}</option>
                      <option value="high">{t("severity.high")}</option>
                      <option value="moderate">{t("severity.moderate")}</option>
                      <option value="info">{t("severity.info")}</option>
                    </select>

                    <select
                      aria-label={t("filterParcelLabel")}
                      value={parcelFilter}
                      onChange={(e) => setParcelFilter(e.target.value)}
                      className="h-9 min-w-0 max-w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
                    >
                      <option value="">{t("allParcelsOption")}</option>
                      {parcels.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name}
                        </option>
                      ))}
                    </select>

                    <label className="inline-flex h-9 items-center gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-3 text-xs text-(--lg-ink-secondary)">
                      <input
                        type="checkbox"
                        checked={includeSnoozed}
                        onChange={(e) => setIncludeSnoozed(e.target.checked)}
                        className="h-3.5 w-3.5 rounded border-(--lg-border-strong) accent-(--lg-pine)"
                      />
                      <span>{t("includeSnoozedLabel")}</span>
                    </label>
                  </div>

                  {advisories.length === 0 ? (
                    <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 text-center">
                      <p className="font-display text-sm font-semibold text-(--lg-ink-primary)">
                        {t("emptyTitle")}
                      </p>
                      <p className="mx-auto mt-1.5 max-w-xl text-xs leading-relaxed text-(--lg-ink-secondary)">
                        {t("emptyBody")}
                      </p>
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {advisories.map((adv) => (
                        <AdvisoryCard
                          key={adv.id}
                          advisory={adv}
                          canWriteOperations={permissions.canWriteOperations}
                          onUpdated={reloadAll}
                          onTaskCreated={() => {
                            reloadAll();
                          }}
                        />
                      ))}
                    </div>
                  )}
                </TabsContent>

                <TabsContent value="tasks" className="pt-2">
                  <FieldTaskList
                    farmId={activeFarm.id}
                    tasks={tasks}
                    parcels={parcels}
                    canWriteOperations={permissions.canWriteOperations}
                    onChanged={reloadAll}
                  />
                </TabsContent>
              </Tabs>
            </DataPanel>
          </div>
        )}
      </DataPanel>
    </div>
  );
}

export default function AdvisoriesInboxPage() {
  return (
    <React.Suspense fallback={<div className="min-h-[240px]" />}>
      <ActionInboxInner />
    </React.Suspense>
  );
}
