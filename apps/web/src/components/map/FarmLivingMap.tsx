// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import {
  TerraDraw,
  TerraDrawLineStringMode,
  TerraDrawPointMode,
  TerraDrawPolygonMode,
  TerraDrawRenderMode,
  TerraDrawSelectMode,
} from "terra-draw";
import { TerraDrawMapLibreGLAdapter } from "terra-draw-maplibre-gl-adapter";
import {
  Check,
  Layers,
  MapPin,
  Maximize2,
  Minus,
  Pencil,
  Plus,
  Upload,
  X,
} from "lucide-react";
import { useTranslations } from "next-intl";
import type {
  DeviceItem,
  FarmFeatureSummary,
  FarmSummary,
  FieldEventItem,
  ParcelSummary,
  RasterDeliveryDescriptor,
  SoilSampleItem,
  VraRateGeoJsonFeatureCollection,
  ZoneGeoJsonFeatureCollection,
} from "@/lib/api/client";
import {
  ensureCompositeSatelliteLayers,
  ensurePmtilesProtocol,
  FALLBACK_DAYLIGHT_STYLE,
  resolveBasemapStyle,
  setSatelliteBasemapVisibility,
  type BasemapMode,
} from "@/lib/map/basemaps";
import { MapNoticeCard } from "@/components/map/MapErrorBoundary";
import {
  FEATURE_CATEGORY_META,
  formatArea,
  resolveParcelColorHex,
  type PreferredUnitSystem,
} from "@/lib/map/units";
import {
  PARCEL_LAYER_STYLE,
  enforceMapLayerOrder,
  getFirstOverlayLayerId,
} from "@/lib/map/cartography";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

export type MapDrawMode =
  | "idle"
  | "draw_parcel"
  | "edit_parcel"
  | "draw_feature_point"
  | "draw_feature_line"
  | "draw_feature_polygon";

export interface DrawnGeoJsonGeometry {
  type: "Point" | "LineString" | "Polygon";
  coordinates: unknown;
}

export interface SpectralOverlayInput {
  visible: boolean;
  opacity: number;
  status: string;
  delivery: RasterDeliveryDescriptor | null;
}

export interface ManagementZonesOverlayInput {
  visible: boolean;
  opacity: number;
  featureCollection: ZoneGeoJsonFeatureCollection | VraRateGeoJsonFeatureCollection | null;
  highlightedZoneId: string | null;
}

export interface FarmLivingMapProps {
  farm: FarmSummary;
  parcels: ParcelSummary[];
  features: FarmFeatureSummary[];
  soilSamples?: SoilSampleItem[];
  devices?: DeviceItem[];
  scoutingEvents?: FieldEventItem[];
  spectralOverlay?: SpectralOverlayInput | null;
  spectralControls?: React.ReactNode;
  managementZonesOverlay?: ManagementZonesOverlayInput | null;
  zoneControls?: React.ReactNode;
  selectedParcelId: string | null;
  selectedFeatureId: string | null;
  drawMode: MapDrawMode;
  editingParcelId: string | null;
  canWriteParcels: boolean;
  preferredUnits: PreferredUnitSystem;
  inspectorOpen: boolean;
  onSelectParcel: (parcelId: string) => void;
  onSelectFeature: (featureId: string) => void;
  onSelectZone?: (zoneId: string) => void;
  onHoverZone?: (zoneId: string | null) => void;
  onStartDrawParcel: () => void;
  onStartAddFeature: () => void;
  onOpenImport: () => void;
  onFinishDrawPolygon: (geometry: DrawnGeoJsonGeometry) => void;
  onFinishEditParcel: (parcelId: string, geometry: DrawnGeoJsonGeometry) => void;
  onFinishDrawFeature: (geometry: DrawnGeoJsonGeometry) => void;
  onCancelDraw: () => void;
  onSpectralOverlayError?: () => void;
  focusParcelRequestKey?: number;
}

interface HoverTooltipState {
  x: number;
  y: number;
  name: string;
  areaLabel: string;
  cropLabel: string;
}

const SPECTRAL_OVERLAY_SOURCE_ID = "lg-spectral-overlay-source";
const SPECTRAL_OVERLAY_LAYER_ID = "lg-spectral-overlay-raster";
const ZONES_SOURCE_ID = "lg-zones-source";
const PARCEL_SOURCE_ID = "lg-parcels-source";
const PARCEL_LABELS_SOURCE_ID = "lg-parcels-labels-source";
const FEATURE_SOURCE_ID = "lg-features-source";
const SOIL_SAMPLES_SOURCE_ID = "lg-soil-samples-source";
const DEVICES_SOURCE_ID = "lg-sensor-pins-source";
const SCOUTING_SOURCE_ID = "lg-scouting-pins-source";

function buildParcelsFeatureCollection(
  parcels: ParcelSummary[],
  preferredUnits: PreferredUnitSystem,
  editingParcelId: string | null,
  drawMode: MapDrawMode,
  fallbackCropText: string,
): GeoJSON.FeatureCollection<GeoJSON.Polygon> {
  return {
    type: "FeatureCollection",
    features: parcels
      .filter((p) => !(drawMode === "edit_parcel" && p.id === editingParcelId))
      .map((parcel) => {
        const areaLabel = formatArea(parcel.area_ha, preferredUnits);
        const cropLabel = parcel.active_season?.crop_name ?? fallbackCropText;
        return {
          type: "Feature",
          id: parcel.id,
          properties: {
            id: parcel.id,
            name: parcel.name,
            parcelCode: parcel.parcel_code,
            areaLabel,
            cropLabel,
            detailLabel: `${parcel.name}\n${areaLabel} · ${cropLabel}`,
            colorHex: resolveParcelColorHex(parcel),
          },
          geometry: {
            type: "Polygon",
            coordinates: parcel.boundary.coordinates,
          },
        };
      }),
  };
}

function buildParcelLabelsFeatureCollection(
  parcels: ParcelSummary[],
  preferredUnits: PreferredUnitSystem,
  editingParcelId: string | null,
  drawMode: MapDrawMode,
  fallbackCropText: string,
): GeoJSON.FeatureCollection<GeoJSON.Point> {
  return {
    type: "FeatureCollection",
    features: parcels
      .filter((p) => !(drawMode === "edit_parcel" && p.id === editingParcelId))
      .map((parcel) => {
        const areaLabel = formatArea(parcel.area_ha, preferredUnits);
        const cropLabel = parcel.active_season?.crop_name ?? fallbackCropText;
        const labelLon = parcel.label_point?.longitude ?? parcel.centroid.lon;
        const labelLat = parcel.label_point?.latitude ?? parcel.centroid.lat;
        return {
          type: "Feature",
          id: `${parcel.id}-label`,
          properties: {
            id: parcel.id,
            name: parcel.name,
            detailLabel: `${parcel.name}\n${areaLabel} · ${cropLabel}`,
          },
          geometry: {
            type: "Point",
            coordinates: [labelLon, labelLat],
          },
        };
      }),
  };
}

function resolveStyleFontStack(map: maplibregl.Map): string[] {
  const layers = map.getStyle()?.layers ?? [];
  for (const layer of layers) {
    if (layer.type === "symbol" && layer.layout && "text-font" in layer.layout) {
      const font = layer.layout["text-font"] as unknown;
      if (Array.isArray(font) && font.length > 0 && font.every((f): f is string => typeof f === "string")) {
        if (font[0]?.startsWith("Noto Sans")) {
          return ["Noto Sans Regular"];
        }
        return font;
      }
    }
  }
  return ["Noto Sans Regular"];
}

function buildFeaturesFeatureCollection(
  features: FarmFeatureSummary[],
): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: features.map((feat) => {
      const meta = FEATURE_CATEGORY_META[feat.category] ?? FEATURE_CATEGORY_META.other;
      return {
        type: "Feature",
        id: feat.id,
        properties: {
          id: feat.id,
          name: feat.name,
          category: feat.category,
          colorHex: meta.colorHex,
          shortLabel: meta.shortLabel,
        },
        geometry: feat.geometry as unknown as GeoJSON.Geometry,
      };
    }),
  };
}

