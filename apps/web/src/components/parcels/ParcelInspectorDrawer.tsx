// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import {
  Calendar,
  ClipboardList,
  Download,
  Maximize2,
  Pencil,
  Plus,
  Trash2,
  X,
} from "lucide-react";
import { useTranslations } from "next-intl";
import type {
  CropPresetSummary,
  FarmRole,
  ParcelDetailResponse,
  ParcelSummary,
  SatelliteSceneDetailResponse,
  SeasonSummary,
  SpectralIndexCode,
  VraRateGeoJsonFeatureCollection,
  ZoneMapDetailResponse,
} from "@/lib/api/client";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import {
  formatArea,
  formatCoordinatePair,
  formatLength,
  resolveParcelColorHex,
  type PreferredUnitSystem,
} from "@/lib/map/units";
import { getFarmPermissions } from "@/lib/workspace/permissions";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ProvenancePopover } from "@/components/epistemic/ProvenancePopover";
import { FarmProviderStatusStrip } from "./FarmProviderStatusStrip";
import { ParcelEnrichmentPanel } from "./ParcelEnrichmentPanel";
import { ParcelSatelliteTab } from "@/components/satellite/ParcelSatelliteTab";
import { ParcelWeatherTab } from "@/components/weather/ParcelWeatherTab";
import { ParcelSoilTab } from "@/components/soil/ParcelSoilTab";
import { ParcelSensorsTab } from "@/components/telemetry/ParcelSensorsTab";
import { ParcelScoutingTab } from "@/components/scouting/ParcelScoutingTab";
import { ParcelOperationsTab } from "@/components/operations/ParcelOperationsTab";
import { ParcelAdvisoriesTab } from "@/components/advisories/ParcelAdvisoriesTab";
import { ParcelSeasonHistoryCard } from "@/components/analytics/ParcelSeasonHistoryCard";
import { ParcelZonesTab } from "@/components/zones/ParcelZonesTab";

export interface ParcelInspectorDrawerProps {
  parcel: ParcelSummary;
  detail: ParcelDetailResponse | null;
  cropPresets: CropPresetSummary[];
  seasonYear: number;
  preferredUnits: PreferredUnitSystem;
  canWriteParcels: boolean;
  canWriteOperations?: boolean;
  canTriggerAnalysis?: boolean;
  userRole: FarmRole | null;
  onClose: () => void;
  onStartEditBoundary: (parcelId: string) => void;
  onRequestArchiveParcel: (parcel: ParcelSummary) => void;
  onOpenAddSeason: () => void;
  onOpenEditSeason: (season: SeasonSummary) => void;
  onRequestArchiveSeason: (season: SeasonSummary) => void;
  onSoilSamplesChanged?: () => void;
  onDevicesChanged?: () => void;
  onFieldEventsChanged?: () => void;
  selectedSceneId?: string | null;
  activeSpectralIndex?: SpectralIndexCode;
  selectedSceneDetail?: SatelliteSceneDetailResponse | null;
  onSelectSatelliteScene?: (sceneId: string) => void;
  onChangeSpectralIndex?: (indexCode: SpectralIndexCode) => void;
  onSatelliteScenesLoaded?: (items: import("@/lib/api/client").SatelliteSceneItem[]) => void;
  selectedZoneMapId?: string | null;
  onSelectZoneMap?: (zoneMapId: string | null) => void;
  zoneOverlayVisible?: boolean;
  onToggleZoneOverlayVisible?: (visible: boolean) => void;
  highlightedZoneId?: string | null;
  onHoverZone?: (zoneId: string | null) => void;
  onSelectZone?: (zoneId: string) => void;
  onActiveZoneDetailLoaded?: (detail: ZoneMapDetailResponse | null) => void;
  vraPreviewFeatureCollection?: VraRateGeoJsonFeatureCollection | null;
  onPreviewVraRatesOnMap?: (fc: VraRateGeoJsonFeatureCollection | null) => void;
  showDeepLinkMapButton?: boolean;
}

