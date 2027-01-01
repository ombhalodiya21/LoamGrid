// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowRight, FlaskConical, HardDrive, LineChart as LineChartIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  type CreateResearchExportRequest,
  type FarmQuotaStatusResponse,
  type ParcelSummary,
} from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";
import { useFarmExports } from "@/lib/exports/use-farm-exports";
import { useFarms } from "@/lib/workspace/farm-context";
import { useFarmPermissions } from "@/lib/workspace/permissions";
import { CooperativeBenchmarksPanel } from "@/components/research/CooperativeBenchmarksPanel";
import { ExportBuilderCard } from "@/components/research/ExportBuilderCard";
import { ExportHistoryTable } from "@/components/research/ExportHistoryTable";
import {
  MultiParcelComparisonPanel,
  type LoadedExperimentSelection,
} from "@/components/research/MultiParcelComparisonPanel";
import { ProvenanceManifestPreview } from "@/components/research/ProvenanceManifestPreview";
import { SavedExperimentsList } from "@/components/research/SavedExperimentsList";
import { DataPanel } from "@/components/epistemic/DataPanel";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

interface FarmContextMeta {
  farmId: string;
  parcels: ParcelSummary[];
  quotas: FarmQuotaStatusResponse | null;
}

async function fetchFarmContextMeta(farmId: string): Promise<FarmContextMeta | null> {
  try {
    const [parcelsRes, quotasRes] = await Promise.all([
      apiClient.GET("/api/v1/farms/{farm_id}/parcels", {
        params: { path: { farm_id: farmId }, query: { limit: 100, offset: 0 } },
      }),
      apiClient.GET("/api/v1/farms/{farm_id}/quotas", {
        params: { path: { farm_id: farmId } },
      }),
    ]);
    return {
      farmId,
      parcels: parcelsRes.data ? parcelsRes.data.items : [],
      quotas: quotasRes.data ?? null,
    };
  } catch {
    return null;
  }
}

export default function ResearchWorkspacePage() {
  return (
    <React.Suspense fallback={null}>
      <ResearchWorkspaceInner />
    </React.Suspense>
  );
}

