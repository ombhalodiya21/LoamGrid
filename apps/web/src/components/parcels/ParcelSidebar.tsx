// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { ChevronDown, ChevronRight, MapPin, Search, Trash2, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import type {
  FarmFeatureSummary,
  FarmQuotaStatusResponse,
  FarmSummary,
  ParcelSummary,
} from "@/lib/api/client";
import {
  FEATURE_CATEGORY_META,
  formatArea,
  resolveParcelColorHex,
  type PreferredUnitSystem,
} from "@/lib/map/units";
import { cn } from "@/lib/utils";
import { Input } from "@/components/ui/input";
import { ParcelListRowPreview } from "@/components/workspace/ParcelListRowPreview";

export interface ParcelSidebarProps {
  farm: FarmSummary;
  parcels: ParcelSummary[];
  features: FarmFeatureSummary[];
  quotas: FarmQuotaStatusResponse | null;
  seasonYear: number;
  availableYears: number[];
  onChangeSeasonYear: (year: number) => void;
  searchQuery: string;
  onChangeSearchQuery: (q: string) => void;
  searchInputRef: React.RefObject<HTMLInputElement | null>;
  selectedParcelId: string | null;
  selectedFeatureId: string | null;
  preferredUnits: PreferredUnitSystem;
  canWriteParcels: boolean;
  onSelectParcel: (parcelId: string) => void;
  onSelectFeature: (featureId: string) => void;
  onRequestArchiveFeature: (feature: FarmFeatureSummary) => void;
}

