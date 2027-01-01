// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowRight, ClipboardList, LineChart as LineChartIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ApplicationLogListResponse,
  type CostEntrySchema,
  type ErrorEnvelope,
  type FarmEconomicsResponse,
  type HarvestRecordSchema,
  type InputCatalogItemSchema,
  type InventoryLotSchema,
  type ParcelSummary,
  type SeasonSummary,
} from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { useFarms } from "@/lib/workspace/farm-context";
import { useFarmPermissions } from "@/lib/workspace/permissions";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { FarmActionInboxSummary } from "@/components/advisories/FarmActionInboxSummary";
import { ApplicationLogPanel } from "@/components/operations/ApplicationLogPanel";
import { CostsAndHarvestsPanel } from "@/components/operations/CostsAndHarvestsPanel";
import { InputCatalogPanel } from "@/components/operations/InputCatalogPanel";
import { InventoryLotsPanel } from "@/components/operations/InventoryLotsPanel";
import { SeasonEconomicsCard } from "@/components/operations/SeasonEconomicsCard";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

function OperationsWorkspaceInner() {
  const t = useTranslations("operations");
  const tf = useTranslations("farms");
  const ta = useTranslations("analytics");
  const searchParams = useSearchParams();
  const initialParcelFilter = searchParams.get("parcelId") ?? "";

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

  const preferredUnits: PreferredUnitSystem =
    user?.preferred_units === "imperial" ? "imperial" : "metric";
  const defaultCurrency = user?.currency_code || "USD";

  const [activeSection, setActiveSection] = React.useState("overview");
  const [selectedParcelId, setSelectedParcelId] = React.useState<string>(initialParcelFilter);
  const [selectedSeasonYear, setSelectedSeasonYear] = React.useState<string>("");

  const [loadSeq, setLoadSeq] = React.useState(0);
  const [snapshot, setSnapshot] = React.useState<{
    farmId: string;
    status: DataPanelStatus;
    errorMsg: string | null;
    requestId: string | null;
    parcels: ParcelSummary[];
    seasonsByParcel: Record<string, SeasonSummary[]>;
    catalogItems: InputCatalogItemSchema[];
    lots: InventoryLotSchema[];
    applicationsResp: ApplicationLogListResponse | null;
    costs: CostEntrySchema[];
    harvests: HarvestRecordSchema[];
    economics: FarmEconomicsResponse | null;
  } | null>(null);

  const reloadAll = React.useCallback(() => {
    setLoadSeq((n) => n + 1);
  }, []);

  React.useEffect(() => {
    if (!activeFarmId) return;
    let cancelled = false;
    const parcelQuery = selectedParcelId || undefined;
    const seasonYearNum = selectedSeasonYear
      ? Number.parseInt(selectedSeasonYear, 10)
      : undefined;

    void (async () => {
      try {
        const [parcelsRes, catRes, lotsRes, appsRes, costsRes, harvRes, econRes] =
          await Promise.all([
            apiClient.GET("/api/v1/farms/{farm_id}/parcels", {
              params: { path: { farm_id: activeFarmId }, query: { limit: 100, offset: 0 } },
            }),
            apiClient.GET("/api/v1/farms/{farm_id}/catalog", {
              params: { path: { farm_id: activeFarmId }, query: { limit: 200, offset: 0 } },
            }),
            apiClient.GET("/api/v1/farms/{farm_id}/inventory-lots", {
              params: { path: { farm_id: activeFarmId }, query: { limit: 200, offset: 0 } },
            }),
            apiClient.GET("/api/v1/farms/{farm_id}/applications", {
              params: {
                path: { farm_id: activeFarmId },
                query: { parcel_id: parcelQuery, limit: 100, offset: 0 },
              },
            }),
            apiClient.GET("/api/v1/farms/{farm_id}/costs", {
              params: {
                path: { farm_id: activeFarmId },
                query: { parcel_id: parcelQuery, limit: 100, offset: 0 },
              },
            }),
            apiClient.GET("/api/v1/farms/{farm_id}/harvests", {
              params: {
                path: { farm_id: activeFarmId },
                query: { parcel_id: parcelQuery, limit: 100, offset: 0 },
              },
            }),
            apiClient.GET("/api/v1/farms/{farm_id}/economics", {
              params: {
                path: { farm_id: activeFarmId },
                query: { parcel_id: parcelQuery, season_year: seasonYearNum },
              },
            }),
          ]);

        if (cancelled) return;

        if (
          catRes.data &&
          lotsRes.data &&
          appsRes.data &&
          costsRes.data &&
          harvRes.data &&
          econRes.data
        ) {
          const loadedParcels = parcelsRes.data?.items ?? [];
          let seasonsMap: Record<string, SeasonSummary[]> = {};
          if (loadedParcels.length > 0) {
            const seasonEntries = await Promise.all(
              loadedParcels.slice(0, 25).map(async (p) => {
                const sRes = await apiClient.GET("/api/v1/parcels/{parcel_id}/seasons", {
                  params: { path: { parcel_id: p.id } },
                });
                return [p.id, sRes.data?.items ?? []] as const;
              }),
            );
            seasonsMap = Object.fromEntries(seasonEntries);
          }
          if (cancelled) return;
          setSnapshot({
            farmId: activeFarmId,
            status: "ready",
            errorMsg: null,
            requestId: null,
            parcels: loadedParcels,
            seasonsByParcel: seasonsMap,
            catalogItems: catRes.data.items ?? [],
            lots: lotsRes.data.items ?? [],
            applicationsResp: appsRes.data,
            costs: costsRes.data.items ?? [],
            harvests: harvRes.data.items ?? [],
            economics: econRes.data,
          });
          return;
        }

        const errPayload =
          catRes.error ??
          lotsRes.error ??
          appsRes.error ??
          costsRes.error ??
          harvRes.error ??
          econRes.error;
        const errEnv = errPayload as Partial<ErrorEnvelope> | undefined;
        setSnapshot({
          farmId: activeFarmId,
          status: "error",
          errorMsg: extractErrorMessage(errPayload, t("loadErrorFallback")),
          requestId: errEnv?.error?.request_id ?? null,
          parcels: [],
          seasonsByParcel: {},
          catalogItems: [],
          lots: [],
          applicationsResp: null,
          costs: [],
          harvests: [],
          economics: null,
        });
      } catch (err) {
        if (cancelled) return;
        setSnapshot({
          farmId: activeFarmId,
          status: "provider_unavailable",
          errorMsg: extractErrorMessage(err, t("loadErrorFallback")),
          requestId: null,
          parcels: [],
          seasonsByParcel: {},
          catalogItems: [],
          lots: [],
          applicationsResp: null,
          costs: [],
          harvests: [],
          economics: null,
        });
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [activeFarmId, selectedParcelId, selectedSeasonYear, loadSeq, t]);

  const activeSnapshot = activeFarmId && snapshot?.farmId === activeFarmId ? snapshot : null;
  const dataStatus: DataPanelStatus = activeSnapshot ? activeSnapshot.status : "loading";
  const errorMsg = activeSnapshot?.errorMsg ?? null;
  const requestId = activeSnapshot?.requestId ?? null;
  const parcels = activeSnapshot?.parcels ?? [];
  const seasonsByParcel = React.useMemo(
    () => activeSnapshot?.seasonsByParcel ?? {},
    [activeSnapshot],
  );
  const catalogItems = activeSnapshot?.catalogItems ?? [];
  const lots = activeSnapshot?.lots ?? [];
  const applicationsResp = activeSnapshot?.applicationsResp ?? null;
  const costs = activeSnapshot?.costs ?? [];
  const harvests = activeSnapshot?.harvests ?? [];
  const economics = activeSnapshot?.economics ?? null;

  const seasonYears = React.useMemo(() => {
    const years = new Set<number>();
    for (const list of Object.values(seasonsByParcel)) {
      for (const s of list) years.add(s.season_year);
    }
    return Array.from(years).sort((a, b) => b - a);
  }, [seasonsByParcel]);

  return (
    <div className="min-w-0 max-w-full space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-display flex items-center gap-2 text-2xl font-semibold tracking-[-0.02em] text-(--lg-ink-primary)">
              <ClipboardList className="h-5 w-5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              <span>{t("pageTitle")}</span>
            </h1>
            {activeFarm ? (
              <Badge variant="pine">{tf(`roles.${activeFarm.my_role}`)}</Badge>
            ) : null}
          </div>
          <p className="text-sm text-(--lg-ink-secondary)">{t("pageSubtitle")}</p>
        </div>

        {activeFarm ? (
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/app/analytics"
              className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs font-semibold text-(--lg-pine) transition-colors duration-150 hover:bg-(--lg-surface-muted)"
            >
              <LineChartIcon className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              <span>{ta("entryLinkLabel")}</span>
              <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            </Link>
            <select
              aria-label={t("filterParcelLabel")}
              value={selectedParcelId}
              onChange={(e) => setSelectedParcelId(e.target.value)}
              className="h-9 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs text-(--lg-ink-primary)"
            >
              <option value="">{t("allParcelsOption")}</option>
              {parcels.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>

            <select
              aria-label={t("filterSeasonLabel")}
              value={selectedSeasonYear}
              onChange={(e) => setSelectedSeasonYear(e.target.value)}
              className="h-9 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs text-(--lg-ink-primary)"
            >
              <option value="">{t("allSeasonsOption")}</option>
              {seasonYears.map((y) => (
                <option key={y} value={String(y)}>
                  {y}
                </option>
              ))}
            </select>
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
                className="inline-flex h-9 items-center rounded-[8px] bg-(--lg-pine) px-4 text-sm font-medium text-(--lg-ink-inverse) transition-colors duration-150 hover:bg-(--lg-pine-hover)"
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
            ) : !permissions.canWriteParcels ? (
              <InlineAlert variant="info">{t("agronomistBanner")}</InlineAlert>
            ) : null}

            <Tabs value={activeSection} onValueChange={setActiveSection}>
              <TabsList className="flex w-full overflow-x-auto">
                <TabsTrigger value="overview" className="shrink-0">
                  {t("tabOverview")}
                </TabsTrigger>
                <TabsTrigger value="applications" className="shrink-0">
                  {t("tabApplications")}
                </TabsTrigger>
                <TabsTrigger value="inventory" className="shrink-0">
                  {t("tabInventory")}
                </TabsTrigger>
                <TabsTrigger value="catalog" className="shrink-0">
                  {t("tabCatalog")}
                </TabsTrigger>
                <TabsTrigger value="costs" className="shrink-0">
                  {t("tabCostsHarvests")}
                </TabsTrigger>
              </TabsList>

              <TabsContent value="overview" className="space-y-5 pt-2">
                <FarmActionInboxSummary farmId={activeFarm.id} />
                <SeasonEconomicsCard
                  economics={economics}
                  status={dataStatus}
                  errorMessage={errorMsg}
                  requestId={requestId}
                  preferredUnits={preferredUnits}
                  onRetry={reloadAll}
                />
                <ApplicationLogPanel
                  parcels={parcels}
                  fixedParcelId={selectedParcelId || undefined}
                  seasonsByParcel={seasonsByParcel}
                  catalogItems={catalogItems}
                  lots={lots}
                  applications={applicationsResp?.data.items ?? []}
                  provenance={applicationsResp?.provenance ?? null}
                  canWriteOperations={permissions.canWriteOperations}
                  onChanged={reloadAll}
                />
              </TabsContent>

              <TabsContent value="applications" className="pt-2">
                <ApplicationLogPanel
                  parcels={parcels}
                  fixedParcelId={selectedParcelId || undefined}
                  seasonsByParcel={seasonsByParcel}
                  catalogItems={catalogItems}
                  lots={lots}
                  applications={applicationsResp?.data.items ?? []}
                  provenance={applicationsResp?.provenance ?? null}
                  canWriteOperations={permissions.canWriteOperations}
                  onChanged={reloadAll}
                />
              </TabsContent>

              <TabsContent value="inventory" className="pt-2">
                <InventoryLotsPanel
                  farmId={activeFarm.id}
                  catalogItems={catalogItems}
                  lots={lots}
                  defaultCurrency={defaultCurrency}
                  canWriteParcels={permissions.canWriteParcels}
                  onChanged={reloadAll}
                />
              </TabsContent>

              <TabsContent value="catalog" className="pt-2">
                <InputCatalogPanel
                  farmId={activeFarm.id}
                  items={catalogItems}
                  canWriteParcels={permissions.canWriteParcels}
                  onChanged={reloadAll}
                />
              </TabsContent>

              <TabsContent value="costs" className="pt-2">
                <CostsAndHarvestsPanel
                  farmId={activeFarm.id}
                  parcels={parcels}
                  seasonsByParcel={seasonsByParcel}
                  costs={costs}
                  harvests={harvests}
                  defaultCurrency={defaultCurrency}
                  preferredUnits={preferredUnits}
                  canWriteParcels={permissions.canWriteParcels}
                  onChanged={reloadAll}
                />
              </TabsContent>
            </Tabs>
          </div>
        )}
      </DataPanel>
    </div>
  );
}

export default function OperationsWorkspacePage() {
  return (
    <React.Suspense fallback={<div className="min-h-[240px]" />}>
      <OperationsWorkspaceInner />
    </React.Suspense>
  );
}
