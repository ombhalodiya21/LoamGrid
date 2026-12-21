// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import {
  Calendar,
  CheckCircle2,
  Maximize2,
  Pencil,
  Plus,
  Sprout,
  Trash2,
  X,
} from "lucide-react";
import { useTranslations } from "next-intl";
import type {
  CropPresetSummary,
  FarmRole,
  ParcelDetailResponse,
  ParcelSummary,
  SeasonSummary,
} from "@/lib/api/client";
import type { ProvenanceEnvelope } from "@/lib/api/provenance";
import {
  formatArea,
  formatCoordinatePair,
  formatPerimeter,
  resolveParcelColorHex,
  type PreferredUnitSystem,
} from "@/lib/map/units";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenancePopover } from "@/components/epistemic/ProvenancePopover";

export interface ParcelInspectorDrawerProps {
  parcel: ParcelSummary;
  detail: ParcelDetailResponse | null;
  cropPresets: CropPresetSummary[];
  seasonYear: number;
  preferredUnits: PreferredUnitSystem;
  canWriteParcels: boolean;
  userRole: FarmRole | null;
  onClose: () => void;
  onStartEditBoundary: (parcelId: string) => void;
  onRequestArchiveParcel: (parcel: ParcelSummary) => void;
  onOpenAddSeason: () => void;
  onOpenEditSeason: (season: SeasonSummary) => void;
  onRequestArchiveSeason: (season: SeasonSummary) => void;
  showDeepLinkMapButton?: boolean;
}

function buildGeometryProvenanceEnvelope(parcel: ParcelSummary): ProvenanceEnvelope {
  return {
    data_kind: "global_model",
    epistemic_badge: "ESTIMATED",
    source_name: "PostGIS 18 Geodesy & Local UTM Projection",
    source_identifier: `EPSG:${parcel.perimeter_crs_epsg}`,
    source_citation: "WGS84 Spheroid Geodesic Area + Centroid-Derived UTM Zone Perimeter",
    retrieved_at: parcel.updated_at,
    observed_at: parcel.updated_at,
    method_name: "PostGIS ST_Area(geom::geography) & ST_Perimeter(ST_Transform(geom, utm_epsg))",
    method_version: "postgis-geodesy-v1.0.0",
    spatial_resolution_m: null,
    resampling_method: null,
    uncertainty: {
      metric: "crs_srid",
      value: parcel.perimeter_crs_epsg,
      unit: "EPSG",
      valid_pixel_fraction: null,
      missing_days: null,
      notes: `Geodesic area calculated on WGS84 spheroid; perimeter projected in local UTM EPSG:${parcel.perimeter_crs_epsg}.`,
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
  seasonYear,
  preferredUnits,
  canWriteParcels,
  userRole,
  onClose,
  onStartEditBoundary,
  onRequestArchiveParcel,
  onOpenAddSeason,
  onOpenEditSeason,
  onRequestArchiveSeason,
  showDeepLinkMapButton = true,
}: ParcelInspectorDrawerProps) {
  const tp = useTranslations("parcels");
  const ts = useTranslations("seasons");
  const [activeTab, setActiveTab] = React.useState("overview");

  const seasons: SeasonSummary[] = detail?.seasons ?? [];
  const activeYearSeason =
    seasons.find((s) => s.season_year === seasonYear) ?? seasons[0] ?? null;
  const hasCropAndSowing = Boolean(
    activeYearSeason && activeYearSeason.crop_preset_id && activeYearSeason.sowing_date,
  );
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
          <TabsList className="grid w-full grid-cols-3">
            <TabsTrigger value="overview">{tp("tabOverview")}</TabsTrigger>
            <TabsTrigger value="seasons">{tp("tabSeasons")}</TabsTrigger>
            <TabsTrigger value="readiness">{tp("tabReadiness")}</TabsTrigger>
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
                    {formatPerimeter(parcel.perimeter_m, preferredUnits)}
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

            {canWriteParcels ? (
              <div className="flex flex-wrap items-center gap-2 pt-1">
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
              </div>
            ) : null}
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

          {/* ANALYSIS READINESS TAB */}
          <TabsContent value="readiness" className="space-y-3">
            <div>
              <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
                {tp("readinessTitle")}
              </h3>
              <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">
                {tp("readinessSubtitle")}
              </p>
            </div>

            <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3.5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-semibold text-(--lg-ink-primary)">
                  <CheckCircle2 className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} />
                  PostGIS Geometry
                </span>
                <EpistemicBadge badge="ESTIMATED" />
              </div>
              <p className="mt-1.5 leading-relaxed text-(--lg-ink-secondary)">
                {tp("readinessGeometryReady")}
              </p>
            </div>

            <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3.5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-semibold text-(--lg-ink-primary)">
                  <Sprout className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} />
                  FAO-56 Water Balance & GDD
                </span>
                <EpistemicBadge
                  badge={hasCropAndSowing ? "ESTIMATED" : "INSUFFICIENT_INPUTS"}
                />
              </div>
              <p className="mt-1.5 leading-relaxed text-(--lg-ink-secondary)">
                {hasCropAndSowing && activeYearSeason
                  ? tp("readinessSeasonReady", { crop: activeYearSeason.crop_name })
                  : activeYearSeason
                    ? tp("readinessSeasonNeedDate", { crop: activeYearSeason.crop_name })
                    : tp("readinessSeasonMissing")}
              </p>
            </div>

            <InlineAlert variant="info">{tp("readinessSoilNotice")}</InlineAlert>
          </TabsContent>
        </Tabs>
      </div>
    </div>
  );
}