export function ParcelSidebar({
  farm,
  parcels,
  features,
  quotas,
  seasonYear,
  availableYears,
  onChangeSeasonYear,
  searchQuery,
  onChangeSearchQuery,
  searchInputRef,
  selectedParcelId,
  selectedFeatureId,
  preferredUnits,
  canWriteParcels,
  onSelectParcel,
  onSelectFeature,
  onRequestArchiveFeature,
}: ParcelSidebarProps) {
  const tp = useTranslations("parcels");
  const tf = useTranslations("features");
  const [featuresExpanded, setFeaturesExpanded] = React.useState(true);

  const normalizedQuery = searchQuery.trim().toLowerCase();
  const filteredParcels = React.useMemo(() => {
    if (!normalizedQuery) return parcels;
    return parcels.filter((parcel) => {
      const hay = [
        parcel.name,
        parcel.parcel_code,
        parcel.active_season?.crop_name ?? "",
        parcel.previous_season?.crop_name ?? "",
      ]
        .join(" ")
        .toLowerCase();
      return hay.includes(normalizedQuery);
    });
  }, [parcels, normalizedQuery]);

  const totalAreaHa = React.useMemo(
    () => parcels.reduce((acc, item) => acc + item.area_ha, 0),
    [parcels],
  );

  return (
    <div className="flex h-full min-h-0 flex-col bg-(--lg-surface)">
      {/* Header + Season Year Switcher */}
      <div className="space-y-3 border-b border-(--lg-border) px-3.5 py-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h1 className="truncate font-display text-sm font-semibold text-(--lg-ink-primary)">
              {farm.name}
            </h1>
            <div className="tabular-data mt-0.5 text-[11px] text-(--lg-ink-secondary)">
              {tp("parcelCountLabel", { count: parcels.length })} ·{" "}
              {formatArea(totalAreaHa, preferredUnits)}
            </div>
          </div>
          {quotas ? (
            <Link
              href={`/app/settings/members?farmId=${encodeURIComponent(farm.id)}`}
              title={tp("quotasSummaryLink")}
              className="tabular-data inline-flex shrink-0 items-center gap-1 rounded-[6px] border border-(--lg-border) bg-(--lg-surface-muted) px-2 py-0.5 text-[11px] font-medium text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)"
            >
              <Users className="h-3 w-3 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              {quotas.parcels_used}/{quotas.limits.max_parcels}
            </Link>
          ) : null}
        </div>

        {/* Season Year Switcher */}
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-medium text-(--lg-ink-muted)">
            {tp("seasonYearLabel")}
          </span>
          <div
            role="group"
            aria-label={tp("seasonYearLabel")}
            className="inline-flex items-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface-muted) p-0.5"
          >
            {availableYears.map((yr) => (
              <button
                key={yr}
                type="button"
                onClick={() => onChangeSeasonYear(yr)}
                aria-pressed={seasonYear === yr}
                className={cn(
                  "tabular-data rounded-[6px] px-2 py-0.5 text-[11px] font-medium transition-colors duration-150",
                  seasonYear === yr
                    ? "bg-(--lg-surface) text-(--lg-pine) shadow-none border border-(--lg-border)"
                    : "text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)",
                )}
              >
                {yr}
              </button>
            ))}
          </div>
        </div>

        {/* Search / Quick Jump Input (/) */}
        <div className="relative">
          <Search
            className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-(--lg-ink-muted)"
            strokeWidth={1.75}
            aria-hidden="true"
          />
          <Input
            ref={searchInputRef}
            value={searchQuery}
            onChange={(e) => onChangeSearchQuery(e.target.value)}
            placeholder={tp("searchPlaceholder")}
            aria-label={tp("searchAriaLabel")}
            className="h-9 pl-8 text-xs"
          />
        </div>
      </div>

      {/* Scrollable Parcel List + Features */}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {filteredParcels.length === 0 ? (
          <div className="px-4 py-6 text-center">
            <p className="text-xs font-medium text-(--lg-ink-primary)">{tp("emptyListTitle")}</p>
            <p className="mt-1 text-[11px] text-(--lg-ink-muted)">{tp("emptyListBody")}</p>
          </div>
        ) : (
          <div>
            {filteredParcels.map((parcel) => {
              const cropName = parcel.active_season?.crop_name ?? tp("noActiveSeason");
              const stageOrStatus = parcel.active_season
                ? parcel.active_season.variety || parcel.active_season.status
                : parcel.status;
              const prevCrop = parcel.previous_season
                ? `${parcel.previous_season.crop_name} (${parcel.previous_season.season_year})`
                : tp("noPreviousSeason");

              return (
                <ParcelListRowPreview
                  key={parcel.id}
                  name={parcel.name}
                  areaHa={parcel.area_ha}
                  areaLabel={formatArea(parcel.area_ha, preferredUnits)}
                  cropName={cropName}
                  growthStage={stageOrStatus}
                  previousCrop={prevCrop}
                  cropColorHex={resolveParcelColorHex(parcel)}
                  statusTone="nominal"
                  selected={parcel.id === selectedParcelId}
                  onClick={() => onSelectParcel(parcel.id)}
                />
              );
            })}
          </div>
        )}

        {/* Secondary Collapsible Permanent Farm Features List */}
        <div className="border-t border-(--lg-border)">
          <button
            type="button"
            onClick={() => setFeaturesExpanded((prev) => !prev)}
            className="flex w-full items-center justify-between gap-2 bg-(--lg-canvas) px-3.5 py-2 text-left text-xs font-semibold text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)"
          >
            <span className="flex items-center gap-1.5">
              {featuresExpanded ? (
                <ChevronDown className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              )}
              {tf("sectionTitle")}
            </span>
            <span className="tabular-data text-[11px] text-(--lg-ink-muted)">{features.length}</span>
          </button>

          {featuresExpanded ? (
            features.length === 0 ? (
              <p className="px-3.5 py-3 text-[11px] text-(--lg-ink-muted)">{tf("emptyText")}</p>
            ) : (
              <div className="divide-y divide-(--lg-border)">
                {features.map((feat) => {
                  const meta = FEATURE_CATEGORY_META[feat.category] ?? FEATURE_CATEGORY_META.other;
                  const isSelected = feat.id === selectedFeatureId;
                  return (
                    <div
                      key={feat.id}
                      className={cn(
                        "flex items-center justify-between gap-2 px-3.5 py-2 text-xs",
                        isSelected ? "bg-(--lg-pine-soft)" : "hover:bg-(--lg-canvas)",
                      )}
                    >
                      <button
                        type="button"
                        onClick={() => onSelectFeature(feat.id)}
                        className="flex min-w-0 flex-1 items-center gap-2 text-left"
                      >
                        <MapPin
                          className="h-3.5 w-3.5 shrink-0"
                          style={{ color: meta.colorHex }}
                          strokeWidth={1.75}
                          aria-hidden="true"
                        />
                        <div className="min-w-0">
                          <div className="truncate font-medium text-(--lg-ink-primary)">
                            {feat.name}
                          </div>
                          <div className="truncate text-[11px] text-(--lg-ink-muted)">
                            {tf(`categories.${feat.category}`)} · {feat.geometry_type}
                          </div>
                        </div>
                      </button>
                      {canWriteParcels ? (
                        <button
                          type="button"
                          aria-label={`${tf("archiveButton")} ${feat.name}`}
                          onClick={() => onRequestArchiveFeature(feat)}
                          className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-[6px] text-(--lg-ink-muted) hover:bg-(--lg-badge-inspect-bg) hover:text-(--lg-destructive)"
                        >
                          <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                        </button>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )
          ) : null}
        </div>
      </div>
    </div>
  );
}