function buildSoilSamplesFeatureCollection(
  samples: SoilSampleItem[],
): GeoJSON.FeatureCollection<GeoJSON.Point> {
  return {
    type: "FeatureCollection",
    features: samples.map((sample) => ({
      type: "Feature",
      id: sample.id,
      properties: {
        id: sample.id,
        sampleCode: sample.sample_code,
        depthLabel: `${sample.depth_top_cm}-${sample.depth_bottom_cm}cm`,
      },
      geometry: {
        type: "Point",
        coordinates: [sample.longitude, sample.latitude],
      },
    })),
  };
}

function buildDevicesFeatureCollection(
  devices: DeviceItem[],
): GeoJSON.FeatureCollection<GeoJSON.Point> {
  return {
    type: "FeatureCollection",
    features: devices.map((device) => ({
      type: "Feature",
      id: device.id,
      properties: {
        id: device.id,
        deviceCode: device.device_code,
        name: device.name,
        isVirtual: device.is_virtual,
      },
      geometry: {
        type: "Point",
        coordinates: [device.longitude, device.latitude],
      },
    })),
  };
}

function buildScoutingFeatureCollection(
  events: FieldEventItem[],
): GeoJSON.FeatureCollection<GeoJSON.Point> {
  return {
    type: "FeatureCollection",
    features: events.map((ev) => ({
      type: "Feature",
      id: ev.id,
      properties: {
        id: ev.id,
        title: ev.title,
        category: ev.category,
        severity: ev.severity,
      },
      geometry: {
        type: "Point",
        coordinates: [ev.longitude, ev.latitude],
      },
    })),
  };
}

function computeCollectionBounds(
  parcels: ParcelSummary[],
  features: FarmFeatureSummary[],
): maplibregl.LngLatBounds | null {
  const bounds = new maplibregl.LngLatBounds();
  let hasPoint = false;

  for (const parcel of parcels) {
    if (parcel.bbox && parcel.bbox.length === 4) {
      const [minLon, minLat, maxLon, maxLat] = parcel.bbox;
      if (
        Number.isFinite(minLon) &&
        Number.isFinite(minLat) &&
        Number.isFinite(maxLon) &&
        Number.isFinite(maxLat)
      ) {
        bounds.extend([minLon!, minLat!]);
        bounds.extend([maxLon!, maxLat!]);
        hasPoint = true;
        continue;
      }
    }
    for (const ring of parcel.boundary.coordinates) {
      for (const pt of ring) {
        if (pt.length >= 2 && Number.isFinite(pt[0]) && Number.isFinite(pt[1])) {
          bounds.extend([pt[0]!, pt[1]!]);
          hasPoint = true;
        }
      }
    }
  }

  for (const feat of features) {
    if (feat.geometry.type === "Point") {
      const coords = feat.geometry.coordinates as number[];
      if (coords.length >= 2) {
        bounds.extend([coords[0]!, coords[1]!]);
        hasPoint = true;
      }
    } else if (feat.geometry.type === "LineString") {
      for (const pt of feat.geometry.coordinates as number[][]) {
        if (pt.length >= 2) {
          bounds.extend([pt[0]!, pt[1]!]);
          hasPoint = true;
        }
      }
    } else if (feat.geometry.type === "Polygon") {
      for (const ring of feat.geometry.coordinates as number[][][]) {
        for (const pt of ring) {
          if (pt.length >= 2) {
            bounds.extend([pt[0]!, pt[1]!]);
            hasPoint = true;
          }
        }
      }
    }
  }

  return hasPoint ? bounds : null;
}

