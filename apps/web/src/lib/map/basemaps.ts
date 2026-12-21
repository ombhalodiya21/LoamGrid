// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import * as maplibregl from "maplibre-gl";
import type { StyleSpecification } from "maplibre-gl";
import { Protocol } from "pmtiles";
import { clientEnv } from "@/lib/env";

export type BasemapMode = "map" | "satellite";

let pmtilesProtocolRegistered = false;

/** Register the PMTiles protocol and static worker URL once with MapLibre GL JS. */
export function ensurePmtilesProtocol(): void {
  if (pmtilesProtocolRegistered) return;
  if (typeof window !== "undefined") {
    maplibregl.setWorkerUrl("/maplibre-gl-worker.mjs");
  }
  const protocol = new Protocol();
  maplibregl.addProtocol("pmtiles", protocol.tile);
  pmtilesProtocolRegistered = true;
}

export const FALLBACK_DAYLIGHT_STYLE: StyleSpecification = {
  version: 8,
  name: "LoamGrid Warm Alabaster Fallback",
  sources: {},
  layers: [
    {
      id: "lg-fallback-background",
      type: "background",
      paint: {
        "background-color": "#F7F8F5",
      },
    },
  ],
};

function buildPmtilesStyle(pmtilesUrl: string): StyleSpecification {
  const normalized = pmtilesUrl.startsWith("pmtiles://")
    ? pmtilesUrl
    : `pmtiles://${pmtilesUrl}`;
  return {
    version: 8,
    name: "LoamGrid Self-Hosted PMTiles Daylight",
    sources: {
      protomaps: {
        type: "vector",
        url: normalized,
        attribution: "\u00a9 OpenStreetMap contributors",
      },
    },
    layers: [
      {
        id: "lg-pmtiles-bg",
        type: "background",
        paint: { "background-color": "#F7F8F5" },
      },
      {
        id: "lg-pmtiles-water",
        type: "fill",
        source: "protomaps",
        "source-layer": "water",
        paint: { "fill-color": "#DBEAFE" },
      },
      {
        id: "lg-pmtiles-roads",
        type: "line",
        source: "protomaps",
        "source-layer": "roads",
        paint: { "line-color": "#D6DBD0", "line-width": 1.2 },
      },
    ],
  };
}

function buildSatelliteStyle(tilesUrl: string): StyleSpecification {
  return {
    version: 8,
    name: "EOxCloudless Sentinel-2 2025",
    sources: {
      eox_s2_cloudless: {
        type: "raster",
        tiles: [tilesUrl],
        tileSize: 256,
        maxzoom: 15,
        attribution:
          "Sentinel-2 cloudless - https://s2maps.eu by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2025)",
      },
    },
    layers: [
      {
        id: "lg-satellite-bg",
        type: "background",
        paint: { "background-color": "#E2E5DD" },
      },
      {
        id: "lg-satellite-raster",
        type: "raster",
        source: "eox_s2_cloudless",
        minzoom: 0,
        maxzoom: 22,
      },
    ],
  };
}

/** Return MapLibre style URL or StyleSpecification for the requested basemap mode. */
export function resolveBasemapStyle(mode: BasemapMode): string | StyleSpecification {
  if (mode === "satellite") {
    return buildSatelliteStyle(clientEnv.NEXT_PUBLIC_SATELLITE_TILES_URL);
  }
  if (clientEnv.NEXT_PUBLIC_PMTILES_URL) {
    return buildPmtilesStyle(clientEnv.NEXT_PUBLIC_PMTILES_URL);
  }
  return clientEnv.NEXT_PUBLIC_VECTOR_STYLE_URL;
}
