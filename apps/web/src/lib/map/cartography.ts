// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

/** Canonical 12-Color Living-Map Crop & Infrastructure Palette from docs/BRAND_AND_UI.md */
export const CROP_AND_FEATURE_PALETTE = [
  { key: "wheat", label: "Wheat Ochre", hex: "#D9A441", role: "Crop" },
  { key: "corn", label: "Corn Leaf", hex: "#4F9D54", role: "Crop" },
  { key: "soy", label: "Soy Sage", hex: "#789E7A", role: "Crop" },
  { key: "rice", label: "Rice Teal", hex: "#2A8C82", role: "Crop" },
  { key: "cotton", label: "Cotton Mist", hex: "#E5EAEF", role: "Crop" },
  { key: "orchard", label: "Orchard Plum", hex: "#8C5D8A", role: "Crop" },
  { key: "pulse", label: "Pulse Terracotta", hex: "#C96D4B", role: "Crop" },
  { key: "fallow", label: "Fallow Clay", hex: "#A88463", role: "Land state" },
  { key: "water", label: "Water / Irrigation Cobalt", hex: "#2563EB", role: "Feature" },
  { key: "track", label: "Access Track Slate", hex: "#64748B", role: "Feature" },
  { key: "structure", label: "Structure Charcoal", hex: "#334155", role: "Feature" },
  { key: "hazard", label: "Safety Hazard Red", hex: "#DC2626", role: "Feature" },
] as const;

export const PARCEL_LAYER_STYLE = {
  default: {
    fillOpacity: 0.2,
    satelliteFillOpacity: 0.22,
    innerStrokeColor: "#FFFFFF",
    innerStrokeWidth: 1.5,
    outerCasingColor: "rgba(20, 28, 22, 0.35)",
    outerCasingWidth: 3,
  },
  hover: {
    fillOpacity: 0.3,
    innerStrokeColor: "#FFFFFF",
    innerStrokeWidth: 2,
    outerCasingColor: "rgba(20, 28, 22, 0.45)",
    outerCasingWidth: 3.5,
  },
  selected: {
    fillOpacity: 0.26,
    innerStrokeColor: "#1DB954",
    innerStrokeWidth: 2.5,
    innerHaloColor: "#FFFFFF",
    innerHaloWidth: 1,
  },
  alert: {
    outerRingColor: "#C23B22",
    outerRingWidth: 2,
    dashArray: [3, 2] as const,
  },
} as const;

export const SPECTRAL_RAMPS = {
  NDVI: {
    code: "NDVI",
    formula: "(B08 - B04) / (B08 + B04)",
    role: "Canopy vigor",
    nativeResolutionM: 10,
    resamplingMethod: null as string | null,
    disclosure: "10 m native · ESTIMATED",
    stops: ["#C85A32", "#EAB308", "#84CC16", "#15803D"],
  },
  NDMI: {
    code: "NDMI",
    formula: "(B08 - B11) / (B08 + B11)",
    role: "Default canopy water index",
    nativeResolutionM: 20,
    resamplingMethod: "bilinear",
    disclosure: "20 m native SWIR · bilinear · ESTIMATED",
    stops: ["#D97706", "#E5E7EB", "#0284C7", "#1E3A8A"],
  },
  NDRE: {
    code: "NDRE",
    formula: "(B08 - B05) / (B08 + B05)",
    role: "Red-edge chlorophyll",
    nativeResolutionM: 20,
    resamplingMethod: "bilinear",
    disclosure: "20 m native red-edge · bilinear · ESTIMATED",
    stops: ["#B45309", "#FACC15", "#65A30D", "#166534"],
  },
  EVI: {
    code: "EVI",
    formula: "2.5 * (B08 - B04) / (B08 + 6 * B04 - 7.5 * B02 + 1)",
    role: "Enhanced vegetation index",
    nativeResolutionM: 10,
    resamplingMethod: null as string | null,
    disclosure: "10 m native (20 m red-edge companions) · ESTIMATED",
    stops: ["#B45309", "#FACC15", "#65A30D", "#166534"],
  },
  NDWI: {
    code: "NDWI",
    formula: "(B03 - B08) / (B03 + B08)",
    role: "Open water body detection only",
    nativeResolutionM: 10,
    resamplingMethod: null as string | null,
    disclosure: "10 m native · Open-water only · ESTIMATED",
    stops: ["#F0F2EC", "#93C5FD", "#2563EB", "#1E3A8A"],
  },
} as const;

