// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import type { FarmFeatureCategory, ParcelSummary } from "@/lib/api/client";

export type PreferredUnitSystem = "metric" | "imperial";

const HECTARE_TO_ACRE = 2.47105381;
const METER_TO_FEET = 3.2808399;

export function convertAreaHa(areaHa: number, units: PreferredUnitSystem = "metric"): number {
  return units === "imperial" ? areaHa * HECTARE_TO_ACRE : areaHa;
}

export function formatArea(areaHa: number, units: PreferredUnitSystem = "metric"): string {
  if (units === "imperial") {
    return `${(areaHa * HECTARE_TO_ACRE).toFixed(2)} ac`;
  }
  return `${areaHa.toFixed(2)} ha`;
}

export function formatLength(meters: number, units: PreferredUnitSystem = "metric"): string {
  if (units === "imperial") {
    return `${Math.round(meters * METER_TO_FEET).toLocaleString("en-US")} ft`;
  }
  return `${Math.round(meters).toLocaleString("en-US")} m`;
}

export const formatPerimeter = formatLength;

export function formatCoordinatePair(lon: number, lat: number): string {
  const latDir = lat >= 0 ? "N" : "S";
  const lonDir = lon >= 0 ? "E" : "W";
  return `${Math.abs(lat).toFixed(5)}° ${latDir}, ${Math.abs(lon).toFixed(5)}° ${lonDir}`;
}

export function buildParcelColorMap(): Record<string, string> {
  return {
    wheat: "#D9A441",
    corn: "#4F9D54",
    soy: "#789E7A",
    rice: "#2A8C82",
    cotton: "#E5EAEF",
    orchard: "#8C5D8A",
    pulse: "#C96D4B",
    fallow: "#A88463",
    water: "#2563EB",
    track: "#64748B",
    structure: "#334155",
    hazard: "#DC2626",
  };
}

export function resolveParcelColorHex(parcel: Pick<ParcelSummary, "status" | "active_season">): string {
  const colorMap = buildParcelColorMap();
  if (parcel.status === "fallow") {
    return colorMap.fallow!;
  }
  const key = parcel.active_season?.color_key;
  if (key && colorMap[key]) {
    return colorMap[key]!;
  }
  return colorMap.corn!;
}

export const FEATURE_CATEGORY_META: Record<
  FarmFeatureCategory,
  { colorHex: string; shortLabel: string }
> = {
  irrigation_pipe: { colorHex: "#2563EB", shortLabel: "Pipe" },
  drain: { colorHex: "#2563EB", shortLabel: "Drain" },
  gate: { colorHex: "#334155", shortLabel: "Gate" },
  bore_well: { colorHex: "#2563EB", shortLabel: "Well" },
  storage_shed: { colorHex: "#334155", shortLabel: "Shed" },
  access_track: { colorHex: "#64748B", shortLabel: "Track" },
  power_hazard: { colorHex: "#DC2626", shortLabel: "Hazard" },
  other: { colorHex: "#64748B", shortLabel: "Other" },
};
