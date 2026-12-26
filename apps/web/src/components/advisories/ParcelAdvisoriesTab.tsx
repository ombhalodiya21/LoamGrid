// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { BellRing, Maximize2, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type AdvisorySchema,
  type FieldTaskSchema,
  type ParcelSummary,
} from "@/lib/api/client";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { Button } from "@/components/ui/button";
import { InlineAlert } from "@/components/ui/inline-alert";
import { AdvisoryCard } from "./AdvisoryCard";
import { FieldTaskList } from "./FieldTaskList";

export interface ParcelAdvisoriesTabProps {
  parcel: ParcelSummary;
  canWriteOperations: boolean;
}

export function ParcelAdvisoriesTab({
  parcel,
  canWriteOperations,
}: ParcelAdvisoriesTabProps) {
  const t = useTranslations("advisories");
  const [reloadSeq, setReloadSeq] = React.useState(0);
  const [evaluating, setEvaluating] = React.useState(false);
  const [evalMessage, setEvalMessage] = React.useState<string | null>(null);
  const [evalError, setEvalError] = React.useState<string | null>(null);

  const [snapshot, setSnapshot] = React.useState<{
    parcelId: string;
    status: DataPanelStatus;
    errorMsg: string | null;
    advisories: AdvisorySchema[];
    tasks: FieldTaskSchema[];
  } | null>(null);

  const reload = React.useCallback(() => {
    setReloadSeq((n) => n + 1);
  }, []);

  React.useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const [advRes, taskRes] = await Promise.all([
          apiClient.GET("/api/v1/farms/{farm_id}/advisories", {
            params: {
              path: { farm_id: parcel.farm_id },
              query: { parcel_id: parcel.id, limit: 50, offset: 0 },
            },
          }),
          apiClient.GET("/api/v1/farms/{farm_id}/tasks", {
            params: {
              path: { farm_id: parcel.farm_id },
              query: { parcel_id: parcel.id, limit: 50, offset: 0 },
            },
          }),
        ]);
        if (cancelled) return;
        if (advRes.data && taskRes.data) {
          setSnapshot({
            parcelId: parcel.id,
            status: "ready",
            errorMsg: null,
            advisories: advRes.data.items,
            tasks: taskRes.data.items,
          });
          return;
        }
        setSnapshot({
          parcelId: parcel.id,
          status: "error",
          errorMsg: extractErrorMessage(advRes.error ?? taskRes.error, t("loadErrorFallback")),
          advisories: [],
          tasks: [],
        });
      } catch (err) {
        if (cancelled) return;
        setSnapshot({
          parcelId: parcel.id,
          status: "error",
          errorMsg: extractErrorMessage(err, t("loadErrorFallback")),
          advisories: [],
          tasks: [],
        });
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [parcel.id, parcel.farm_id, reloadSeq, t]);

  async function handleEvaluateParcel() {
    setEvaluating(true);
    setEvalMessage(null);
    setEvalError(null);
    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/advisories/evaluate", {
        params: { path: { farm_id: parcel.farm_id } },
        body: { parcel_id: parcel.id, async_mode: false },
      });
      if (res.data) {
        setEvalMessage(
          t("evaluateSummarySuccess", {
            created: res.data.created,
            updated: res.data.updated,
            resolved: res.data.resolved,
          }),
        );
        reload();
        return;
      }
      setEvalError(extractErrorMessage(res.error, t("evaluateErrorFallback")));
    } catch (err) {
      setEvalError(extractErrorMessage(err, t("evaluateErrorFallback")));
    } finally {
      setEvaluating(false);
    }
  }

  const activeSnapshot = snapshot?.parcelId === parcel.id ? snapshot : null;
  const status: DataPanelStatus = activeSnapshot ? activeSnapshot.status : "loading";
  const advisories = activeSnapshot?.advisories ?? [];
  const tasks = activeSnapshot?.tasks ?? [];

  return (
    <div className="min-w-0 max-w-full space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold text-(--lg-ink-primary)">
          <BellRing className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
          <span>{t("tabAdvisories")}</span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canWriteOperations ? (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={evaluating}
              onClick={() => void handleEvaluateParcel()}
            >
              <RefreshCw
                className={`h-3.5 w-3.5 text-(--lg-pine) ${evaluating ? "animate-spin" : ""}`}
                strokeWidth={1.75}
                aria-hidden="true"
              />
              {evaluating ? t("evaluatingButton") : t("evaluateParcelButton")}
            </Button>
          ) : null}

          <Link
            href={`/app/advisories?parcelId=${parcel.id}`}
            className="inline-flex min-h-8 items-center gap-1 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-2.5 text-[11px] font-medium text-(--lg-pine) hover:bg-(--lg-surface-muted)"
          >
            <Maximize2 className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
            <span>{t("openInboxLink")}</span>
          </Link>
        </div>
      </div>

      {evalMessage ? <InlineAlert variant="success">{evalMessage}</InlineAlert> : null}
      {evalError ? <InlineAlert variant="error">{evalError}</InlineAlert> : null}

      <DataPanel
        status={status}
        errorMessage={activeSnapshot?.errorMsg ?? null}
        onRetry={reload}
        minHeightClassName="min-h-[120px]"
      >
        <div className="space-y-4">
          {advisories.length === 0 ? (
            <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3.5 text-xs">
              <div className="font-semibold text-(--lg-ink-primary)">{t("emptyTitle")}</div>
              <p className="mt-1 leading-relaxed text-(--lg-ink-secondary)">{t("emptyBody")}</p>
            </div>
          ) : (
            <div className="space-y-2.5">
              {advisories.map((adv) => (
                <AdvisoryCard
                  key={adv.id}
                  advisory={adv}
                  compact
                  canWriteOperations={canWriteOperations}
                  onUpdated={reload}
                  onTaskCreated={reload}
                />
              ))}
            </div>
          )}

          <div className="border-t border-(--lg-border) pt-3">
            <FieldTaskList
              farmId={parcel.farm_id}
              tasks={tasks}
              parcels={[parcel]}
              fixedParcelId={parcel.id}
              canWriteOperations={canWriteOperations}
              onChanged={reload}
            />
          </div>
        </div>
      </DataPanel>
    </div>
  );
}