export const MAP_ZOOM_THRESHOLDS = {
  clusterMaxZoom: 12,
  nameOnlyMinZoom: 12,
  nameOnlyMaxZoom: 14,
  detailMinZoom: 14,
} as const;

/** Accessible daylight swatch choices for user-edited management zones. */
export const DAYLIGHT_ZONE_SWATCHES = [
  "#C96D4B",
  "#E08E45",
  "#D9A441",
  "#4F9D54",
  "#1DB954",
  "#155734",
  "#2A8C82",
  "#2563EB",
  "#8C5D8A",
  "#A88463",
] as const;

/**
 * Locked deterministic MapLibre layer z-order (bottom to top):
 * basemap < spectral-overlay-slot (Phase 10) < parcel-fills
 * < management-zones-slot (Phase 16) < parcel-outlines
 * < farm-features < soil-sample-pins < parcel-labels < terra-draw.
 */
export const MAP_LAYER_ORDER = [
  "basemap",
  "spectral-overlay-slot",
  "parcel-fills",
  "management-zones-slot",
  "parcel-outlines",
  "farm-features",
  "soil-sample-pins",
  "parcel-labels",
  "terra-draw",
] as const;

export type MapLayerSlot = (typeof MAP_LAYER_ORDER)[number];

export const MAP_LAYER_SLOT_IDS: Record<MapLayerSlot, readonly string[]> = {
  basemap: ["lg-satellite-bg", "lg-satellite-raster"],
  "spectral-overlay-slot": ["lg-spectral-overlay-raster"],
  "parcel-fills": ["lg-parcels-fill"],
  "management-zones-slot": [
    "lg-zones-fill",
    "lg-zones-border",
    "lg-zones-highlight",
    "lg-zones-labels",
  ],
  "parcel-outlines": [
    "lg-parcels-casing",
    "lg-parcels-border",
    "lg-parcels-selected-halo",
    "lg-parcels-selected-stroke",
  ],
  "farm-features": [
    "lg-features-polygon-fill",
    "lg-features-line-casing",
    "lg-features-line",
    "lg-features-point-ring",
    "lg-features-point-dot",
  ],
  "soil-sample-pins": [
    "lg-soil-samples-pin",
    "lg-soil-samples-core",
    "lg-sensor-pins-ring",
    "lg-sensor-pins-core",
    "lg-scouting-pins-ring",
    "lg-scouting-pins-core",
  ],
  "parcel-labels": ["lg-parcels-labels-name", "lg-parcels-labels-detail"],
  "terra-draw": [],
};

export interface MapLayerOrderingTarget {
  getStyle: () => { layers?: Array<{ id: string }> } | undefined;
  getLayer: (id: string) => unknown;
  moveLayer: (id: string, beforeId?: string) => void;
}

/** Return the bottom-most existing overlay layer ID so basemap layers insert underneath it. */
export function getFirstOverlayLayerId(map: Pick<MapLayerOrderingTarget, "getLayer">): string | undefined {
  for (const slot of MAP_LAYER_ORDER) {
    if (slot === "basemap") continue;
    for (const id of MAP_LAYER_SLOT_IDS[slot]) {
      if (map.getLayer(id)) {
        return id;
      }
    }
  }
  return undefined;
}

/** Enforce deterministic MapLibre z-order across basemap toggles, data syncs, and Terra Draw. */
export function enforceMapLayerOrder(map: MapLayerOrderingTarget): void {
  for (const slot of MAP_LAYER_ORDER) {
    if (slot === "basemap") continue;
    if (slot === "terra-draw") {
      const styleLayers = map.getStyle()?.layers ?? [];
      for (const layer of styleLayers) {
        if (layer.id.startsWith("td-") && map.getLayer(layer.id)) {
          map.moveLayer(layer.id);
        }
      }
      continue;
    }
    for (const id of MAP_LAYER_SLOT_IDS[slot]) {
      if (map.getLayer(id)) {
        map.moveLayer(id);
      }
    }
  }
}
