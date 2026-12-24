// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type CropPresetSummary,
  type ErrorEnvelope,
  type ParcelSummary,
  type SeasonSummary,
  type SoilComparisonResponse,
  type SoilPropertyCode,
} from "@/lib/api/client";
import { useParcelJobs } from "@/lib/jobs/use-parcel-jobs";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { AsyncJobPill } from "@/components/epistemic/AsyncJobPill";
import { Button } from "@/components/ui/button";
import { InlineAlert } from "@/components/ui/inline-alert";
import { NutrientBalanceCard } from "./NutrientBalanceCard";
import { SoilBaselineCard } from "./SoilBaselineCard";
import { SoilComparisonChart } from "./SoilComparisonChart";
import { SoilLabCsvImportDialog } from "./SoilLabCsvImportDialog";
import { SoilLabSamplesPanel } from "./SoilLabSamplesPanel";

export interface ParcelSoilTabProps {
  parcel: ParcelSummary;
  cropPresets: CropPresetSummary[];
  activeYearSeason: SeasonSummary | null;
  preferredUnits: PreferredUnitSystem;
  canTriggerAnalysis: boolean;
  canWriteOperations: boolean;
  onSoilSamplesChanged?: () => void;
}

export function ParcelSoilTab({
  parcel,
  cropPresets,
  activeYearSeason,
  preferredUnits,
  canTriggerAnalysis,
  canWriteOperations,
  onSoilSamplesChanged,
}: ParcelSoilTabProps) {
  const ts = useTranslations("soil");
  const te = useTranslations("enrichment");

  const {
    latestByType,
    isRefreshing,
    refreshError,
    triggerRefresh,
  } = useParcelJobs(parcel.id, {
    loadErrorFallback: te("loadErrorFallback"),
    refreshErrorFallback: te("refreshErrorFallback"),
    retryErrorFallback: te("retryErrorFallback"),
  });

  const soilJob = latestByType["enrichment.soil_baseline"];
  const prevJobMarkerRef = React.useRef<string | null>(null);

  const [selectedProperty, setSelectedProperty] = React.useState<SoilPropertyCode>("phh2o");
  const [comparison, setComparison] = React.useState<SoilComparisonResponse | null>(null);
  const [loadedParcelId, setLoadedParcelId] = React.useState<string | null>(null);
  const [isRefreshingFetch, setIsRefreshingFetch] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [requestId, setRequestId] = React.useState<string | null>(null);
  const [csvImportOpen, setCsvImportOpen] = React.useState(false);

  const seqRef = React.useRef(0);

  const loadComparison = React.useCallback(
    async (signal?: AbortSignal) => {
      const seq = ++seqRef.current;
      try {
        const res = await apiClient.GET("/api/v1/parcels/{parcel_id}/soil/comparison", {
          params: { path: { parcel_id: parcel.id } },
          signal,
        });
        if (signal?.aborted || seq !== seqRef.current) return;

        if (res.data) {
          setComparison(res.data);
          setLoadedParcelId(parcel.id);
          setErrorMsg(null);
          setRequestId(null);
        } else {
          const errEnv = res.error as Partial<ErrorEnvelope> | undefined;
          setErrorMsg(extractErrorMessage(res.error, ts("loadErrorFallback")));
          setRequestId(errEnv?.error?.request_id ?? null);
          setLoadedParcelId(parcel.id);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (signal?.aborted || seq !== seqRef.current) return;
        setErrorMsg(extractErrorMessage(err, ts("loadErrorFallback")));
        setLoadedParcelId(parcel.id);
      } finally {
        if (!signal?.aborted && seq === seqRef.current) {
          setIsRefreshingFetch(false);
        }
      }
    },
    [parcel.id, ts],
  );

  const refreshComparison = React.useCallback(() => {
    setIsRefreshingFetch(true);
    void loadComparison();
  }, [loadComparison]);

  React.useEffect(() => {
    const controller = new AbortController();
    const seq = ++seqRef.current;
    apiClient
      .GET("/api/v1/parcels/{parcel_id}/soil/comparison", {
        params: { path: { parcel_id: parcel.id } },
        signal: controller.signal,
      })
      .then((res) => {
        if (controller.signal.aborted || seq !== seqRef.current) return;
        if (res.data) {
          setComparison(res.data);
          setLoadedParcelId(parcel.id);
          setErrorMsg(null);
          setRequestId(null);
        } else {
          const errEnv = res.error as Partial<ErrorEnvelope> | undefined;
          setErrorMsg(extractErrorMessage(res.error, ts("loadErrorFallback")));
          setRequestId(errEnv?.error?.request_id ?? null);
          setLoadedParcelId(parcel.id);
        }
      })
      .catch((err) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (controller.signal.aborted || seq !== seqRef.current) return;
        setErrorMsg(extractErrorMessage(err, ts("loadErrorFallback")));
        setLoadedParcelId(parcel.id);
      })
      .finally(() => {
        if (!controller.signal.aborted && seq === seqRef.current) {
          setIsRefreshingFetch(false);
        }
      });
    return () => controller.abort();
  }, [parcel.id, ts]);

  React.useEffect(() => {
    if (!soilJob) return;
    const marker = `${soilJob.id}:${soilJob.status}:${soilJob.finished_at ?? ""}`;
    if (
      prevJobMarkerRef.current !== null &&
      prevJobMarkerRef.current !== marker &&
      soilJob.status === "succeeded"
    ) {
      void loadComparison();
    }
    prevJobMarkerRef.current = marker;
  }, [soilJob, loadComparison]);

  const activeComparison = loadedParcelId === parcel.id ? comparison : null;
  const activeLoading = isRefreshingFetch || loadedParcelId !== parcel.id;

  return (
    <div className="space-y-3.5">
      {/* Header + Manual SoilGrids Refresh */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
              {ts("title")}
            </h3>
            {soilJob ? <AsyncJobPill status={soilJob.status} /> : null}
          </div>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{ts("subtitle")}</p>
        </div>

        <Button
          variant="secondary"
          size="sm"
          disabled={!canTriggerAnalysis || isRefreshing}
          title={!canTriggerAnalysis ? ts("refreshTooltipDisabled") : undefined}
          onClick={() => void triggerRefresh(["soilgrids"], true)}
          className="shrink-0"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 text-(--lg-pine) ${isRefreshing ? "animate-spin" : ""}`}
            strokeWidth={1.75}
            aria-hidden="true"
          />
          {isRefreshing ? ts("refreshingButton") : ts("refreshButton")}
        </Button>
      </div>

      {refreshError ? <InlineAlert variant="error">{refreshError}</InlineAlert> : null}

      <SoilBaselineCard
        response={activeComparison?.modeled_baseline ?? null}
        isLoading={activeLoading}
        error={errorMsg}
        requestId={requestId}
        selectedProperty={selectedProperty}
        onSelectProperty={setSelectedProperty}
        onRetry={() => refreshComparison()}
      />

      <SoilComparisonChart
        comparison={activeComparison}
        selectedProperty={selectedProperty}
      />

      <SoilLabSamplesPanel
        parcel={parcel}
        samplesResponse={activeComparison?.measured_lab_samples ?? null}
        canWriteOperations={canWriteOperations}
        onSamplesUpdated={() => {
          refreshComparison();
          onSoilSamplesChanged?.();
        }}
        onOpenCsvImport={() => setCsvImportOpen(true)}
      />

      <NutrientBalanceCard
        parcel={parcel}
        cropPresets={cropPresets}
        activeYearSeason={activeYearSeason}
        preferredUnits={preferredUnits}
      />

      <SoilLabCsvImportDialog
        open={csvImportOpen}
        onOpenChange={setCsvImportOpen}
        parcelId={parcel.id}
        onImported={() => {
          refreshComparison();
          onSoilSamplesChanged?.();
        }}
      />
    </div>
  );
}