export function FarmLivingMap({
  farm,
  parcels,
  features,
  soilSamples = [],
  devices = [],
  scoutingEvents = [],
  spectralOverlay = null,
  spectralControls,
  managementZonesOverlay = null,
  zoneControls,
  selectedParcelId,
  selectedFeatureId,
  drawMode,
  editingParcelId,
  canWriteParcels,
  preferredUnits,
  inspectorOpen,
  onSelectParcel,
  onSelectFeature,
  onSelectZone,
  onHoverZone,
  onStartDrawParcel,
  onStartAddFeature,
  onOpenImport,
  onFinishDrawPolygon,
  onFinishEditParcel,
  onFinishDrawFeature,
  onCancelDraw,
  onSpectralOverlayError,
  focusParcelRequestKey,
}: FarmLivingMapProps) {
  const tm = useTranslations("map");
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const mapRef = React.useRef<maplibregl.Map | null>(null);
  const scaleControlRef = React.useRef<maplibregl.ScaleControl | null>(null);
  const drawRef = React.useRef<TerraDraw | null>(null);
  const editFeatureIdRef = React.useRef<string | null>(null);
  const hoveredParcelIdRef = React.useRef<string | null>(null);
  const fallbackAppliedRef = React.useRef(false);
  const spectralSignatureRef = React.useRef<string | null>(null);
  const retriedSpectralSigRef = React.useRef<string | null>(null);

  const [basemap, setBasemap] = React.useState<BasemapMode>("map");
  const [showParcelsLayer, setShowParcelsLayer] = React.useState(true);
  const [showFeaturesLayer, setShowFeaturesLayer] = React.useState(true);
  const [showLabelsLayer, setShowLabelsLayer] = React.useState(true);
  const [showSoilSamplesLayer, setShowSoilSamplesLayer] = React.useState(true);
  const [showSensorsLayer, setShowSensorsLayer] = React.useState(true);
  const [showScoutingLayer, setShowScoutingLayer] = React.useState(true);
  const [mapReady, setMapReady] = React.useState(false);
  const [webglUnavailable, setWebglUnavailable] = React.useState(false);
  const [contextLost, setContextLost] = React.useState(false);
  const [reloadNonce, setReloadNonce] = React.useState(0);
  const [hoverTooltip, setHoverTooltip] = React.useState<HoverTooltipState | null>(null);

  const latestCallbacksRef = React.useRef({
    onSelectParcel,
    onSelectFeature,
    onSelectZone,
    onHoverZone,
    onFinishDrawPolygon,
    onFinishDrawFeature,
    onSpectralOverlayError,
    drawMode,
  });

  const latestDataRef = React.useRef({
    parcels,
    features,
    soilSamples,
    devices,
    scoutingEvents,
    spectralOverlay,
    managementZonesOverlay,
    preferredUnits,
    editingParcelId,
    selectedParcelId,
    selectedFeatureId,
    basemap,
    showParcelsLayer,
    showFeaturesLayer,
    showLabelsLayer,
    showSoilSamplesLayer,
    showSensorsLayer,
    showScoutingLayer,
    fallbackCropText: tm("tooltipCropFallback"),
  });

  React.useEffect(() => {
    latestCallbacksRef.current = {
      onSelectParcel,
      onSelectFeature,
      onSelectZone,
      onHoverZone,
      onFinishDrawPolygon,
      onFinishDrawFeature,
      onSpectralOverlayError,
      drawMode,
    };
    latestDataRef.current = {
      parcels,
      features,
      soilSamples,
      devices,
      scoutingEvents,
      spectralOverlay,
      managementZonesOverlay,
      preferredUnits,
      editingParcelId,
      selectedParcelId,
      selectedFeatureId,
      basemap,
      showParcelsLayer,
      showFeaturesLayer,
      showLabelsLayer,
      showSoilSamplesLayer,
      showSensorsLayer,
      showScoutingLayer,
      fallbackCropText: tm("tooltipCropFallback"),
    };
  });

  const syncManagementZonesLayer = React.useCallback((map: maplibregl.Map) => {
    const zonesCfg = latestDataRef.current.managementZonesOverlay;
    const fc = zonesCfg?.featureCollection ?? null;
    const shouldRender = Boolean(zonesCfg && zonesCfg.visible && fc && fc.features.length > 0);
    const emptyFc: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
    const sourceData = (shouldRender && fc ? fc : emptyFc) as unknown as GeoJSON.GeoJSON;

    const existingSrc = map.getSource(ZONES_SOURCE_ID) as maplibregl.GeoJSONSource | undefined;
    if (existingSrc) {
      existingSrc.setData(sourceData);
    } else {
      map.addSource(ZONES_SOURCE_ID, {
        type: "geojson",
        data: sourceData,
        promoteId: "id",
      });
    }

    const highlightedId = zonesCfg?.highlightedZoneId ?? "";
    const baseOpacity = zonesCfg?.opacity ?? 0.58;
    const visibility = shouldRender ? "visible" : "none";

    if (!map.getLayer("lg-zones-fill")) {
      map.addLayer({
        id: "lg-zones-fill",
        type: "fill",
        source: ZONES_SOURCE_ID,
        paint: {
          "fill-color": ["get", "color_hex"],
          "fill-opacity": [
            "case",
            ["==", ["get", "id"], highlightedId],
            0.78,
            baseOpacity,
          ],
        },
      });
    } else {
      map.setPaintProperty("lg-zones-fill", "fill-opacity", [
        "case",
        ["==", ["get", "id"], highlightedId],
        0.78,
        baseOpacity,
      ]);
    }

    if (!map.getLayer("lg-zones-border")) {
      map.addLayer({
        id: "lg-zones-border",
        type: "line",
        source: ZONES_SOURCE_ID,
        paint: {
          "line-color": "#FFFFFF",
          "line-width": 1.25,
        },
      });
    }

    if (!map.getLayer("lg-zones-highlight")) {
      map.addLayer({
        id: "lg-zones-highlight",
        type: "line",
        source: ZONES_SOURCE_ID,
        filter: ["==", ["get", "id"], highlightedId],
        paint: {
          "line-color": "#0F172A",
          "line-width": 2,
        },
      });
    } else {
      map.setFilter("lg-zones-highlight", ["==", ["get", "id"], highlightedId]);
    }

    const hasGlyphs = Boolean(map.getStyle()?.glyphs);
    if (hasGlyphs && !map.getLayer("lg-zones-labels")) {
      const fontStack = resolveStyleFontStack(map);
      map.addLayer({
        id: "lg-zones-labels",
        type: "symbol",
        source: ZONES_SOURCE_ID,
        layout: {
          "text-field": ["coalesce", ["get", "display_rate_label"], ["get", "zone_code"]],
          "text-font": fontStack,
          "text-size": 11,
          "text-allow-overlap": false,
        },
        paint: {
          "text-color": "#FFFFFF",
          "text-halo-color": "#0F172A",
          "text-halo-width": 1.25,
        },
      });
    }

    for (const layerId of [
      "lg-zones-fill",
      "lg-zones-border",
      "lg-zones-highlight",
      "lg-zones-labels",
    ]) {
      if (map.getLayer(layerId)) {
        map.setLayoutProperty(layerId, "visibility", visibility);
      }
    }
  }, []);

  const syncSpectralOverlayLayer = React.useCallback((map: maplibregl.Map) => {
    const overlay = latestDataRef.current.spectralOverlay;
    const zonesOverlay = latestDataRef.current.managementZonesOverlay;
    const zonesActive = Boolean(
      zonesOverlay &&
        zonesOverlay.visible &&
        zonesOverlay.featureCollection &&
        zonesOverlay.featureCollection.features.length > 0,
    );
    const delivery = overlay?.delivery ?? null;
    const shouldRender = Boolean(
      overlay && overlay.visible && overlay.status === "ready" && delivery && !zonesActive,
    );

    if (!shouldRender || !delivery || !overlay) {
      if (map.getLayer(SPECTRAL_OVERLAY_LAYER_ID)) {
        map.removeLayer(SPECTRAL_OVERLAY_LAYER_ID);
      }
      if (map.getSource(SPECTRAL_OVERLAY_SOURCE_ID)) {
        map.removeSource(SPECTRAL_OVERLAY_SOURCE_ID);
      }
      spectralSignatureRef.current = null;
      return;
    }

    const sig = JSON.stringify({
      mode: delivery.mode,
      url: delivery.overlay_url,
      coords: delivery.image_coordinates,
    });

    if (spectralSignatureRef.current !== sig || !map.getSource(SPECTRAL_OVERLAY_SOURCE_ID)) {
      if (map.getLayer(SPECTRAL_OVERLAY_LAYER_ID)) {
        map.removeLayer(SPECTRAL_OVERLAY_LAYER_ID);
      }
      if (map.getSource(SPECTRAL_OVERLAY_SOURCE_ID)) {
        map.removeSource(SPECTRAL_OVERLAY_SOURCE_ID);
      }

      if (delivery.mode === "titiler") {
        map.addSource(SPECTRAL_OVERLAY_SOURCE_ID, {
          type: "raster",
          tiles: [delivery.overlay_url],
          tileSize: 256,
        });
      } else {
        const coords = delivery.image_coordinates as [
          [number, number],
          [number, number],
          [number, number],
          [number, number],
        ];
        map.addSource(SPECTRAL_OVERLAY_SOURCE_ID, {
          type: "image",
          url: delivery.overlay_url,
          coordinates: coords,
        });
      }
      spectralSignatureRef.current = sig;
    }

    if (!map.getLayer(SPECTRAL_OVERLAY_LAYER_ID)) {
      map.addLayer({
        id: SPECTRAL_OVERLAY_LAYER_ID,
        type: "raster",
        source: SPECTRAL_OVERLAY_SOURCE_ID,
        paint: {
          "raster-opacity": overlay.opacity,
          "raster-resampling": "nearest",
          "raster-fade-duration": 0,
        },
      });
    } else {
      map.setPaintProperty(SPECTRAL_OVERLAY_LAYER_ID, "raster-opacity", overlay.opacity);
    }

    enforceMapLayerOrder(map);
  }, []);

  const syncSourcesAndLayers = React.useCallback((map: maplibregl.Map) => {
    const data = latestDataRef.current;
    ensureCompositeSatelliteLayers(
      map,
      data.basemap === "satellite",
      getFirstOverlayLayerId(map),
    );
    const parcelFC = buildParcelsFeatureCollection(
      data.parcels,
      data.preferredUnits,
      data.editingParcelId,
      latestCallbacksRef.current.drawMode,
      data.fallbackCropText,
    );
    const parcelLabelsFC = buildParcelLabelsFeatureCollection(
      data.parcels,
      data.preferredUnits,
      data.editingParcelId,
      latestCallbacksRef.current.drawMode,
      data.fallbackCropText,
    );
    const featureFC = buildFeaturesFeatureCollection(data.features);
    const soilSamplesFC = buildSoilSamplesFeatureCollection(data.soilSamples);
    const devicesFC = buildDevicesFeatureCollection(data.devices);
    const scoutingFC = buildScoutingFeatureCollection(data.scoutingEvents);

    const existingParcelSrc = map.getSource(PARCEL_SOURCE_ID) as
      | maplibregl.GeoJSONSource
      | undefined;
    if (existingParcelSrc) {
      existingParcelSrc.setData(parcelFC);
    } else {
      map.addSource(PARCEL_SOURCE_ID, {
        type: "geojson",
        data: parcelFC,
        promoteId: "id",
      });
    }

    const existingLabelSrc = map.getSource(PARCEL_LABELS_SOURCE_ID) as
      | maplibregl.GeoJSONSource
      | undefined;
    if (existingLabelSrc) {
      existingLabelSrc.setData(parcelLabelsFC);
    } else {
      map.addSource(PARCEL_LABELS_SOURCE_ID, {
        type: "geojson",
        data: parcelLabelsFC,
        promoteId: "id",
      });
    }

    const existingFeatureSrc = map.getSource(FEATURE_SOURCE_ID) as
      | maplibregl.GeoJSONSource
      | undefined;
    if (existingFeatureSrc) {
      existingFeatureSrc.setData(featureFC);
    } else {
      map.addSource(FEATURE_SOURCE_ID, {
        type: "geojson",
        data: featureFC,
        promoteId: "id",
      });
    }

    const existingSoilSrc = map.getSource(SOIL_SAMPLES_SOURCE_ID) as
      | maplibregl.GeoJSONSource
      | undefined;
    if (existingSoilSrc) {
      existingSoilSrc.setData(soilSamplesFC);
    } else {
      map.addSource(SOIL_SAMPLES_SOURCE_ID, {
        type: "geojson",
        data: soilSamplesFC,
        promoteId: "id",
      });
    }

    const existingDevicesSrc = map.getSource(DEVICES_SOURCE_ID) as
      | maplibregl.GeoJSONSource
      | undefined;
    if (existingDevicesSrc) {
      existingDevicesSrc.setData(devicesFC);
    } else {
      map.addSource(DEVICES_SOURCE_ID, {
        type: "geojson",
        data: devicesFC,
        promoteId: "id",
      });
    }

    const existingScoutingSrc = map.getSource(SCOUTING_SOURCE_ID) as
      | maplibregl.GeoJSONSource
      | undefined;
    if (existingScoutingSrc) {
      existingScoutingSrc.setData(scoutingFC);
    } else {
      map.addSource(SCOUTING_SOURCE_ID, {
        type: "geojson",
        data: scoutingFC,
        promoteId: "id",
      });
    }

    const defaultOpacity =
      data.basemap === "satellite"
        ? PARCEL_LAYER_STYLE.default.satelliteFillOpacity
        : PARCEL_LAYER_STYLE.default.fillOpacity;
    const selectedId = data.selectedParcelId ?? "";
    const selectedFeatId = data.selectedFeatureId ?? "";

    if (!map.getLayer("lg-parcels-casing")) {
      map.addLayer({
        id: "lg-parcels-casing",
        type: "line",
        source: PARCEL_SOURCE_ID,
        paint: {
          "line-color": PARCEL_LAYER_STYLE.default.outerCasingColor,
          "line-width": [
            "case",
            ["boolean", ["feature-state", "hover"], false],
            PARCEL_LAYER_STYLE.hover.outerCasingWidth,
            PARCEL_LAYER_STYLE.default.outerCasingWidth,
          ],
        },
      });
    }

    if (!map.getLayer("lg-parcels-fill")) {
      map.addLayer({
        id: "lg-parcels-fill",
        type: "fill",
        source: PARCEL_SOURCE_ID,
        paint: {
          "fill-color": ["get", "colorHex"],
          "fill-opacity": [
            "case",
            ["==", ["get", "id"], selectedId],
            PARCEL_LAYER_STYLE.selected.fillOpacity,
            ["boolean", ["feature-state", "hover"], false],
            PARCEL_LAYER_STYLE.hover.fillOpacity,
            defaultOpacity,
          ],
        },
      });
    } else {
      map.setPaintProperty("lg-parcels-fill", "fill-opacity", [
        "case",
        ["==", ["get", "id"], selectedId],
        PARCEL_LAYER_STYLE.selected.fillOpacity,
        ["boolean", ["feature-state", "hover"], false],
        PARCEL_LAYER_STYLE.hover.fillOpacity,
        defaultOpacity,
      ]);
    }

    if (!map.getLayer("lg-parcels-border")) {
      map.addLayer({
        id: "lg-parcels-border",
        type: "line",
        source: PARCEL_SOURCE_ID,
        paint: {
          "line-color": PARCEL_LAYER_STYLE.default.innerStrokeColor,
          "line-width": [
            "case",
            ["boolean", ["feature-state", "hover"], false],
            PARCEL_LAYER_STYLE.hover.innerStrokeWidth,
            PARCEL_LAYER_STYLE.default.innerStrokeWidth,
          ],
        },
      });
    }

    if (!map.getLayer("lg-parcels-selected-halo")) {
      map.addLayer({
        id: "lg-parcels-selected-halo",
        type: "line",
        source: PARCEL_SOURCE_ID,
        filter: ["==", ["get", "id"], selectedId],
        paint: {
          "line-color": PARCEL_LAYER_STYLE.selected.innerHaloColor,
          "line-width": 4.5,
        },
      });
    } else {
      map.setFilter("lg-parcels-selected-halo", ["==", ["get", "id"], selectedId]);
    }

    if (!map.getLayer("lg-parcels-selected-stroke")) {
      map.addLayer({
        id: "lg-parcels-selected-stroke",
        type: "line",
        source: PARCEL_SOURCE_ID,
        filter: ["==", ["get", "id"], selectedId],
        paint: {
          "line-color": PARCEL_LAYER_STYLE.selected.innerStrokeColor,
          "line-width": PARCEL_LAYER_STYLE.selected.innerStrokeWidth,
        },
      });
    } else {
      map.setFilter("lg-parcels-selected-stroke", ["==", ["get", "id"], selectedId]);
    }

    const hasGlyphs = Boolean(map.getStyle()?.glyphs);
    if (hasGlyphs) {
      const fontStack = resolveStyleFontStack(map);
      if (!map.getLayer("lg-parcels-labels-name")) {
        map.addLayer({
          id: "lg-parcels-labels-name",
          type: "symbol",
          source: PARCEL_LABELS_SOURCE_ID,
          minzoom: 12,
          maxzoom: 14,
          layout: {
            "text-field": ["get", "name"],
            "text-font": fontStack,
            "text-size": 11,
            "text-allow-overlap": false,
          },
          paint: {
            "text-color": "#FFFFFF",
            "text-halo-color": "#141C16",
            "text-halo-width": 1.5,
          },
        });
      }
      if (!map.getLayer("lg-parcels-labels-detail")) {
        map.addLayer({
          id: "lg-parcels-labels-detail",
          type: "symbol",
          source: PARCEL_LABELS_SOURCE_ID,
          minzoom: 14,
          layout: {
            "text-field": ["get", "detailLabel"],
            "text-font": fontStack,
            "text-size": 11,
            "text-allow-overlap": false,
          },
          paint: {
            "text-color": "#FFFFFF",
            "text-halo-color": "#141C16",
            "text-halo-width": 1.5,
          },
        });
      }
    }

    if (!map.getLayer("lg-features-polygon-fill")) {
      map.addLayer({
        id: "lg-features-polygon-fill",
        type: "fill",
        source: FEATURE_SOURCE_ID,
        filter: ["==", ["geometry-type"], "Polygon"],
        paint: {
          "fill-color": ["get", "colorHex"],
          "fill-opacity": 0.25,
        },
      });
    }
    if (!map.getLayer("lg-features-line-casing")) {
      map.addLayer({
        id: "lg-features-line-casing",
        type: "line",
        source: FEATURE_SOURCE_ID,
        filter: ["in", ["geometry-type"], ["literal", ["LineString", "Polygon"]]],
        paint: {
          "line-color": "#FFFFFF",
          "line-width": 4,
        },
      });
    }
    if (!map.getLayer("lg-features-line")) {
      map.addLayer({
        id: "lg-features-line",
        type: "line",
        source: FEATURE_SOURCE_ID,
        filter: ["in", ["geometry-type"], ["literal", ["LineString", "Polygon"]]],
        paint: {
          "line-color": [
            "case",
            ["==", ["get", "id"], selectedFeatId],
            "#1DB954",
            ["get", "colorHex"],
          ],
          "line-width": 2,
        },
      });
    } else {
      map.setPaintProperty("lg-features-line", "line-color", [
        "case",
        ["==", ["get", "id"], selectedFeatId],
        "#1DB954",
        ["get", "colorHex"],
      ]);
    }

    if (!map.getLayer("lg-features-point-ring")) {
      map.addLayer({
        id: "lg-features-point-ring",
        type: "circle",
        source: FEATURE_SOURCE_ID,
        filter: ["==", ["geometry-type"], "Point"],
        paint: {
          "circle-radius": 11,
          "circle-color": "#FFFFFF",
          "circle-stroke-width": 2,
          "circle-stroke-color": [
            "case",
            ["==", ["get", "id"], selectedFeatId],
            "#1DB954",
            ["get", "colorHex"],
          ],
        },
      });
    } else {
      map.setPaintProperty("lg-features-point-ring", "circle-stroke-color", [
        "case",
        ["==", ["get", "id"], selectedFeatId],
        "#1DB954",
        ["get", "colorHex"],
      ]);
    }

    if (!map.getLayer("lg-features-point-dot")) {
      map.addLayer({
        id: "lg-features-point-dot",
        type: "circle",
        source: FEATURE_SOURCE_ID,
        filter: ["==", ["geometry-type"], "Point"],
        paint: {
          "circle-radius": 4,
          "circle-color": ["get", "colorHex"],
        },
      });
    }

    const parcelVisibility = data.showParcelsLayer ? "visible" : "none";
    for (const layerId of [
      "lg-parcels-casing",
      "lg-parcels-fill",
      "lg-parcels-border",
      "lg-parcels-selected-halo",
      "lg-parcels-selected-stroke",
    ]) {
      if (map.getLayer(layerId)) {
        map.setLayoutProperty(layerId, "visibility", parcelVisibility);
      }
    }

    const labelsVisibility = data.showParcelsLayer && data.showLabelsLayer ? "visible" : "none";
    for (const layerId of ["lg-parcels-labels-name", "lg-parcels-labels-detail"]) {
      if (map.getLayer(layerId)) {
        map.setLayoutProperty(layerId, "visibility", labelsVisibility);
      }
    }

    const featureVisibility = data.showFeaturesLayer ? "visible" : "none";
    for (const layerId of [
      "lg-features-polygon-fill",
      "lg-features-line-casing",
      "lg-features-line",
      "lg-features-point-ring",
      "lg-features-point-dot",
    ]) {
      if (map.getLayer(layerId)) {
        map.setLayoutProperty(layerId, "visibility", featureVisibility);
      }
    }

    if (!map.getLayer("lg-soil-samples-pin")) {
      map.addLayer({
        id: "lg-soil-samples-pin",
        type: "circle",
        source: SOIL_SAMPLES_SOURCE_ID,
        paint: {
          "circle-radius": 10,
          "circle-color": "#FFFFFF",
          "circle-stroke-width": 2.5,
          "circle-stroke-color": "#155734",
        },
      });
    }
    if (!map.getLayer("lg-soil-samples-core")) {
      map.addLayer({
        id: "lg-soil-samples-core",
        type: "circle",
        source: SOIL_SAMPLES_SOURCE_ID,
        paint: {
          "circle-radius": 3.5,
          "circle-color": "#155734",
        },
      });
    }
    const soilVisibility = data.showSoilSamplesLayer ? "visible" : "none";
    for (const layerId of ["lg-soil-samples-pin", "lg-soil-samples-core"]) {
      if (map.getLayer(layerId)) {
        map.setLayoutProperty(layerId, "visibility", soilVisibility);
      }
    }

    if (!map.getLayer("lg-sensor-pins-ring")) {
      map.addLayer({
        id: "lg-sensor-pins-ring",
        type: "circle",
        source: DEVICES_SOURCE_ID,
        paint: {
          "circle-radius": 10,
          "circle-color": "#FFFFFF",
          "circle-stroke-width": 2.5,
          "circle-stroke-color": [
            "case",
            ["boolean", ["get", "isVirtual"], false],
            "#5B3E96",
            "#155734",
          ],
        },
      });
    }
    if (!map.getLayer("lg-sensor-pins-core")) {
      map.addLayer({
        id: "lg-sensor-pins-core",
        type: "circle",
        source: DEVICES_SOURCE_ID,
        paint: {
          "circle-radius": 3.5,
          "circle-color": [
            "case",
            ["boolean", ["get", "isVirtual"], false],
            "#5B3E96",
            "#155734",
          ],
        },
      });
    }
    const sensorsVisibility = data.showSensorsLayer ? "visible" : "none";
    for (const layerId of ["lg-sensor-pins-ring", "lg-sensor-pins-core"]) {
      if (map.getLayer(layerId)) {
        map.setLayoutProperty(layerId, "visibility", sensorsVisibility);
      }
    }

    if (!map.getLayer("lg-scouting-pins-ring")) {
      map.addLayer({
        id: "lg-scouting-pins-ring",
        type: "circle",
        source: SCOUTING_SOURCE_ID,
        paint: {
          "circle-radius": 10,
          "circle-color": "#FFFFFF",
          "circle-stroke-width": 2.5,
          "circle-stroke-color": [
            "match",
            ["get", "severity"],
            "high",
            "#9F2B1C",
            "moderate",
            "#D9A441",
            "#2563EB",
          ],
        },
      });
    }
    if (!map.getLayer("lg-scouting-pins-core")) {
      map.addLayer({
        id: "lg-scouting-pins-core",
        type: "circle",
        source: SCOUTING_SOURCE_ID,
        paint: {
          "circle-radius": 3.5,
          "circle-color": [
            "match",
            ["get", "severity"],
            "high",
            "#9F2B1C",
            "moderate",
            "#D9A441",
            "#2563EB",
          ],
        },
      });
    }
    const scoutingVisibility = data.showScoutingLayer ? "visible" : "none";
    for (const layerId of ["lg-scouting-pins-ring", "lg-scouting-pins-core"]) {
      if (map.getLayer(layerId)) {
        map.setLayoutProperty(layerId, "visibility", scoutingVisibility);
      }
    }

    syncSpectralOverlayLayer(map);
    syncManagementZonesLayer(map);
    enforceMapLayerOrder(map);
  }, [syncSpectralOverlayLayer, syncManagementZonesLayer]);

  const stopTerraDraw = React.useCallback(() => {
    const draw = drawRef.current;
    if (draw) {
      try {
        draw.setMode("static");
      } catch {
        // Ignore mode reset errors if Terra Draw was never started or already disposed.
      }
      try {
        draw.clear();
      } catch {
        // Ignore clear errors during teardown.
      }
      try {
        draw.stop();
      } catch {
        // Ignore cleanup errors when style/canvas is already disposed or replaced.
      }
      drawRef.current = null;
    }
    editFeatureIdRef.current = null;
  }, []);

  const applyDrawModeToInstance = React.useCallback(
    (
      draw: TerraDraw,
      mode: MapDrawMode,
      editParcelId: string | null,
      parcelList: ParcelSummary[],
    ) => {
      try {
        draw.setMode("static");
        draw.clear();
        editFeatureIdRef.current = null;

        if (mode === "draw_parcel") {
          draw.setMode("polygon");
        } else if (mode === "draw_feature_point") {
          draw.setMode("point");
        } else if (mode === "draw_feature_line") {
          draw.setMode("linestring");
        } else if (mode === "draw_feature_polygon") {
          draw.setMode("polygon");
        } else if (mode === "edit_parcel" && editParcelId) {
          const target = parcelList.find((p) => p.id === editParcelId);
          if (target) {
            const added = draw.addFeatures([
              {
                type: "Feature",
                geometry: {
                  type: "Polygon",
                  coordinates: target.boundary.coordinates,
                },
                properties: {
                  mode: "polygon",
                },
              },
            ]);
            const validIds = added
              .filter((res) => res.valid && res.id)
              .map((res) => String(res.id));
            draw.setMode("select");
            if (validIds[0]) {
              editFeatureIdRef.current = validIds[0];
              draw.selectFeature(validIds[0]);
            }
          }
        }
      } catch {
        // Ignore transient style reload races; style.load will re-initialize TerraDraw.
      }
    },
    [],
  );

  const initTerraDraw = React.useCallback((map: maplibregl.Map): TerraDraw | null => {
    try {
      const draw = new TerraDraw({
        adapter: new TerraDrawMapLibreGLAdapter({ map }),
        modes: [
          new TerraDrawRenderMode({ modeName: "static", styles: {} }),
          new TerraDrawPolygonMode(),
          new TerraDrawLineStringMode(),
          new TerraDrawPointMode(),
          new TerraDrawSelectMode({
            keyEvents: { deselect: null, delete: null, rotate: null, scale: null },
            flags: {
              polygon: {
                feature: {
                  draggable: false,
                  coordinates: {
                    midpoints: true,
                    draggable: true,
                    deletable: true,
                  },
                },
              },
            },
          }),
        ],
      });
      draw.start();
      draw.setMode("static");

      draw.on("finish", (finishedId) => {
        const mode = latestCallbacksRef.current.drawMode;
        const feat = draw.getSnapshotFeature(finishedId);
        if (!feat) return;
        const geom: DrawnGeoJsonGeometry = {
          type: feat.geometry.type as DrawnGeoJsonGeometry["type"],
          coordinates: feat.geometry.coordinates,
        };

        if (mode === "draw_parcel") {
          draw.clear();
          draw.setMode("static");
          latestCallbacksRef.current.onFinishDrawPolygon(geom);
        } else if (
          mode === "draw_feature_point" ||
          mode === "draw_feature_line" ||
          mode === "draw_feature_polygon"
        ) {
          draw.clear();
          draw.setMode("static");
          latestCallbacksRef.current.onFinishDrawFeature(geom);
        }
      });

      drawRef.current = draw;
      enforceMapLayerOrder(map);
      return draw;
    } catch {
      return null;
    }
  }, []);

  React.useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    let disposed = false;
    fallbackAppliedRef.current = false;
    hoveredParcelIdRef.current = null;

    let map: maplibregl.Map;
    try {
      ensurePmtilesProtocol();
      const initialBounds = computeCollectionBounds(
        latestDataRef.current.parcels,
        latestDataRef.current.features,
      );
      const initialCenter: [number, number] = farm.default_location
        ? [farm.default_location.lon, farm.default_location.lat]
        : [10.0, 20.0];

      map = new maplibregl.Map({
        container,
        style: resolveBasemapStyle("map"),
        center: initialCenter,
        zoom: farm.default_location ? 13 : 2,
        attributionControl: false,
      });

      if (initialBounds) {
        map.fitBounds(initialBounds, { padding: 72, maxZoom: 16, duration: 0 });
      }
    } catch {
      window.setTimeout(() => {
        if (!disposed) setWebglUnavailable(true);
      }, 0);
      return;
    }

    mapRef.current = map;
    map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");
    const scaleCtrl = new maplibregl.ScaleControl({
      maxWidth: 110,
      unit: latestDataRef.current.preferredUnits === "imperial" ? "imperial" : "metric",
    });
    scaleControlRef.current = scaleCtrl;
    map.addControl(scaleCtrl, "bottom-left");

    const canvas = map.getCanvas();
    const handleContextLost = (event: Event) => {
      event.preventDefault();
      if (!disposed) {
        setContextLost(true);
      }
    };
    const handleContextRestored = () => {
      if (!disposed) {
        setContextLost(false);
        try {
          map.resize();
          if (map.isStyleLoaded()) {
            syncSourcesAndLayers(map);
          }
        } catch {
          // Ignore transient restore errors.
        }
      }
    };
    canvas.addEventListener("webglcontextlost", handleContextLost);
    canvas.addEventListener("webglcontextrestored", handleContextRestored);

    map.on("error", (errEvent) => {
      if (disposed) return;
      const errObj =
        errEvent && typeof errEvent === "object"
          ? (errEvent as { sourceId?: string; error?: { status?: number; message?: string } })
          : null;
      if (errObj?.sourceId === SPECTRAL_OVERLAY_SOURCE_ID) {
        const status = errObj.error?.status;
        const msg = String(errObj.error?.message ?? "");
        const isExpiredOrAuth = status === 403 || /\b403\b|forbidden|expired/i.test(msg);
        const currentSig = spectralSignatureRef.current;
        if (
          (isExpiredOrAuth || status === undefined) &&
          currentSig &&
          retriedSpectralSigRef.current !== currentSig
        ) {
          retriedSpectralSigRef.current = currentSig;
          latestCallbacksRef.current.onSpectralOverlayError?.();
        }
        return;
      }

      // Only fall back when the primary style itself fails to load (never on transient tile errors).
      const hasSourceError = Boolean(errObj?.sourceId);
      if (!hasSourceError && !map.isStyleLoaded() && !fallbackAppliedRef.current) {
        fallbackAppliedRef.current = true;
        stopTerraDraw();
        try {
          map.setStyle(FALLBACK_DAYLIGHT_STYLE, { diff: false });
        } catch {
          // Ignore style fallback errors during unmount.
        }
      }
    });

    map.on("style.load", () => {
      if (disposed) return;
      syncSourcesAndLayers(map);
      if (!drawRef.current) {
        const draw = initTerraDraw(map);
        if (draw) {
          applyDrawModeToInstance(
            draw,
            latestCallbacksRef.current.drawMode,
            latestDataRef.current.editingParcelId,
            latestDataRef.current.parcels,
          );
        }
      }
    });

    map.on("load", () => {
      if (disposed) return;
      syncSourcesAndLayers(map);
      if (!drawRef.current) {
        const draw = initTerraDraw(map);
        if (draw) {
          applyDrawModeToInstance(
            draw,
            latestCallbacksRef.current.drawMode,
            latestDataRef.current.editingParcelId,
            latestDataRef.current.parcels,
          );
        }
      }
      setMapReady(true);
    });

    map.on("mousemove", "lg-parcels-fill", (e: maplibregl.MapLayerMouseEvent) => {
      if (disposed || latestCallbacksRef.current.drawMode !== "idle") {
        setHoverTooltip(null);
        return;
      }
      const feat = e.features?.[0];
      if (!feat) return;
      const featId = String(feat.properties?.id ?? "");
      if (hoveredParcelIdRef.current && hoveredParcelIdRef.current !== featId) {
        map.setFeatureState(
          { source: PARCEL_SOURCE_ID, id: hoveredParcelIdRef.current },
          { hover: false },
        );
      }
      hoveredParcelIdRef.current = featId;
      map.setFeatureState({ source: PARCEL_SOURCE_ID, id: featId }, { hover: true });
      map.getCanvas().style.cursor = "pointer";
      setHoverTooltip({
        x: e.point.x,
        y: e.point.y,
        name: String(feat.properties?.name ?? ""),
        areaLabel: String(feat.properties?.areaLabel ?? ""),
        cropLabel: String(feat.properties?.cropLabel ?? ""),
      });
    });

    map.on("mouseleave", "lg-parcels-fill", () => {
      if (disposed) return;
      if (hoveredParcelIdRef.current) {
        map.setFeatureState(
          { source: PARCEL_SOURCE_ID, id: hoveredParcelIdRef.current },
          { hover: false },
        );
        hoveredParcelIdRef.current = null;
      }
      map.getCanvas().style.cursor = "";
      setHoverTooltip(null);
    });

    map.on("mousemove", "lg-zones-fill", (e: maplibregl.MapLayerMouseEvent) => {
      if (disposed || latestCallbacksRef.current.drawMode !== "idle") return;
      const feat = e.features?.[0];
      if (!feat) return;
      const zid = String(feat.properties?.id ?? "");
      if (zid) {
        map.getCanvas().style.cursor = "pointer";
        latestCallbacksRef.current.onHoverZone?.(zid);
      }
    });

    map.on("mouseleave", "lg-zones-fill", () => {
      if (disposed) return;
      latestCallbacksRef.current.onHoverZone?.(null);
    });

    map.on("click", (e: maplibregl.MapMouseEvent) => {
      if (disposed || latestCallbacksRef.current.drawMode !== "idle") return;
      const featureHits = map.queryRenderedFeatures(e.point, {
        layers: ["lg-features-point-ring", "lg-features-line", "lg-features-polygon-fill"].filter(
          (id) => Boolean(map.getLayer(id)),
        ),
      });
      if (featureHits.length > 0) {
        const fid = String(featureHits[0]!.properties?.id ?? "");
        if (fid) {
          latestCallbacksRef.current.onSelectFeature(fid);
          return;
        }
      }
      const zoneHits = map.queryRenderedFeatures(e.point, {
        layers: ["lg-zones-fill"].filter((id) => Boolean(map.getLayer(id))),
      });
      if (zoneHits.length > 0) {
        const zid = String(zoneHits[0]!.properties?.id ?? "");
        if (zid) {
          latestCallbacksRef.current.onSelectZone?.(zid);
          return;
        }
      }
      const parcelHits = map.queryRenderedFeatures(e.point, {
        layers: ["lg-parcels-fill"].filter((id) => Boolean(map.getLayer(id))),
      });
      if (parcelHits.length > 0) {
        const pid = String(parcelHits[0]!.properties?.id ?? "");
        if (pid) {
          latestCallbacksRef.current.onSelectParcel(pid);
        }
      }
    });

    const resizeObserver = new ResizeObserver(() => {
      if (disposed) return;
      try {
        map.resize();
      } catch {
        // Ignore resize on disposed map.
      }
    });
    resizeObserver.observe(container);

    // Strict ordered teardown for React StrictMode: ResizeObserver -> TerraDraw -> MapLibre
    return () => {
      disposed = true;
      canvas.removeEventListener("webglcontextlost", handleContextLost);
      canvas.removeEventListener("webglcontextrestored", handleContextRestored);
      resizeObserver.disconnect();
      stopTerraDraw();
      scaleControlRef.current = null;
      mapRef.current = null;
      setMapReady(false);
      map.remove();
    };
    // Re-create Map instance when farm changes or user clicks Reload map.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [farm.id, reloadNonce]);

  // Toggle Map <-> Satellite basemap visibility inside the single composite style without calling setStyle()
  React.useEffect(() => {
    const map = mapRef.current;
    if (!map || !map.getStyle() || (!mapReady && !map.isStyleLoaded())) return;
    ensureCompositeSatelliteLayers(
      map,
      basemap === "satellite",
      getFirstOverlayLayerId(map),
    );
    setSatelliteBasemapVisibility(map, basemap === "satellite");
    enforceMapLayerOrder(map);
  }, [basemap, mapReady]);

  // Keep MapLibre ScaleControl unit synced with user's Metric / Imperial preference
  React.useEffect(() => {
    scaleControlRef.current?.setUnit(preferredUnits === "imperial" ? "imperial" : "metric");
  }, [preferredUnits]);

  // Sync GeoJSON sources, selection, visibility, and units
  React.useEffect(() => {
    const map = mapRef.current;
    if (!map || !map.getStyle() || (!mapReady && !map.isStyleLoaded())) return;
    syncSourcesAndLayers(map);
  }, [
    parcels,
    features,
    soilSamples,
    devices,
    scoutingEvents,
    spectralOverlay,
    managementZonesOverlay,
    selectedParcelId,
    selectedFeatureId,
    preferredUnits,
    showParcelsLayer,
    showFeaturesLayer,
    showLabelsLayer,
    showSoilSamplesLayer,
    showSensorsLayer,
    showScoutingLayer,
    basemap,
    drawMode,
    editingParcelId,
    mapReady,
    syncSourcesAndLayers,
  ]);

  // Sync Terra Draw active mode without clearing active vertices on unrelated parcel list updates
  React.useEffect(() => {
    const draw = drawRef.current;
    if (!draw || !mapReady) return;
    applyDrawModeToInstance(draw, drawMode, editingParcelId, latestDataRef.current.parcels);
  }, [drawMode, editingParcelId, mapReady, applyDrawModeToInstance]);

  // Fly to selected parcel using its authoritative PostGIS bbox when requested
  React.useEffect(() => {
    const map = mapRef.current;
    const container = containerRef.current;
    if (!map || !container || !selectedParcelId || !focusParcelRequestKey) return;
    const target = parcels.find((p) => p.id === selectedParcelId);
    if (!target) return;
    const bounds = computeCollectionBounds([target], []);
    if (bounds) {
      const cw = container.clientWidth || 320;
      const ch = container.clientHeight || 320;
      const isDesktop = cw >= 720 && typeof window !== "undefined" && window.innerWidth >= 1024;
      const edgePad = Math.max(16, Math.min(72, Math.floor(Math.min(cw, ch) * 0.12)));
      const rightPad = isDesktop && inspectorOpen ? Math.min(420, Math.floor(cw * 0.45)) : edgePad;
      try {
        map.fitBounds(bounds, {
          padding: {
            top: edgePad,
            bottom: edgePad,
            left: edgePad,
            right: rightPad,
          },
          maxZoom: 16,
          duration: 300,
        });
      } catch {
        // Ignore fitBounds if container is temporarily zero-sized during layout transitions.
      }
    }
  }, [focusParcelRequestKey, selectedParcelId, parcels, inspectorOpen]);

  function handleFitFarm() {
    const map = mapRef.current;
    const container = containerRef.current;
    if (!map || !container) return;
    const bounds = computeCollectionBounds(parcels, features);
    if (bounds) {
      const cw = container.clientWidth || 320;
      const ch = container.clientHeight || 320;
      const isDesktop = cw >= 720 && typeof window !== "undefined" && window.innerWidth >= 1024;
      const edgePad = Math.max(16, Math.min(72, Math.floor(Math.min(cw, ch) * 0.12)));
      const rightPad = isDesktop && inspectorOpen ? Math.min(410, Math.floor(cw * 0.45)) : edgePad;
      try {
        map.fitBounds(bounds, {
          padding: {
            top: edgePad,
            bottom: edgePad,
            left: edgePad,
            right: rightPad,
          },
          maxZoom: 16,
          duration: 300,
        });
      } catch {
        // Ignore fitBounds if container is temporarily zero-sized.
      }
    } else if (farm.default_location) {
      map.flyTo({
        center: [farm.default_location.lon, farm.default_location.lat],
        zoom: 13,
        duration: 300,
      });
    }
  }

  function handleSaveEditedBoundary() {
    const draw = drawRef.current;
    if (!draw || !editingParcelId) return;
    const snapshot = draw.getSnapshot();
    const targetFeat =
      (editFeatureIdRef.current
        ? snapshot.find((f) => String(f.id) === editFeatureIdRef.current)
        : undefined) ?? snapshot.find((f) => f.geometry.type === "Polygon");
    if (!targetFeat) return;
    onFinishEditParcel(editingParcelId, {
      type: "Polygon",
      coordinates: targetFeat.geometry.coordinates,
    });
  }

  const activeHintText =
    drawMode === "draw_parcel"
      ? tm("drawParcelHint")
      : drawMode === "edit_parcel"
        ? tm("editBoundaryHint")
        : drawMode === "draw_feature_point"
          ? tm("drawPointHint")
          : drawMode === "draw_feature_line"
            ? tm("drawLineHint")
            : drawMode === "draw_feature_polygon"
              ? tm("drawPolygonHint")
              : null;

  const hasZeroParcels = parcels.length === 0;

  function handleReloadMap() {
    setWebglUnavailable(false);
    setContextLost(false);
    setReloadNonce((n) => n + 1);
  }

  return (
    <div className="relative h-full w-full overflow-hidden bg-(--lg-canvas)">
      {webglUnavailable ? (
        <MapNoticeCard
          title={tm("webglFallbackTitle")}
          body={tm("webglFallbackBody")}
          reloadLabel={tm("reloadMapAction")}
          onReload={handleReloadMap}
          testId="map-webgl-fallback"
        />
      ) : (
        <>
          <div
            ref={containerRef}
            data-testid="farm-living-map-canvas"
            className="h-full w-full"
          />
          {contextLost ? (
            <div className="absolute inset-0 z-(--lg-z-drawer)">
              <MapNoticeCard
                title={tm("webglContextLostTitle")}
                body={tm("webglContextLostBody")}
                reloadLabel={tm("reloadMapAction")}
                onReload={handleReloadMap}
                testId="map-webgl-context-lost"
              />
            </div>
          ) : null}
        </>
      )}

      {/* Non-blocking hover pill tooltip */}
      {hoverTooltip ? (
        <div
          style={{
            left: Math.max(12, hoverTooltip.x + 12),
            top: Math.max(12, hoverTooltip.y - 36),
          }}
          className="pointer-events-none absolute z-(--lg-z-popover) rounded-full border border-(--lg-border) bg-(--lg-overlay-surface) px-3 py-1 text-xs shadow-(--lg-overlay-shadow)"
        >
          <span className="font-display font-semibold text-(--lg-ink-primary)">
            {hoverTooltip.name}
          </span>
          <span className="mx-1.5 text-(--lg-ink-muted)">·</span>
          <span className="tabular-data text-(--lg-ink-primary)">{hoverTooltip.areaLabel}</span>
          <span className="mx-1.5 text-(--lg-ink-muted)">·</span>
          <span className="text-(--lg-ink-secondary)">{hoverTooltip.cropLabel}</span>
        </div>
      ) : null}

      {/* Top protected corner lanes (flex-wrap prevents collisions across 390px–1440px) */}
      <div
        className={cn(
          "pointer-events-none absolute inset-x-3 top-3 z-(--lg-z-map-overlay) flex flex-wrap items-start justify-between gap-2 transition-all duration-150",
          inspectorOpen ? "lg:right-[372px]" : "",
        )}
      >
        {/* Top-Left Lane: Draw & Import controls */}
        <div className="pointer-events-auto flex flex-wrap items-center gap-1.5">
          {canWriteParcels && drawMode === "idle" ? (
            <>
              <Button
                variant={hasZeroParcels ? "secondary" : "primary"}
                size="sm"
                onClick={onStartDrawParcel}
                className={hasZeroParcels ? "bg-(--lg-overlay-surface) shadow-(--lg-overlay-shadow)" : "shadow-(--lg-overlay-shadow)"}
              >
                <Pencil className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                <span>{tm("drawParcelAction")}</span>
                <kbd className="tabular-data hidden rounded border border-current/25 px-1 text-[10px] sm:inline">
                  D
                </kbd>
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={onOpenImport}
                className="bg-(--lg-overlay-surface) shadow-(--lg-overlay-shadow)"
              >
                <Upload className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <span>{tm("importGeoJsonAction")}</span>
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={onStartAddFeature}
                className="bg-(--lg-overlay-surface) shadow-(--lg-overlay-shadow)"
              >
                <MapPin className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <span>{tm("addFeatureAction")}</span>
                <kbd className="tabular-data hidden rounded border border-(--lg-border) bg-(--lg-surface-muted) px-1 text-[10px] text-(--lg-ink-muted) sm:inline">
                  F
                </kbd>
              </Button>
            </>
          ) : null}

          {drawMode === "edit_parcel" ? (
            <div className="flex items-center gap-1.5 rounded-[10px] border border-(--lg-border) bg-(--lg-overlay-surface) p-1 shadow-(--lg-overlay-shadow)">
              <Button variant="primary" size="sm" onClick={handleSaveEditedBoundary}>
                <Check className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                {tm("saveBoundaryAction")}
              </Button>
              <Button variant="secondary" size="sm" onClick={onCancelDraw}>
                <X className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                {tm("cancelDrawAction")}
              </Button>
            </div>
          ) : null}

          {drawMode !== "idle" && drawMode !== "edit_parcel" ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={onCancelDraw}
              className="bg-(--lg-overlay-surface) shadow-(--lg-overlay-shadow)"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              {tm("cancelDrawAction")} (Esc)
            </Button>
          ) : null}
        </div>

        {/* Top-Right Lane: Basemap Switcher + Layers Popover */}
        <div className="pointer-events-auto flex items-center gap-1.5">
          <div
            role="group"
            aria-label={tm("basemapMap")}
            className="inline-flex items-center rounded-[10px] border border-(--lg-border) bg-(--lg-overlay-surface) p-0.5 shadow-(--lg-overlay-shadow)"
          >
            <button
              type="button"
              onClick={() => setBasemap("map")}
              aria-pressed={basemap === "map"}
              className={cn(
                "rounded-[7px] px-2.5 py-1 text-xs font-medium transition-colors duration-150",
                basemap === "map"
                  ? "bg-(--lg-pine-soft) text-(--lg-pine)"
                  : "text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)",
              )}
            >
              {tm("basemapMap")}
            </button>
            <button
              type="button"
              onClick={() => setBasemap("satellite")}
              aria-pressed={basemap === "satellite"}
              className={cn(
                "rounded-[7px] px-2.5 py-1 text-xs font-medium transition-colors duration-150",
                basemap === "satellite"
                  ? "bg-(--lg-pine-soft) text-(--lg-pine)"
                  : "text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)",
              )}
            >
              {tm("basemapSatellite")}
            </button>
          </div>

          <Popover>
            <PopoverTrigger asChild>
              <Button
                variant="secondary"
                size="sm"
                className="bg-(--lg-overlay-surface) shadow-(--lg-overlay-shadow)"
              >
                <Layers className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <span>{tm("layersButton")}</span>
              </Button>
            </PopoverTrigger>
            <PopoverContent align="end" className="w-52 space-y-2 p-3 text-xs">
              <div className="font-display font-semibold text-(--lg-ink-primary)">
                {tm("layersButton")}
              </div>
              <label className="flex cursor-pointer items-center justify-between gap-2 py-1">
                <span className="text-(--lg-ink-secondary)">{tm("layerParcels")}</span>
                <input
                  type="checkbox"
                  checked={showParcelsLayer}
                  onChange={(e) => setShowParcelsLayer(e.target.checked)}
                  className="h-4 w-4 accent-(--lg-pine)"
                />
              </label>
              <label className="flex cursor-pointer items-center justify-between gap-2 py-1">
                <span className="text-(--lg-ink-secondary)">{tm("layerFeatures")}</span>
                <input
                  type="checkbox"
                  checked={showFeaturesLayer}
                  onChange={(e) => setShowFeaturesLayer(e.target.checked)}
                  className="h-4 w-4 accent-(--lg-pine)"
                />
              </label>
              <label className="flex cursor-pointer items-center justify-between gap-2 py-1">
                <span className="text-(--lg-ink-secondary)">{tm("layerLabels")}</span>
                <input
                  type="checkbox"
                  checked={showLabelsLayer}
                  onChange={(e) => setShowLabelsLayer(e.target.checked)}
                  disabled={!showParcelsLayer}
                  className="h-4 w-4 accent-(--lg-pine)"
                />
              </label>
              <label className="flex cursor-pointer items-center justify-between gap-2 py-1">
                <span className="text-(--lg-ink-secondary)">{tm("layerSoilSamples")}</span>
                <input
                  type="checkbox"
                  checked={showSoilSamplesLayer}
                  onChange={(e) => setShowSoilSamplesLayer(e.target.checked)}
                  className="h-4 w-4 accent-(--lg-pine)"
                />
              </label>
              <label className="flex cursor-pointer items-center justify-between gap-2 py-1">
                <span className="text-(--lg-ink-secondary)">{tm("layerSensors")}</span>
                <input
                  type="checkbox"
                  checked={showSensorsLayer}
                  onChange={(e) => setShowSensorsLayer(e.target.checked)}
                  className="h-4 w-4 accent-(--lg-pine)"
                />
              </label>
              <label className="flex cursor-pointer items-center justify-between gap-2 py-1">
                <span className="text-(--lg-ink-secondary)">{tm("layerScouting")}</span>
                <input
                  type="checkbox"
                  checked={showScoutingLayer}
                  onChange={(e) => setShowScoutingLayer(e.target.checked)}
                  className="h-4 w-4 accent-(--lg-pine)"
                />
              </label>
            </PopoverContent>
          </Popover>
        </div>
      </div>

      {/* Bottom protected corner lanes */}
      <div
        className={cn(
          "pointer-events-none absolute inset-x-3 bottom-10 z-(--lg-z-map-overlay) flex flex-wrap items-end justify-between gap-2 transition-all duration-150",
          inspectorOpen ? "lg:right-[372px]" : "",
        )}
      >
        <div className="pointer-events-auto flex max-w-[calc(100%-3rem)] flex-col items-start gap-2">
          {activeHintText ? (
            <div className="rounded-[10px] border border-(--lg-border) bg-(--lg-overlay-surface) px-3 py-1.5 text-xs font-medium text-(--lg-ink-primary) shadow-(--lg-overlay-shadow)">
              {activeHintText}
            </div>
          ) : null}
          {!activeHintText && (zoneControls ?? spectralControls)
            ? (zoneControls ?? spectralControls)
            : null}
        </div>

        {/* Bottom-Right Zoom & Fit stack */}
        <div className="pointer-events-auto flex flex-col overflow-hidden rounded-[10px] border border-(--lg-border) bg-(--lg-overlay-surface) shadow-(--lg-overlay-shadow)">
          <button
            type="button"
            aria-label={tm("zoomInLabel")}
            onClick={() => mapRef.current?.zoomIn({ duration: 150 })}
            className="flex h-8 w-8 items-center justify-center border-b border-(--lg-border) text-(--lg-ink-primary) transition-colors hover:bg-(--lg-surface-muted)"
          >
            <Plus className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
          </button>
          <button
            type="button"
            aria-label={tm("zoomOutLabel")}
            onClick={() => mapRef.current?.zoomOut({ duration: 150 })}
            className="flex h-8 w-8 items-center justify-center border-b border-(--lg-border) text-(--lg-ink-primary) transition-colors hover:bg-(--lg-surface-muted)"
          >
            <Minus className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
          </button>
          <button
            type="button"
            aria-label={tm("fitFarmLabel")}
            onClick={handleFitFarm}
            className="flex h-8 w-8 items-center justify-center text-(--lg-pine) transition-colors hover:bg-(--lg-surface-muted)"
          >
            <Maximize2 className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>
      </div>
    </div>
  );
}