export function buildParcelGeoJsonFeature(
  parcel: ParcelSummary,
  seasonYear: number,
  activeCropName?: string | null,
): GeoJSON.Feature<GeoJSON.Polygon> {
  return {
    type: "Feature",
    id: parcel.id,
    bbox: parcel.bbox as [number, number, number, number],
    properties: {
      id: parcel.id,
      parcel_code: parcel.parcel_code,
      name: parcel.name,
      area_ha: parcel.area_ha,
      perimeter_m: parcel.perimeter_m,
      perimeter_crs_epsg: parcel.perimeter_crs_epsg,
      status: parcel.status,
      active_crop: activeCropName ?? parcel.active_season?.crop_name ?? null,
      season_year: seasonYear,
    },
    geometry: {
      type: "Polygon",
      coordinates: parcel.boundary.coordinates,
    },
  };
}

export function downloadParcelGeoJson(
  parcel: ParcelSummary,
  seasonYear: number,
  activeCropName?: string | null,
): void {
  const feature = buildParcelGeoJsonFeature(parcel, seasonYear, activeCropName);
  const blob = new Blob([`${JSON.stringify(feature, null, 2)}\n`], {
    type: "application/geo+json;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const slug = parcel.name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${parcel.parcel_code.toLowerCase()}-${slug || "parcel"}.geojson`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
}

function buildGeometryProvenanceEnvelope(parcel: ParcelSummary): ProvenanceEnvelope {
  const isPolarFallback = parcel.perimeter_crs_epsg === 4326;
  return {
    data_kind: "global_model",
    epistemic_badge: "ESTIMATED",
    source_name: isPolarFallback
      ? "PostGIS 18 WGS84 Geodesic Geometry"
      : "PostGIS 18 Geodesy & Local UTM Projection",
    source_identifier: `EPSG:${parcel.perimeter_crs_epsg}`,
    source_citation: isPolarFallback
      ? "WGS84 Spheroid Geodesic Area & Geodesic Perimeter (Polar CRS Fallback)"
      : "WGS84 Spheroid Geodesic Area + Centroid-Derived UTM Zone Perimeter",
    retrieved_at: parcel.updated_at,
    observed_at: parcel.updated_at,
    method_name: isPolarFallback
      ? "PostGIS ST_Area(geom::geography) & ST_Perimeter(geom::geography)"
      : "PostGIS ST_Area(geom::geography) & ST_Perimeter(ST_Transform(geom, utm_epsg))",
    method_version: "postgis-geodesy-v1.0.0",
    spatial_resolution_m: null,
    resampling_method: null,
    uncertainty: {
      metric: "crs_srid",
      value: parcel.perimeter_crs_epsg,
      unit: "EPSG",
      valid_pixel_fraction: null,
      missing_days: null,
      notes: isPolarFallback
        ? "Geodesic area and perimeter calculated directly on WGS84 spheroid (EPSG:4326) outside UTM [-80, 84] bounds."
        : `Geodesic area calculated on WGS84 spheroid; perimeter projected in local UTM EPSG:${parcel.perimeter_crs_epsg}.`,
    },
    assumptions: [
      "Polygon vertices validated with PostGIS ST_IsValid before metric computation.",
      "Minimum parcel area threshold is 0.01 ha.",
    ],
    missing_inputs: [],
    advisory_boundary_note:
      "Boundary area and perimeter depend on digitized vertex precision; verify legal boundaries against certified cadastral surveys.",
  };
}

export function ParcelInspectorDrawer({
  parcel,
  detail,
  cropPresets,
  seasonYear,
  preferredUnits,
  canWriteParcels,
  canWriteOperations,
  canTriggerAnalysis,
  userRole,
  onClose,
  onStartEditBoundary,
  onRequestArchiveParcel,
  onOpenAddSeason,
  onOpenEditSeason,
  onRequestArchiveSeason,
  onSoilSamplesChanged,
  onDevicesChanged,
  onFieldEventsChanged,
  selectedSceneId: controlledSceneId,
  activeSpectralIndex: controlledIndex,
  selectedSceneDetail,
  onSelectSatelliteScene,
  onChangeSpectralIndex,
  onSatelliteScenesLoaded,
  selectedZoneMapId,
  onSelectZoneMap,
  zoneOverlayVisible = false,
  onToggleZoneOverlayVisible,
  highlightedZoneId = null,
  onHoverZone,
  onSelectZone,
  onActiveZoneDetailLoaded,
  vraPreviewFeatureCollection = null,
  onPreviewVraRatesOnMap,
  showDeepLinkMapButton = true,
}: ParcelInspectorDrawerProps) {
  const tp = useTranslations("parcels");
  const ts = useTranslations("seasons");
  const [activeTab, setActiveTab] = React.useState("overview");
  const [localSceneId, setLocalSceneId] = React.useState<string | null>(null);
  const [localSpectralIndex, setLocalSpectralIndex] = React.useState<SpectralIndexCode>("ndvi");

  const effectiveSceneId =
    controlledSceneId !== undefined ? controlledSceneId : localSceneId;
  const effectiveIndex = controlledIndex ?? localSpectralIndex;
  const handleSelectScene = onSelectSatelliteScene ?? setLocalSceneId;
  const handleChangeIndex = onChangeSpectralIndex ?? setLocalSpectralIndex;

  const seasons: SeasonSummary[] = detail?.seasons ?? [];
  const activeYearSeason =
    seasons.find((s) => s.season_year === seasonYear) ?? seasons[0] ?? null;
  const resolvedCanTriggerAnalysis =
    canTriggerAnalysis ?? getFarmPermissions(userRole).canTriggerAnalysis;
  const resolvedCanWriteOperations =
    canWriteOperations ?? getFarmPermissions(userRole).canWriteOperations;
  const geometryProvenance = React.useMemo(
    () => buildGeometryProvenanceEnvelope(parcel),
    [parcel],
  );
  const colorHex = resolveParcelColorHex(parcel);

  return (
    <div className="flex h-full min-h-0 flex-col bg-(--lg-surface)">
      {/* Header */}
      <div className="flex items-start justify-between gap-3 border-b border-(--lg-border) px-4 py-3.5">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span
              aria-hidden="true"
              style={{ backgroundColor: colorHex }}
              className="h-3 w-3 shrink-0 rounded-[4px] border border-[rgba(20,28,22,0.25)]"
            />
            <h2 className="truncate font-display text-base font-semibold text-(--lg-ink-primary)">
              {parcel.name}
            </h2>
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <Badge variant="neutral">
              <span className="tabular-data">{parcel.parcel_code}</span>
            </Badge>
            <Badge variant={parcel.status === "active" ? "pine" : "neutral"}>
              {parcel.status === "active"
                ? tp("statusActive")
                : parcel.status === "fallow"
                  ? tp("statusFallow")
                  : tp("statusArchived")}
            </Badge>
            {showDeepLinkMapButton ? (
              <Link
                href={`/app/parcels/${parcel.id}/map`}
                className="inline-flex items-center gap-1 rounded-[6px] border border-(--lg-border) bg-(--lg-canvas) px-2 py-0.5 text-[11px] font-medium text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)"
              >
                <Maximize2 className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                {tp("deepLinkMapButton")}
              </Link>
            ) : null}
            <Link
              href={`/app/parcels/${parcel.id}/scouting`}
              className="inline-flex items-center gap-1 rounded-[6px] border border-(--lg-border) bg-(--lg-canvas) px-2 py-0.5 text-[11px] font-medium text-(--lg-pine) hover:bg-(--lg-surface-muted)"
            >
              <ClipboardList className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
              {tp("deepLinkScoutingButton")}
            </Link>
          </div>
        </div>

        <button
          type="button"
          onClick={onClose}
          aria-label={tp("inspectorClose")}
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)"
        >
          <X className="h-4 w-4" strokeWidth={1.75} />
        </button>
      </div>

      {/* Tabs Body */}
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3.5">
        {!canWriteParcels && userRole ? (
          <InlineAlert variant="info" className="mb-3">
            {tp("readOnlyNotice", { role: userRole })}
          </InlineAlert>
        ) : null}

        <Tabs value={activeTab} onValueChange={setActiveTab}>
          <TabsList className="flex w-full overflow-x-auto">
            <TabsTrigger value="overview" className="shrink-0 px-2 text-[11px]">
              {tp("tabOverview")}
            </TabsTrigger>
            <TabsTrigger value="seasons" className="shrink-0 px-2 text-[11px]">
              {tp("tabSeasons")}
            </TabsTrigger>
            <TabsTrigger value="satellite" className="shrink-0 px-2 text-[11px]">
              {tp("tabSatellite")}
            </TabsTrigger>
            <TabsTrigger value="zones" className="shrink-0 px-2 text-[11px]">
              {tp("tabZones")}
            </TabsTrigger>
            <TabsTrigger value="weather" className="shrink-0 px-2 text-[11px]">
              {tp("tabWeather")}
            </TabsTrigger>
            <TabsTrigger value="soil" className="shrink-0 px-2 text-[11px]">
              {tp("tabSoil")}
            </TabsTrigger>
            <TabsTrigger value="sensors" className="shrink-0 px-2 text-[11px]">
              {tp("tabSensors")}
            </TabsTrigger>
            <TabsTrigger value="scouting" className="shrink-0 px-2 text-[11px]">
              {tp("tabScouting")}
            </TabsTrigger>
            <TabsTrigger value="operations" className="shrink-0 px-2 text-[11px]">
              {tp("tabOperations")}
            </TabsTrigger>
            <TabsTrigger value="advisories" className="shrink-0 px-2 text-[11px]">
              {tp("tabAdvisories")}
            </TabsTrigger>
            <TabsTrigger value="readiness" className="shrink-0 px-2 text-[11px]">
              {tp("tabReadiness")}
            </TabsTrigger>
          </TabsList>

          {/* OVERVIEW TAB */}
          <TabsContent value="overview" className="space-y-4">
            <div className="divide-y divide-(--lg-border) rounded-[12px] border border-(--lg-border) bg-(--lg-surface)">
              <div className="flex items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
                <span className="text-(--lg-ink-secondary)">{tp("areaLabel")}</span>
                <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                  {formatArea(parcel.area_ha, preferredUnits)}
                </span>
              </div>

              <div className="flex items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
                <span className="text-(--lg-ink-secondary)">{tp("perimeterLabel")}</span>
                <div className="flex items-center gap-2">
                  <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                    {formatLength(parcel.perimeter_m, preferredUnits)}
                  </span>
                  <ProvenancePopover
                    provenance={geometryProvenance}
                    triggerLabel={`EPSG:${parcel.perimeter_crs_epsg}`}
                  />
                </div>
              </div>

              <div className="flex items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
                <span className="text-(--lg-ink-secondary)">{tp("centroidLabel")}</span>
                <span className="tabular-data text-(--lg-ink-primary)">
                  {formatCoordinatePair(parcel.centroid.lon, parcel.centroid.lat)}
                </span>
              </div>

              <div className="flex items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
                <span className="text-(--lg-ink-secondary)">{tp("parcelCodeLabel")}</span>
                <span className="tabular-data font-medium text-(--lg-ink-primary)">
                  {parcel.parcel_code}
                </span>
              </div>
            </div>

            {parcel.notes ? (
              <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-canvas) p-3 text-xs">
                <div className="font-semibold text-(--lg-ink-primary)">{tp("notesLabel")}</div>
                <p className="mt-1 leading-relaxed text-(--lg-ink-secondary)">{parcel.notes}</p>
              </div>
            ) : null}

            <ParcelSeasonHistoryCard parcelId={parcel.id} preferredUnits={preferredUnits} />

            <div className="flex flex-wrap items-center gap-2 pt-1">
              <Button
                variant="secondary"
                size="sm"
                onClick={() =>
                  downloadParcelGeoJson(parcel, seasonYear, activeYearSeason?.crop_name)
                }
                className="min-h-10"
              >
                <Download className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                {tp("exportGeoJsonButton")}
              </Button>
              {canWriteParcels ? (
                <>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => onStartEditBoundary(parcel.id)}
                    className="min-h-10 flex-1"
                  >
                    <Pencil className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                    {tp("editBoundaryButton")}
                  </Button>
                  <Button
                    variant="destructive"
                    size="sm"
                    onClick={() => onRequestArchiveParcel(parcel)}
                    className="min-h-10"
                  >
                    <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                    {tp("archiveParcelButton")}
                  </Button>
                </>
              ) : null}
            </div>
          </TabsContent>

          {/* SEASONS TAB */}
          <TabsContent value="seasons" className="space-y-3">
            {canWriteParcels ? (
              <div className="flex justify-end">
                <Button variant="primary" size="sm" onClick={onOpenAddSeason}>
                  <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                  {ts("addSeasonButton")}
                </Button>
              </div>
            ) : null}

            {seasons.length === 0 ? (
              <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-canvas) p-4 text-xs">
                <div className="font-semibold text-(--lg-ink-primary)">{ts("emptyTitle")}</div>
                <p className="mt-1 leading-relaxed text-(--lg-ink-secondary)">{ts("emptyBody")}</p>
              </div>
            ) : (
              <div className="space-y-2.5">
                {seasons.map((season) => (
                  <div
                    key={season.id}
                    className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3 text-xs"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-1.5">
                          <span className="tabular-data font-semibold text-(--lg-ink-primary)">
                            {season.season_year}
                          </span>
                          <span className="font-display font-semibold text-(--lg-ink-primary)">
                            · {season.crop_name}
                          </span>
                        </div>
                        {season.variety ? (
                          <div className="mt-0.5 text-[11px] text-(--lg-ink-secondary)">
                            {season.variety}
                          </div>
                        ) : null}
                      </div>

                      <Badge variant={season.status === "active" ? "pine" : "neutral"}>
                        {ts(`statuses.${season.status}`)}
                      </Badge>
                    </div>

                    <div className="tabular-data mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-(--lg-ink-muted)">
                      <span>{ts(`irrigationMethods.${season.irrigation_method}`)}</span>
                      {season.sowing_date ? (
                        <span className="inline-flex items-center gap-1">
                          <Calendar className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                          {season.sowing_date}
                          {season.expected_harvest_date ? ` -> ${season.expected_harvest_date}` : ""}
                        </span>
                      ) : null}
                    </div>

                    {canWriteParcels ? (
                      <div className="mt-2.5 flex items-center gap-2 border-t border-(--lg-border) pt-2">
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => onOpenEditSeason(season)}
                          className="h-7 px-2.5 text-[11px]"
                        >
                          {ts("editSeasonButton")}
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => onRequestArchiveSeason(season)}
                          className="h-7 px-2.5 text-[11px] text-(--lg-destructive)"
                        >
                          {ts("archiveSeasonButton")}
                        </Button>
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </TabsContent>

          {/* SATELLITE & CLOUD TAB */}
          <TabsContent value="satellite" className="space-y-3">
            <ParcelSatelliteTab
              parcel={parcel}
              canTriggerAnalysis={resolvedCanTriggerAnalysis}
              selectedSceneId={effectiveSceneId}
              activeIndex={effectiveIndex}
              onSelectScene={handleSelectScene}
              onChangeIndex={handleChangeIndex}
              selectedSceneDetail={selectedSceneDetail}
              onScenesLoaded={onSatelliteScenesLoaded}
            />
          </TabsContent>

          {/* MANAGEMENT ZONES TAB */}
          <TabsContent value="zones" className="space-y-3">
            <ParcelZonesTab
              parcel={parcel}
              preferredUnits={preferredUnits}
              canWriteOperations={resolvedCanWriteOperations}
              selectedZoneMapId={selectedZoneMapId}
              onSelectZoneMap={onSelectZoneMap}
              zoneOverlayVisible={zoneOverlayVisible}
              onToggleZoneOverlayVisible={onToggleZoneOverlayVisible}
              highlightedZoneId={highlightedZoneId}
              onHoverZone={onHoverZone}
              onSelectZone={onSelectZone}
              onActiveZoneDetailLoaded={onActiveZoneDetailLoaded}
              vraPreviewFeatureCollection={vraPreviewFeatureCollection}
              onPreviewVraRatesOnMap={onPreviewVraRatesOnMap}
              onJumpToSatellite={() => setActiveTab("satellite")}
            />
          </TabsContent>

          {/* WEATHER & WATER TAB */}
          <TabsContent value="weather" className="space-y-3">
            <ParcelWeatherTab
              parcel={parcel}
              activeYearSeason={activeYearSeason}
              preferredUnits={preferredUnits}
              canTriggerAnalysis={resolvedCanTriggerAnalysis}
              canWriteOperations={resolvedCanWriteOperations}
              onJumpToSeasons={() => setActiveTab("seasons")}
            />
          </TabsContent>

          {/* SOIL INTELLIGENCE TAB */}
          <TabsContent value="soil" className="space-y-3">
            <ParcelSoilTab
              parcel={parcel}
              cropPresets={cropPresets}
              activeYearSeason={activeYearSeason}
              preferredUnits={preferredUnits}
              canTriggerAnalysis={resolvedCanTriggerAnalysis}
              canWriteOperations={resolvedCanWriteOperations}
              onSoilSamplesChanged={onSoilSamplesChanged}
            />
          </TabsContent>

          {/* SENSORS & IOT TAB */}
          <TabsContent value="sensors" className="space-y-3">
            <ParcelSensorsTab
              parcel={parcel}
              preferredUnits={preferredUnits}
              canWriteParcels={canWriteParcels}
              canWriteOperations={resolvedCanWriteOperations}
              onDevicesChanged={onDevicesChanged}
            />
          </TabsContent>

          {/* SCOUTING TAB */}
          <TabsContent value="scouting" className="space-y-3">
            <ParcelScoutingTab
              parcel={parcel}
              canWriteOperations={resolvedCanWriteOperations}
              userRole={userRole}
              onFieldEventsChanged={onFieldEventsChanged}
            />
          </TabsContent>

          {/* OPERATIONS & ECONOMICS TAB */}
          <TabsContent value="operations" className="space-y-3">
            <ParcelOperationsTab
              parcel={parcel}
              seasons={seasons}
              preferredUnits={preferredUnits}
              canWriteOperations={resolvedCanWriteOperations}
            />
          </TabsContent>

          {/* ADVISORIES & TASKS TAB */}
          <TabsContent value="advisories" className="space-y-3">
            <ParcelAdvisoriesTab
              parcel={parcel}
              canWriteOperations={resolvedCanWriteOperations}
            />
          </TabsContent>

          {/* ENRICHMENT & READINESS TAB */}
          <TabsContent value="readiness" className="space-y-3">
            <FarmProviderStatusStrip />
            <ParcelEnrichmentPanel
              parcel={parcel}
              activeYearSeason={activeYearSeason}
              canTriggerAnalysis={resolvedCanTriggerAnalysis}
            />
          </TabsContent>
        </Tabs>
      </div>
    </div>
  );
}