function ResearchWorkspaceInner() {
  const tr = useTranslations("research");
  const tf = useTranslations("farms");
  const te = useTranslations("exports");
  const ta = useTranslations("analytics");
  const searchParams = useSearchParams();

  const { user } = useAuth();
  const {
    farms,
    activeFarm,
    activeFarmId,
    isLoading: farmsLoading,
    error: farmsError,
    refreshFarms,
  } = useFarms();
  const permissions = useFarmPermissions();

  const initialTab =
    searchParams?.get("tab") === "benchmarks"
      ? "benchmarks"
      : searchParams?.get("tab") === "comparisons"
        ? "comparisons"
        : "exports";
  const [activeTab, setActiveTab] = React.useState<"exports" | "comparisons" | "benchmarks">(
    initialTab,
  );
  const [metaState, setMetaState] = React.useState<FarmContextMeta | null>(null);
  const [expRefreshToken, setExpRefreshToken] = React.useState<number>(0);
  const [loadedExperiment, setLoadedExperiment] =
    React.useState<LoadedExperimentSelection | null>(null);

  const reloadMeta = React.useCallback((farmId: string) => {
    void fetchFarmContextMeta(farmId).then((result) => {
      if (result) {
        setMetaState(result);
      }
    });
  }, []);

  React.useEffect(() => {
    if (!activeFarmId) return;
    let cancelled = false;
    void fetchFarmContextMeta(activeFarmId).then((result) => {
      if (!cancelled && result) {
        setMetaState(result);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [activeFarmId]);

  const parcels = React.useMemo(
    () => (activeFarmId && metaState?.farmId === activeFarmId ? metaState.parcels : []),
    [activeFarmId, metaState],
  );
  const quotas =
    activeFarmId && metaState?.farmId === activeFarmId ? metaState.quotas : null;

  const handleSettledChange = React.useCallback(() => {
    if (activeFarmId) {
      reloadMeta(activeFarmId);
    }
  }, [activeFarmId, reloadMeta]);

  const farmExports = useFarmExports(activeFarmId, {
    loadErrorFallback: te("loadErrorFallback"),
    createErrorFallback: te("createErrorFallback"),
    downloadErrorFallback: te("downloadErrorFallback"),
    downloadExpiredFallback: te("downloadExpiredFallback"),
    deleteErrorFallback: te("deleteErrorFallback"),
    onSettledChange: handleSettledChange,
  });

  async function handleCreateExport(payload: CreateResearchExportRequest) {
    await farmExports.createExport(payload);
  }

  const storageUsedMb = quotas?.storage_mb_used ?? 0;
  const storageLimitMb = quotas?.limits.max_storage_mb ?? activeFarm?.quotas.max_storage_mb ?? 250;
  const storageRatio = storageLimitMb > 0 ? Math.min(1, storageUsedMb / storageLimitMb) : 0;
  const preferredUnits = user?.preferred_units === "imperial" ? "imperial" : "metric";

  return (
    <div className="min-w-0 max-w-full space-y-6">
      {/* Page Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-display flex items-center gap-2 text-2xl font-semibold tracking-[-0.02em] text-(--lg-ink-primary)">
              <FlaskConical
                className="h-5 w-5 text-(--lg-pine)"
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <span>{tr("pageTitle")}</span>
            </h1>
            {activeFarm ? (
              <Badge variant="pine">{tf(`roles.${activeFarm.my_role}`)}</Badge>
            ) : null}
          </div>
          <p className="text-sm text-(--lg-ink-secondary)">{tr("pageSubtitle")}</p>
        </div>

        {activeFarm ? (
          <div className="flex flex-wrap items-center gap-3">
            <Link
              href="/app/analytics"
              className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs font-semibold text-(--lg-pine) transition-colors duration-150 hover:bg-(--lg-surface-muted)"
            >
              <LineChartIcon className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              <span>{ta("entryLinkLabel")}</span>
              <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            </Link>
            <div className="w-full rounded-[12px] border border-(--lg-border) bg-(--lg-surface) px-3.5 py-2.5 text-xs sm:w-auto sm:min-w-[220px]">
              <div className="flex items-center justify-between gap-3">
                <span className="inline-flex items-center gap-1.5 font-medium text-(--lg-ink-secondary)">
                  <HardDrive
                    className="h-3.5 w-3.5 text-(--lg-ink-muted)"
                    strokeWidth={1.75}
                    aria-hidden="true"
                  />
                  {tr("storageMeterLabel")}
                </span>
                <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                  {tr("storageMeterValue", {
                    used: storageUsedMb.toFixed(1),
                    limit: storageLimitMb.toFixed(0),
                  })}
                </span>
              </div>
              <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-(--lg-surface-muted)">
                <div
                  style={{ width: `${Math.round(storageRatio * 100)}%` }}
                  className="h-full rounded-full bg-(--lg-pine) transition-all duration-150"
                />
              </div>
            </div>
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
              <CardTitle>{tr("noFarmTitle")}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm text-(--lg-ink-secondary)">{tr("noFarmBody")}</p>
              <Link
                href="/app"
                className="inline-flex h-9 items-center rounded-[8px] bg-(--lg-pine) px-4 text-sm font-medium text-(--lg-ink-inverse) transition-colors duration-150 hover:bg-(--lg-pine-hover)"
              >
                {tr("goToFarmsButton")}
              </Link>
            </CardContent>
          </Card>
        ) : (
          <Tabs
            value={activeTab}
            onValueChange={(val) =>
              setActiveTab(val as "exports" | "comparisons" | "benchmarks")
            }
          >
            <TabsList className="flex min-w-0 max-w-full flex-wrap items-center gap-1">
              <TabsTrigger value="exports" className="min-h-11 shrink-0 whitespace-nowrap">
                {tr("tabExports")}
              </TabsTrigger>
              <TabsTrigger value="comparisons" className="min-h-11 shrink-0 whitespace-nowrap">
                {tr("tabComparisons")}
              </TabsTrigger>
              <TabsTrigger value="benchmarks" className="min-h-11 shrink-0 whitespace-nowrap">
                {tr("tabBenchmarks")}
              </TabsTrigger>
            </TabsList>

            <TabsContent value="exports" className="space-y-6">
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
                <div className="min-w-0 lg:col-span-7">
                  <ExportBuilderCard
                    farmId={activeFarm.id}
                    parcels={parcels}
                    canExport={permissions.canExport}
                    isSubmitting={farmExports.isCreating}
                    actionError={farmExports.createActionError}
                    onSubmit={handleCreateExport}
                  />
                </div>
                <div className="min-w-0 lg:col-span-5">
                  <ProvenanceManifestPreview />
                </div>
              </div>

              <ExportHistoryTable
                exports={farmExports.exports}
                isLoading={farmExports.isLoading}
                error={farmExports.error}
                requestId={farmExports.requestId}
                actionError={farmExports.historyActionError}
                actionErrorVariant={farmExports.historyActionVariant}
                currentUserId={user?.id ?? null}
                canManageFarm={permissions.canManageFarm}
                canExport={permissions.canExport}
                downloadingId={farmExports.downloadingId}
                deletingId={farmExports.deletingId}
                onRefresh={() => void farmExports.reload()}
                onDownload={farmExports.requestDownload}
                onDelete={farmExports.deleteExport}
              />
            </TabsContent>

            <TabsContent value="comparisons" className="space-y-6">
              <MultiParcelComparisonPanel
                key={`${activeFarm.id}:${loadedExperiment?.nonce ?? "default"}`}
                farmId={activeFarm.id}
                parcels={parcels}
                canExport={permissions.canExport}
                preferredUnits={preferredUnits}
                loadedExperiment={loadedExperiment}
                onExperimentSaved={() => setExpRefreshToken((n) => n + 1)}
              />

              <SavedExperimentsList
                farmId={activeFarm.id}
                refreshToken={expRefreshToken}
                currentUserId={user?.id ?? null}
                canManageFarm={permissions.canManageFarm}
                canExport={permissions.canExport}
                onLoadExperiment={(exp) => {
                  setLoadedExperiment({ experiment: exp, nonce: Date.now() });
                }}
              />
            </TabsContent>

            <TabsContent value="benchmarks" className="space-y-6">
              <CooperativeBenchmarksPanel
                farmId={activeFarm.id}
                canManageFarm={permissions.canManageFarm}
                userRole={activeFarm.my_role}
              />
            </TabsContent>
          </Tabs>
        )}
      </DataPanel>
    </div>
  );
}
