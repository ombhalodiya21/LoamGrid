// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ChevronUp,
  PanelLeftClose,
  PanelLeftOpen,
} from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type CropPresetSummary,
  type DeviceItem,
  type ErrorEnvelope,
  type FarmFeatureSummary,
  type FarmQuotaStatusResponse,
  type FarmSummary,
  type FieldEventItem,
  type ParcelDetailResponse,
  type ParcelSummary,
  type SatelliteSceneDetailResponse,
  type SatelliteSceneItem,
  type SeasonSummary,
  type SoilSampleItem,
  type SpectralIndexCode,
  type VraRateGeoJsonFeatureCollection,
  type ZoneMapDetailResponse,
} from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";
import { useFarms } from "@/lib/workspace/farm-context";
import { useFarmPermissions } from "@/lib/workspace/permissions";
import { cn } from "@/lib/utils";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { InlineAlert } from "@/components/ui/inline-alert";
import { FarmLivingMapDynamic } from "@/components/map/FarmLivingMapDynamic";
import { MapErrorBoundary } from "@/components/map/MapErrorBoundary";
import type { DrawnGeoJsonGeometry, MapDrawMode } from "@/components/map/FarmLivingMap";
import { SpectralOverlayControls } from "@/components/satellite/SpectralOverlayControls";
import { ZoneOverlayControls } from "@/components/zones/ZoneOverlayControls";
import { ParcelSidebar } from "./ParcelSidebar";
import { ParcelInspectorDrawer } from "./ParcelInspectorDrawer";
import { FarmProviderStatusStrip } from "./FarmProviderStatusStrip";
import { ParcelOnboardingOverlay } from "./ParcelOnboardingOverlay";
import { SaveParcelDialog } from "./SaveParcelDialog";
import { GeoJsonImportDialog } from "./GeoJsonImportDialog";
import { SeasonFormDialog } from "./SeasonFormDialog";
import {
  FeatureGeometryPickerDialog,
  SaveFarmFeatureDialog,
} from "./FarmFeatureDialog";

export interface LivingMapWorkspaceProps {
  farmId?: string;
  initialParcelId?: string;
  defaultSidebarCollapsed?: boolean;
  showDeepLinkMapButton?: boolean;
}

type MobileSheetSnap = "collapsed" | "half" | "expanded";

function isEditableInput(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  const tag = target.tagName.toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return true;
  if (target instanceof HTMLElement && target.isContentEditable) return true;
  return Boolean(target.closest('[contenteditable]:not([contenteditable="false"])'));
}

function hasOpenModal(): boolean {
  if (typeof document === "undefined") return false;
  return document.querySelector('[role="dialog"], [role="alertdialog"]') !== null;
}

const AVAILABLE_SEASON_YEARS = [2024, 2025, 2026];

interface WorkspaceSnapshot {
  status: DataPanelStatus;
  accessDenied: boolean;
  errorMsg: string | null;
  requestId: string | null;
  resolvedFarmId: string;
  farm: FarmSummary | null;
  quotas: FarmQuotaStatusResponse | null;
  parcels: ParcelSummary[];
  features: FarmFeatureSummary[];
  cropPresets: CropPresetSummary[];
  initialDetail: ParcelDetailResponse | null;
}

async function fetchWorkspaceSnapshot(
  explicitFarmId: string | undefined,
  initialParcelId: string | undefined,
  targetYear: number,
  loadFallback: string,
): Promise<WorkspaceSnapshot> {
  try {
    let targetFarmId = explicitFarmId ?? "";
    let initialDetail: ParcelDetailResponse | null = null;

    if (!targetFarmId && initialParcelId) {
      const parcelRes = await apiClient.GET("/api/v1/parcels/{parcel_id}", {
        params: {
          path: { parcel_id: initialParcelId },
          query: { season_year: targetYear },
        },
      });
      if (parcelRes.data) {
        targetFarmId = parcelRes.data.parcel.farm_id;
        initialDetail = parcelRes.data;
      } else {
        const st = parcelRes.response.status;
        if (st === 403 || st === 404) {
          return {
            status: "ready",
            accessDenied: true,
            errorMsg: null,
            requestId: null,
            resolvedFarmId: "",
            farm: null,
            quotas: null,
            parcels: [],
            features: [],
            cropPresets: [],
            initialDetail: null,
          };
        }
        const errObj = parcelRes.error as Partial<ErrorEnvelope> | undefined;
        return {
          status: st === 503 ? "provider_unavailable" : "error",
          accessDenied: false,
          errorMsg: extractErrorMessage(parcelRes.error, loadFallback),
          requestId: errObj?.error?.request_id ?? null,
          resolvedFarmId: "",
          farm: null,
          quotas: null,
          parcels: [],
          features: [],
          cropPresets: [],
          initialDetail: null,
        };
      }
    }

    if (!targetFarmId) {
      return {
        status: "ready",
        accessDenied: true,
        errorMsg: null,
        requestId: null,
        resolvedFarmId: "",
        farm: null,
        quotas: null,
        parcels: [],
        features: [],
        cropPresets: [],
        initialDetail: null,
      };
    }

    const [farmRes, quotaRes, parcelsRes, featuresRes, presetsRes] = await Promise.all([
      apiClient.GET("/api/v1/farms/{farm_id}", {
        params: { path: { farm_id: targetFarmId } },
      }),
      apiClient.GET("/api/v1/farms/{farm_id}/quotas", {
        params: { path: { farm_id: targetFarmId } },
      }),
      apiClient.GET("/api/v1/farms/{farm_id}/parcels", {
        params: {
          path: { farm_id: targetFarmId },
          query: { limit: 100, offset: 0, season_year: targetYear },
        },
      }),
      apiClient.GET("/api/v1/farms/{farm_id}/features", {
        params: {
          path: { farm_id: targetFarmId },
          query: { limit: 100, offset: 0 },
        },
      }),
      apiClient.GET("/api/v1/crop-presets"),
    ]);

    if (farmRes.data && quotaRes.data && parcelsRes.data && featuresRes.data) {
      return {
        status: "ready",
        accessDenied: false,
        errorMsg: null,
        requestId: null,
        resolvedFarmId: targetFarmId,
        farm: farmRes.data,
        quotas: quotaRes.data,
        parcels: parcelsRes.data.items,
        features: featuresRes.data.items,
        cropPresets: presetsRes.data?.items ?? [],
        initialDetail,
      };
    }

    const httpStatus =
      farmRes.response.status ||
      quotaRes.response.status ||
      parcelsRes.response.status ||
      featuresRes.response.status;
    if (httpStatus === 403 || httpStatus === 404) {
      return {
        status: "ready",
        accessDenied: true,
        errorMsg: null,
        requestId: null,
        resolvedFarmId: targetFarmId,
        farm: null,
        quotas: null,
        parcels: [],
        features: [],
        cropPresets: [],
        initialDetail: null,
      };
    }

    const errPayload =
      farmRes.error ?? quotaRes.error ?? parcelsRes.error ?? featuresRes.error;
    const errObj = errPayload as Partial<ErrorEnvelope> | undefined;
    return {
      status: httpStatus === 503 ? "provider_unavailable" : "error",
      accessDenied: false,
      errorMsg: extractErrorMessage(errPayload, loadFallback),
      requestId: errObj?.error?.request_id ?? null,
      resolvedFarmId: targetFarmId,
      farm: null,
      quotas: null,
      parcels: [],
      features: [],
      cropPresets: [],
      initialDetail: null,
    };
  } catch (err) {
    return {
      status: "provider_unavailable",
      accessDenied: false,
      errorMsg: extractErrorMessage(err, loadFallback),
      requestId: null,
      resolvedFarmId: explicitFarmId ?? "",
      farm: null,
      quotas: null,
      parcels: [],
      features: [],
      cropPresets: [],
      initialDetail: null,
    };
  }
}

export function LivingMapWorkspace(props: LivingMapWorkspaceProps) {
  return (
    <LivingMapWorkspaceInner
      key={`${props.farmId ?? ""}:${props.initialParcelId ?? ""}`}
      {...props}
    />
  );
}

function LivingMapWorkspaceInner({
  farmId: explicitFarmId,
  initialParcelId,
  defaultSidebarCollapsed = false,
  showDeepLinkMapButton = true,
}: LivingMapWorkspaceProps) {
  const tf = useTranslations("farms");
  const tp = useTranslations("parcels");
  const tfeat = useTranslations("features");
  const ts = useTranslations("seasons");
  const tm = useTranslations("map");
  const tc = useTranslations("common");
  const { user } = useAuth();
  const { selectFarm } = useFarms();

  const preferredUnits = user?.preferred_units === "imperial" ? "imperial" : "metric";
  const currentYear = 2026;

  const [resolvedFarmId, setResolvedFarmId] = React.useState<string>(explicitFarmId ?? "");
  const [seasonYear, setSeasonYear] = React.useState<number>(currentYear);
  const [loadStatus, setLoadStatus] = React.useState<DataPanelStatus>("loading");
  const [accessDenied, setAccessDenied] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [requestId, setRequestId] = React.useState<string | null>(null);
  const [actionError, setActionError] = React.useState<string | null>(null);

  const [farm, setFarm] = React.useState<FarmSummary | null>(null);
  const [quotas, setQuotas] = React.useState<FarmQuotaStatusResponse | null>(null);
  const [parcels, setParcels] = React.useState<ParcelSummary[]>([]);
  const [features, setFeatures] = React.useState<FarmFeatureSummary[]>([]);
  const [devices, setDevices] = React.useState<DeviceItem[]>([]);
  const [cropPresets, setCropPresets] = React.useState<CropPresetSummary[]>([]);

  const [selectedParcelId, setSelectedParcelId] = React.useState<string | null>(
    initialParcelId ?? null,
  );
  const [selectedFeatureId, setSelectedFeatureId] = React.useState<string | null>(null);
  const [selectedParcelDetail, setSelectedParcelDetail] =
    React.useState<ParcelDetailResponse | null>(null);
  const [soilSamplesState, setSoilSamplesState] = React.useState<{
    parcelId: string;
    items: SoilSampleItem[];
  } | null>(null);
  const [scoutingEventsState, setScoutingEventsState] = React.useState<{
    parcelId: string;
    items: FieldEventItem[];
  } | null>(null);
  const [satelliteScenesState, setSatelliteScenesState] = React.useState<{
    parcelId: string;
    items: SatelliteSceneItem[];
  } | null>(null);
  const [selectedSceneId, setSelectedSceneId] = React.useState<string | null>(null);
  const [selectedSceneDetail, setSelectedSceneDetail] =
    React.useState<SatelliteSceneDetailResponse | null>(null);
  const [activeSpectralIndex, setActiveSpectralIndex] =
    React.useState<SpectralIndexCode>("ndvi");
  const [spectralOverlayVisible, setSpectralOverlayVisible] = React.useState(true);
  const [spectralOpacity, setSpectralOpacity] = React.useState(0.85);
  const [selectedZoneMapId, setSelectedZoneMapId] = React.useState<string | null>(null);
  const [activeZoneDetail, setActiveZoneDetail] =
    React.useState<ZoneMapDetailResponse | null>(null);
  const [zoneOverlayVisible, setZoneOverlayVisible] = React.useState(false);
  const [zoneOpacity, setZoneOpacity] = React.useState(0.58);
  const [highlightedZoneId, setHighlightedZoneId] = React.useState<string | null>(null);
  const [vraPreviewFeatureCollection, setVraPreviewFeatureCollection] =
    React.useState<VraRateGeoJsonFeatureCollection | null>(null);
  const [focusRequestKey, setFocusRequestKey] = React.useState(0);

  const [sidebarCollapsed, setSidebarCollapsed] = React.useState(defaultSidebarCollapsed);
  const [mobileSnap, setMobileSnap] = React.useState<MobileSheetSnap>(
    initialParcelId && !defaultSidebarCollapsed ? "half" : "collapsed",
  );
  const [searchQuery, setSearchQuery] = React.useState("");
  const searchInputRef = React.useRef<HTMLInputElement | null>(null);
  const retriedSceneUrlRef = React.useRef<string | null>(null);

  // Draw & Dialog state
  const [drawMode, setDrawMode] = React.useState<MapDrawMode>("idle");
  const [editingParcelId, setEditingParcelId] = React.useState<string | null>(null);
  const [pendingParcelGeom, setPendingParcelGeom] = React.useState<DrawnGeoJsonGeometry | null>(
    null,
  );
  const [saveParcelOpen, setSaveParcelOpen] = React.useState(false);
  const [importDialogOpen, setImportDialogOpen] = React.useState(false);
  const [featurePickerOpen, setFeaturePickerOpen] = React.useState(false);
  const [pendingFeatureGeom, setPendingFeatureGeom] = React.useState<DrawnGeoJsonGeometry | null>(
    null,
  );
  const [saveFeatureOpen, setSaveFeatureOpen] = React.useState(false);

  const [seasonDialogOpen, setSeasonDialogOpen] = React.useState(false);
  const [editingSeason, setEditingSeason] = React.useState<SeasonSummary | null>(null);
  const [mapResetKey, setMapResetKey] = React.useState(0);

  const [archivingParcel, setArchivingParcel] = React.useState<ParcelSummary | null>(null);
  const [archivingFeature, setArchivingFeature] = React.useState<FarmFeatureSummary | null>(null);
  const [archivingSeason, setArchivingSeason] = React.useState<SeasonSummary | null>(null);
  const [archiveBusy, setArchiveBusy] = React.useState(false);

  const permissions = useFarmPermissions(farm?.my_role ?? null);
  const loadFallback = tf("detail.loadErrorFallback");

  const applySnapshot = React.useCallback(
    (snapshot: WorkspaceSnapshot) => {
      setLoadStatus(snapshot.status);
      setAccessDenied(snapshot.accessDenied);
      setErrorMsg(snapshot.errorMsg);
      setRequestId(snapshot.requestId);
      setResolvedFarmId(snapshot.resolvedFarmId);
      if (snapshot.farm) {
        setFarm(snapshot.farm);
        setQuotas(snapshot.quotas);
        setParcels(snapshot.parcels);
        setFeatures(snapshot.features);
        setCropPresets(snapshot.cropPresets);
        if (snapshot.initialDetail) {
          setSelectedParcelDetail(snapshot.initialDetail);
          setFocusRequestKey((k) => k + 1);
        }
        selectFarm(snapshot.farm.id);
      }
    },
    [selectFarm],
  );

  const retryLoad = React.useCallback(() => {
    setLoadStatus("loading");
    setErrorMsg(null);
    setAccessDenied(false);
    void fetchWorkspaceSnapshot(explicitFarmId, initialParcelId, seasonYear, loadFallback).then(
      applySnapshot,
    );
  }, [explicitFarmId, initialParcelId, seasonYear, loadFallback, applySnapshot]);

  React.useEffect(() => {
    let cancelled = false;
    void fetchWorkspaceSnapshot(explicitFarmId, initialParcelId, seasonYear, loadFallback).then(
      (snapshot) => {
        if (!cancelled) {
          applySnapshot(snapshot);
        }
      },
    );
    return () => {
      cancelled = true;
    };
  }, [explicitFarmId, initialParcelId, seasonYear, loadFallback, applySnapshot]);

  const refreshParcelsAndQuotas = React.useCallback(
    async (targetYear: number = seasonYear) => {
      if (!resolvedFarmId) return;
      const [parcelsRes, featuresRes, quotaRes] = await Promise.all([
        apiClient.GET("/api/v1/farms/{farm_id}/parcels", {
          params: {
            path: { farm_id: resolvedFarmId },
            query: { limit: 100, offset: 0, season_year: targetYear },
          },
        }),
        apiClient.GET("/api/v1/farms/{farm_id}/features", {
          params: {
            path: { farm_id: resolvedFarmId },
            query: { limit: 100, offset: 0 },
          },
        }),
        apiClient.GET("/api/v1/farms/{farm_id}/quotas", {
          params: { path: { farm_id: resolvedFarmId } },
        }),
      ]);
      if (parcelsRes.data) setParcels(parcelsRes.data.items);
      if (featuresRes.data) setFeatures(featuresRes.data.items);
      if (quotaRes.data) setQuotas(quotaRes.data);
    },
    [resolvedFarmId, seasonYear],
  );

  const loadParcelDetail = React.useCallback(
    async (parcelId: string, targetYear: number = seasonYear) => {
      const res = await apiClient.GET("/api/v1/parcels/{parcel_id}", {
        params: { path: { parcel_id: parcelId }, query: { season_year: targetYear } },
      });
      if (res.data) {
        setSelectedParcelDetail(res.data);
      }
    },
    [seasonYear],
  );

  const loadDevices = React.useCallback(async (farmIdToLoad: string) => {
    if (!farmIdToLoad) return;
    try {
      const res = await apiClient.GET("/api/v1/farms/{farm_id}/devices", {
        params: { path: { farm_id: farmIdToLoad }, query: { limit: 100, offset: 0 } },
      });
      if (res.data?.items) {
        setDevices(res.data.items);
      }
    } catch {
      // Non-blocking background sensor pin sync.
    }
  }, []);

  React.useEffect(() => {
    if (!resolvedFarmId) return;
    let cancelled = false;
    void apiClient
      .GET("/api/v1/farms/{farm_id}/devices", {
        params: { path: { farm_id: resolvedFarmId }, query: { limit: 100, offset: 0 } },
      })
      .then((res) => {
        if (!cancelled && res.data?.items) {
          setDevices(res.data.items);
        }
      })
      .catch(() => null);
    return () => {
      cancelled = true;
    };
  }, [resolvedFarmId]);

  const loadSoilSamples = React.useCallback(async (parcelId: string) => {
    try {
      const res = await apiClient.GET("/api/v1/parcels/{parcel_id}/soil/samples", {
        params: { path: { parcel_id: parcelId }, query: { limit: 100, offset: 0 } },
      });
      if (res.data?.data?.items) {
        setSoilSamplesState({ parcelId, items: res.data.data.items });
      }
    } catch {
      // Non-blocking background soil sample pin sync.
    }
  }, []);

  const loadScoutingEvents = React.useCallback(async (parcelId: string) => {
    try {
      const res = await apiClient.GET("/api/v1/parcels/{parcel_id}/field-events", {
        params: { path: { parcel_id: parcelId }, query: { limit: 100, offset: 0 } },
      });
      if (res.data?.data?.items) {
        setScoutingEventsState({ parcelId, items: res.data.data.items });
      }
    } catch {
      // Non-blocking background scouting pin sync.
    }
  }, []);

  React.useEffect(() => {
    if (!selectedParcelId) return;
    let cancelled = false;
    void apiClient
      .GET("/api/v1/parcels/{parcel_id}", {
        params: { path: { parcel_id: selectedParcelId }, query: { season_year: seasonYear } },
      })
      .then((res) => {
        if (!cancelled && res.data) {
          setSelectedParcelDetail(res.data);
        }
      })
      .catch(() => null);
    void apiClient
      .GET("/api/v1/parcels/{parcel_id}/soil/samples", {
        params: { path: { parcel_id: selectedParcelId }, query: { limit: 100, offset: 0 } },
      })
      .then((res) => {
        if (!cancelled && res.data?.data?.items) {
          setSoilSamplesState({
            parcelId: selectedParcelId,
            items: res.data.data.items,
          });
        }
      })
      .catch(() => null);
    void apiClient
      .GET("/api/v1/parcels/{parcel_id}/field-events", {
        params: { path: { parcel_id: selectedParcelId }, query: { limit: 100, offset: 0 } },
      })
      .then((res) => {
        if (!cancelled && res.data?.data?.items) {
          setScoutingEventsState({
            parcelId: selectedParcelId,
            items: res.data.data.items,
          });
        }
      })
      .catch(() => null);
    void apiClient
      .GET("/api/v1/parcels/{parcel_id}/satellite/scenes", {
        params: { path: { parcel_id: selectedParcelId }, query: { limit: 30, offset: 0 } },
      })
      .then((res) => {
        if (cancelled) return;
        const items = res.data?.data?.items ?? [];
        setSatelliteScenesState({ parcelId: selectedParcelId, items });
        const defaultScene = items.find((s) => s.status === "ready") ?? items[0] ?? null;
        setSelectedSceneId(defaultScene?.id ?? null);
        setSelectedSceneDetail(null);
      })
      .catch(() => null);
    return () => {
      cancelled = true;
    };
  }, [selectedParcelId, seasonYear]);

  React.useEffect(() => {
    if (!selectedParcelId || !selectedSceneId) {
      return;
    }
    let cancelled = false;
    void apiClient
      .GET("/api/v1/parcels/{parcel_id}/satellite/scenes/{scene_id}", {
        params: { path: { parcel_id: selectedParcelId, scene_id: selectedSceneId } },
      })
      .then((res) => {
        if (!cancelled && res.data) {
          setSelectedSceneDetail(res.data);
        }
      })
      .catch(() => null);
    return () => {
      cancelled = true;
    };
  }, [selectedParcelId, selectedSceneId]);

  const selectedParcelSoilSamples =
    selectedParcelId && soilSamplesState?.parcelId === selectedParcelId
      ? soilSamplesState.items
      : [];

  const selectedParcelScoutingEvents =
    selectedParcelId && scoutingEventsState?.parcelId === selectedParcelId
      ? scoutingEventsState.items
      : [];

  const satelliteScenes = React.useMemo(
    () =>
      selectedParcelId && satelliteScenesState?.parcelId === selectedParcelId
        ? satelliteScenesState.items
        : [],
    [selectedParcelId, satelliteScenesState],
  );

  const handleSatelliteScenesLoaded = React.useCallback(
    (items: SatelliteSceneItem[]) => {
      if (selectedParcelId) {
        setSatelliteScenesState({ parcelId: selectedParcelId, items });
      }
    },
    [selectedParcelId],
  );

  const selectedScene = React.useMemo(
    () =>
      satelliteScenes.find((s) => s.id === selectedSceneId) ?? satelliteScenes[0] ?? null,
    [satelliteScenes, selectedSceneId],
  );

  const selectedSceneIndex = React.useMemo(
    () => (selectedScene ? satelliteScenes.findIndex((s) => s.id === selectedScene.id) : -1),
    [satelliteScenes, selectedScene],
  );
  const canStepOlderPass =
    selectedSceneIndex >= 0 && selectedSceneIndex < satelliteScenes.length - 1;
  const canStepNewerPass = selectedSceneIndex > 0;

  const stepOlderPass = React.useCallback(() => {
    if (canStepOlderPass && satelliteScenes[selectedSceneIndex + 1]) {
      setSelectedSceneId(satelliteScenes[selectedSceneIndex + 1]!.id);
    }
  }, [canStepOlderPass, satelliteScenes, selectedSceneIndex]);

  const stepNewerPass = React.useCallback(() => {
    if (canStepNewerPass && satelliteScenes[selectedSceneIndex - 1]) {
      setSelectedSceneId(satelliteScenes[selectedSceneIndex - 1]!.id);
    }
  }, [canStepNewerPass, satelliteScenes, selectedSceneIndex]);

  const handleRefreshExpiredSpectralOverlay = React.useCallback(() => {
    if (!selectedParcelId || !selectedSceneId) return;
    const retryKey = `${selectedParcelId}:${selectedSceneId}`;
    if (retriedSceneUrlRef.current === retryKey) return;
    retriedSceneUrlRef.current = retryKey;
    void apiClient
      .GET("/api/v1/parcels/{parcel_id}/satellite/scenes/{scene_id}", {
        params: { path: { parcel_id: selectedParcelId, scene_id: selectedSceneId } },
      })
      .then((res) => {
        if (res.data) {
          setSelectedSceneDetail(res.data);
        }
      })
      .catch(() => null);
  }, [selectedParcelId, selectedSceneId]);

  const effectiveSceneDetail =
    selectedScene && selectedSceneDetail?.data.scene.id === selectedScene.id
      ? selectedSceneDetail
      : null;

  const activeSpectralOverlay = React.useMemo(() => {
    if (!selectedParcelId || !selectedScene) return null;
    const delivery =
      effectiveSceneDetail?.data.delivery?.[activeSpectralIndex] ?? null;
    return {
      visible: spectralOverlayVisible,
      opacity: spectralOpacity,
      status: selectedScene.status,
      delivery,
    };
  }, [
    selectedParcelId,
    selectedScene,
    effectiveSceneDetail,
    activeSpectralIndex,
    spectralOverlayVisible,
    spectralOpacity,
  ]);

  const effectiveSelectedDetail =
    selectedParcelId && selectedParcelDetail?.parcel.id === selectedParcelId
      ? selectedParcelDetail
      : null;

  const selectedParcel = React.useMemo(
    () => parcels.find((p) => p.id === selectedParcelId) ?? effectiveSelectedDetail?.parcel ?? null,
    [parcels, selectedParcelId, effectiveSelectedDetail],
  );

  const clearSelectedParcel = React.useCallback(() => {
    setSelectedParcelId(null);
    setSelectedFeatureId(null);
    setSelectedSceneId(null);
    setSelectedSceneDetail(null);
    setSelectedZoneMapId(null);
    setActiveZoneDetail(null);
    setZoneOverlayVisible(false);
    setHighlightedZoneId(null);
    setVraPreviewFeatureCollection(null);
  }, []);

  const handleSelectParcel = React.useCallback((parcelId: string) => {
    setSelectedFeatureId(null);
    setSelectedParcelId(parcelId);
    setSelectedSceneId(null);
    setSelectedSceneDetail(null);
    setSelectedZoneMapId(null);
    setActiveZoneDetail(null);
    setZoneOverlayVisible(false);
    setHighlightedZoneId(null);
    setVraPreviewFeatureCollection(null);
    setFocusRequestKey((k) => k + 1);
    setMobileSnap((prev) => (prev === "collapsed" ? "half" : prev));
  }, []);

  const handleSelectZoneMap = React.useCallback((zoneMapId: string | null) => {
    setSelectedZoneMapId(zoneMapId);
    setHighlightedZoneId(null);
  }, []);

  const handleToggleZoneOverlayVisible = React.useCallback((visible: boolean) => {
    setZoneOverlayVisible(visible);
    if (visible) {
      setSpectralOverlayVisible(false);
    } else {
      setVraPreviewFeatureCollection(null);
    }
  }, []);

  const handlePreviewVraRatesOnMap = React.useCallback(
    (fc: VraRateGeoJsonFeatureCollection | null) => {
      setVraPreviewFeatureCollection(fc);
      if (fc) {
        setZoneOverlayVisible(true);
        setSpectralOverlayVisible(false);
      }
    },
    [],
  );

  const handleActiveZoneDetailLoaded = React.useCallback(
    (detail: ZoneMapDetailResponse | null) => {
      setActiveZoneDetail(detail);
      if (!detail || detail.data.zone_map.status !== "ready") {
        setZoneOverlayVisible(false);
        setHighlightedZoneId(null);
      }
    },
    [],
  );

  const handleSelectFeature = React.useCallback((featureId: string) => {
    setSelectedFeatureId(featureId);
  }, []);

  const handleStartDrawParcel = React.useCallback(() => {
    if (!permissions.canWriteParcels) return;
    setActionError(null);
    setEditingParcelId(null);
    setDrawMode("draw_parcel");
  }, [permissions.canWriteParcels]);

  const handleStartAddFeature = React.useCallback(() => {
    if (!permissions.canWriteParcels) return;
    setActionError(null);
    setFeaturePickerOpen(true);
  }, [permissions.canWriteParcels]);

  const handleCancelDraw = React.useCallback(() => {
    setDrawMode("idle");
    setEditingParcelId(null);
  }, []);

  // Global keyboard shortcuts: D, F, /, [, ], Esc
  React.useEffect(() => {
    let ignoreEscapeBubble = false;

    function onKeyDownCapture(event: KeyboardEvent) {
      if (event.key === "Escape" && hasOpenModal()) {
        ignoreEscapeBubble = true;
      } else if (event.key === "Escape") {
        ignoreEscapeBubble = false;
      }
    }

    function onKeyDown(event: KeyboardEvent) {
      if (event.repeat || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === "Escape" && ignoreEscapeBubble) {
        ignoreEscapeBubble = false;
        return;
      }
      if (event.defaultPrevented || hasOpenModal()) return;
      if (isEditableInput(event.target)) {
        if (event.key === "Escape" && event.target instanceof HTMLElement) {
          event.target.blur();
        }
        return;
      }

      if (event.key === "Escape") {
        if (drawMode !== "idle") {
          event.preventDefault();
          handleCancelDraw();
        } else if (selectedParcelId || selectedFeatureId) {
          event.preventDefault();
          clearSelectedParcel();
        }
        return;
      }

      if (event.key === "/") {
        event.preventDefault();
        setSidebarCollapsed(false);
        setMobileSnap("half");
        window.setTimeout(() => {
          searchInputRef.current?.focus();
        }, 0);
        return;
      }

      if ((event.key === "d" || event.key === "D") && permissions.canWriteParcels) {
        event.preventDefault();
        handleStartDrawParcel();
        return;
      }

      if ((event.key === "f" || event.key === "F") && permissions.canWriteParcels) {
        event.preventDefault();
        handleStartAddFeature();
        return;
      }

      if (event.key === "[" && selectedParcelId && satelliteScenes.length > 0) {
        event.preventDefault();
        stepOlderPass();
        return;
      }

      if (event.key === "]" && selectedParcelId && satelliteScenes.length > 0) {
        event.preventDefault();
        stepNewerPass();
      }
    }

    window.addEventListener("keydown", onKeyDownCapture, true);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDownCapture, true);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [
    drawMode,
    selectedParcelId,
    selectedFeatureId,
    satelliteScenes.length,
    permissions.canWriteParcels,
    clearSelectedParcel,
    handleCancelDraw,
    handleStartDrawParcel,
    handleStartAddFeature,
    stepOlderPass,
    stepNewerPass,
  ]);

  async function handleFinishEditParcel(parcelId: string, geometry: DrawnGeoJsonGeometry) {
    setActionError(null);
    try {
      const res = await apiClient.PATCH("/api/v1/parcels/{parcel_id}", {
        params: { path: { parcel_id: parcelId } },
        body: {
          boundary: {
            type: "Polygon",
            coordinates: geometry.coordinates,
          },
        },
      });
      if (res.data) {
        setDrawMode("idle");
        setEditingParcelId(null);
        await refreshParcelsAndQuotas();
        await loadParcelDetail(parcelId);
        return;
      }
      setActionError(extractErrorMessage(res.error, tp("editBoundaryButton")));
    } catch (err) {
      setActionError(extractErrorMessage(err, tp("editBoundaryButton")));
    }
  }

  async function handleConfirmArchiveParcel() {
    if (!archivingParcel) return;
    setArchiveBusy(true);
    try {
      const res = await apiClient.DELETE("/api/v1/parcels/{parcel_id}", {
        params: { path: { parcel_id: archivingParcel.id } },
      });
      if (res.data) {
        if (selectedParcelId === archivingParcel.id) {
          clearSelectedParcel();
        }
        setArchivingParcel(null);
        await refreshParcelsAndQuotas();
        return;
      }
      setActionError(extractErrorMessage(res.error, tp("archiveParcelButton")));
    } finally {
      setArchiveBusy(false);
    }
  }

  async function handleConfirmArchiveFeature() {
    if (!archivingFeature) return;
    setArchiveBusy(true);
    try {
      const res = await apiClient.DELETE("/api/v1/features/{feature_id}", {
        params: { path: { feature_id: archivingFeature.id } },
      });
      if (res.data) {
        if (selectedFeatureId === archivingFeature.id) {
          setSelectedFeatureId(null);
        }
        setArchivingFeature(null);
        await refreshParcelsAndQuotas();
        return;
      }
      setActionError(extractErrorMessage(res.error, tfeat("archiveButton")));
    } finally {
      setArchiveBusy(false);
    }
  }

  async function handleConfirmArchiveSeason() {
    if (!archivingSeason) return;
    setArchiveBusy(true);
    try {
      const res = await apiClient.DELETE("/api/v1/seasons/{season_id}", {
        params: { path: { season_id: archivingSeason.id } },
      });
      if (res.data) {
        const pid = archivingSeason.parcel_id;
        setArchivingSeason(null);
        await refreshParcelsAndQuotas();
        await loadParcelDetail(pid);
        return;
      }
      setActionError(extractErrorMessage(res.error, "Archive season"));
    } finally {
      setArchiveBusy(false);
    }
  }

  if (accessDenied) {
    return (
      <div className="mx-auto max-w-2xl space-y-4 px-4 py-8 sm:px-6">
        <InlineAlert
          variant="error"
          title={initialParcelId ? tp("notFoundTitle") : tf("detail.accessDeniedTitle")}
        >
          {initialParcelId ? tp("notFoundBody") : tf("detail.accessDeniedBody")}
        </InlineAlert>
        <Link
          href="/app"
          className="inline-flex h-9 items-center gap-2 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-4 text-sm font-medium text-(--lg-ink-primary) hover:bg-(--lg-surface-muted)"
        >
          <ArrowLeft className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
          {tf("detail.backToDirectory")}
        </Link>
      </div>
    );
  }

  const mobileSheetHeightClass =
    mobileSnap === "half"
      ? "absolute inset-x-0 bottom-0 z-(--lg-z-drawer) h-[50%] rounded-t-[14px] shadow-(--lg-overlay-shadow)"
      : mobileSnap === "expanded"
        ? "absolute inset-x-0 bottom-0 z-(--lg-z-drawer) h-[88%] rounded-t-[14px] shadow-(--lg-overlay-shadow)"
        : "h-12 shrink-0";

  return (
    <DataPanel
      status={loadStatus}
      errorMessage={errorMsg}
      requestId={requestId}
      onRetry={retryLoad}
      loadingSkeletonCount={4}
      className="flex min-h-0 flex-1 flex-col"
    >
      {farm ? (
        <div className="relative flex min-h-0 w-full flex-1 flex-col overflow-hidden bg-(--lg-canvas) lg:flex-row">
          {/* Desktop Left Collapsible Parcel Sidebar (280px, keeps map >= 73% width at 1280/1440) */}
          {!sidebarCollapsed ? (
            <aside className="hidden h-full w-[280px] shrink-0 border-r border-(--lg-border) bg-(--lg-surface) lg:flex lg:flex-col">
              <FarmProviderStatusStrip className="mx-3 mt-3 shrink-0" />
              <ParcelSidebar
                farm={farm}
                parcels={parcels}
                features={features}
                quotas={quotas}
                seasonYear={seasonYear}
                availableYears={AVAILABLE_SEASON_YEARS}
                onChangeSeasonYear={(yr) => setSeasonYear(yr)}
                searchQuery={searchQuery}
                onChangeSearchQuery={setSearchQuery}
                searchInputRef={searchInputRef}
                selectedParcelId={selectedParcelId}
                selectedFeatureId={selectedFeatureId}
                preferredUnits={preferredUnits}
                canWriteParcels={permissions.canWriteParcels}
                onSelectParcel={handleSelectParcel}
                onSelectFeature={handleSelectFeature}
                onRequestArchiveFeature={(feat) => setArchivingFeature(feat)}
              />
            </aside>
          ) : null}

          {/* Center Full-Bleed Map Viewport */}
          <div className="relative min-h-0 min-w-0 flex-1">
            {/* Desktop Sidebar Collapse/Expand Toggle */}
            <button
              type="button"
              onClick={() => setSidebarCollapsed((prev) => !prev)}
              aria-label={tm("toggleSidebarLabel")}
              className="absolute top-1/2 left-0 z-(--lg-z-map-overlay) hidden h-10 w-5 -translate-y-1/2 items-center justify-center rounded-r-[8px] border border-l-0 border-(--lg-border) bg-(--lg-overlay-surface) text-(--lg-ink-secondary) shadow-(--lg-overlay-shadow) hover:text-(--lg-ink-primary) lg:inline-flex"
            >
              {sidebarCollapsed ? (
                <PanelLeftOpen className="h-3.5 w-3.5" strokeWidth={1.75} />
              ) : (
                <PanelLeftClose className="h-3.5 w-3.5" strokeWidth={1.75} />
              )}
            </button>

            {actionError ? (
              <div className="absolute inset-x-4 top-24 z-(--lg-z-popover) flex justify-center sm:top-16">
                <InlineAlert variant="error" className="max-w-lg shadow-(--lg-overlay-shadow)">
                  <div className="flex items-center justify-between gap-3">
                    <span>{actionError}</span>
                    <button
                      type="button"
                      onClick={() => setActionError(null)}
                      className="text-xs font-semibold underline"
                    >
                      {tc("close")}
                    </button>
                  </div>
                </InlineAlert>
              </div>
            ) : null}

            <MapErrorBoundary
              resetKey={`${farm.id}-${mapResetKey}`}
              onReset={() => setMapResetKey((k) => k + 1)}
            >
              <FarmLivingMapDynamic
                key={`${farm.id}-${mapResetKey}`}
                farm={farm}
                parcels={parcels}
                features={features}
                soilSamples={selectedParcelSoilSamples}
                devices={devices}
                scoutingEvents={selectedParcelScoutingEvents}
                spectralOverlay={activeSpectralOverlay}
                spectralControls={
                  selectedParcel && satelliteScenes.length > 0 && drawMode === "idle" ? (
                    <SpectralOverlayControls
                      activeIndex={activeSpectralIndex}
                      onChangeIndex={setActiveSpectralIndex}
                      visible={spectralOverlayVisible}
                      onToggleVisible={() => {
                        const next = !spectralOverlayVisible;
                        setSpectralOverlayVisible(next);
                        if (next) setZoneOverlayVisible(false);
                      }}
                      opacity={spectralOpacity}
                      onChangeOpacity={setSpectralOpacity}
                      selectedDateLabel={
                        selectedScene ? selectedScene.acquired_at.slice(0, 10) : null
                      }
                      selectedIsUnavailable={
                        selectedScene ? selectedScene.status !== "ready" : false
                      }
                      canStepOlder={canStepOlderPass}
                      canStepNewer={canStepNewerPass}
                      onStepOlder={stepOlderPass}
                      onStepNewer={stepNewerPass}
                    />
                  ) : null
                }
                managementZonesOverlay={
                  selectedParcel &&
                  (vraPreviewFeatureCollection ||
                    (activeZoneDetail &&
                      activeZoneDetail.data.zone_map.parcel_id === selectedParcel.id &&
                      activeZoneDetail.data.zone_map.status === "ready"))
                    ? {
                        visible: Boolean(vraPreviewFeatureCollection) || zoneOverlayVisible,
                        opacity: zoneOpacity,
                        featureCollection:
                          vraPreviewFeatureCollection ??
                          activeZoneDetail!.data.feature_collection,
                        highlightedZoneId,
                      }
                    : null
                }
                zoneControls={
                  selectedParcel &&
                  activeZoneDetail &&
                  activeZoneDetail.data.zone_map.parcel_id === selectedParcel.id &&
                  activeZoneDetail.data.zone_map.status === "ready" &&
                  zoneOverlayVisible &&
                  drawMode === "idle" ? (
                    <ZoneOverlayControls
                      zoneMap={activeZoneDetail.data.zone_map}
                      zones={activeZoneDetail.data.zones}
                      visible={zoneOverlayVisible}
                      onToggleVisible={() =>
                        handleToggleZoneOverlayVisible(!zoneOverlayVisible)
                      }
                      opacity={zoneOpacity}
                      onChangeOpacity={setZoneOpacity}
                      highlightedZoneId={highlightedZoneId}
                      onHoverZone={setHighlightedZoneId}
                      onSelectZone={(zid) =>
                        setHighlightedZoneId((prev) => (prev === zid ? null : zid))
                      }
                    />
                  ) : null
                }
                selectedParcelId={selectedParcelId}
                selectedFeatureId={selectedFeatureId}
                drawMode={drawMode}
                editingParcelId={editingParcelId}
                canWriteParcels={permissions.canWriteParcels}
                preferredUnits={preferredUnits}
                inspectorOpen={Boolean(selectedParcel)}
                onSelectParcel={handleSelectParcel}
                onSelectFeature={handleSelectFeature}
                onSelectZone={(zid) =>
                  setHighlightedZoneId((prev) => (prev === zid ? null : zid))
                }
                onHoverZone={setHighlightedZoneId}
                onStartDrawParcel={handleStartDrawParcel}
                onStartAddFeature={handleStartAddFeature}
                onOpenImport={() => setImportDialogOpen(true)}
                onFinishDrawPolygon={(geom) => {
                  setDrawMode("idle");
                  setPendingParcelGeom(geom);
                  setSaveParcelOpen(true);
                }}
                onFinishEditParcel={(pid, geom) => void handleFinishEditParcel(pid, geom)}
                onFinishDrawFeature={(geom) => {
                  setDrawMode("idle");
                  setPendingFeatureGeom(geom);
                  setSaveFeatureOpen(true);
                }}
                onCancelDraw={handleCancelDraw}
                onSpectralOverlayError={handleRefreshExpiredSpectralOverlay}
                focusParcelRequestKey={focusRequestKey}
              />
            </MapErrorBoundary>

            {parcels.length === 0 &&
            permissions.canWriteParcels &&
            drawMode === "idle" &&
            !saveParcelOpen ? (
              <ParcelOnboardingOverlay
                onStartDraw={handleStartDrawParcel}
                onOpenImport={() => setImportDialogOpen(true)}
              />
            ) : null}

            {/* Desktop Right Contextual Parcel Inspector Drawer (360px) */}
            {selectedParcel ? (
              <aside className="absolute inset-y-0 right-0 z-(--lg-z-drawer) hidden w-[360px] border-l border-(--lg-border) bg-(--lg-surface) shadow-(--lg-overlay-shadow) lg:flex lg:flex-col">
                <ParcelInspectorDrawer
                  parcel={selectedParcel}
                  detail={effectiveSelectedDetail}
                  cropPresets={cropPresets}
                  seasonYear={seasonYear}
                  preferredUnits={preferredUnits}
                  canWriteParcels={permissions.canWriteParcels}
                  canWriteOperations={permissions.canWriteOperations}
                  canTriggerAnalysis={permissions.canTriggerAnalysis}
                  userRole={farm.my_role}
                  onSoilSamplesChanged={() => {
                    if (selectedParcel) {
                      void loadSoilSamples(selectedParcel.id);
                    }
                  }}
                  onDevicesChanged={() => {
                    if (resolvedFarmId) {
                      void loadDevices(resolvedFarmId);
                    }
                  }}
                  onFieldEventsChanged={() => {
                    if (selectedParcel) {
                      void loadScoutingEvents(selectedParcel.id);
                    }
                  }}
                  selectedSceneId={selectedScene?.id ?? null}
                  activeSpectralIndex={activeSpectralIndex}
                  selectedSceneDetail={effectiveSceneDetail}
                  onSelectSatelliteScene={setSelectedSceneId}
                  onChangeSpectralIndex={setActiveSpectralIndex}
                  onSatelliteScenesLoaded={handleSatelliteScenesLoaded}
                  selectedZoneMapId={selectedZoneMapId}
                  onSelectZoneMap={handleSelectZoneMap}
                  zoneOverlayVisible={zoneOverlayVisible}
                  onToggleZoneOverlayVisible={handleToggleZoneOverlayVisible}
                  highlightedZoneId={highlightedZoneId}
                  onHoverZone={setHighlightedZoneId}
                  onSelectZone={(zid) => {
                    handleToggleZoneOverlayVisible(true);
                    setHighlightedZoneId((prev) => (prev === zid ? null : zid));
                  }}
                  onActiveZoneDetailLoaded={handleActiveZoneDetailLoaded}
                  vraPreviewFeatureCollection={vraPreviewFeatureCollection}
                  onPreviewVraRatesOnMap={handlePreviewVraRatesOnMap}
                  onClose={clearSelectedParcel}
                  onStartEditBoundary={(pid) => {
                    setEditingParcelId(pid);
                    setDrawMode("edit_parcel");
                  }}
                  onRequestArchiveParcel={(p) => setArchivingParcel(p)}
                  onOpenAddSeason={() => {
                    setEditingSeason(null);
                    setSeasonDialogOpen(true);
                  }}
                  onOpenEditSeason={(season) => {
                    setEditingSeason(season);
                    setSeasonDialogOpen(true);
                  }}
                  onRequestArchiveSeason={(season) => setArchivingSeason(season)}
                  showDeepLinkMapButton={showDeepLinkMapButton}
                />
              </aside>
            ) : null}
          </div>

          {/* Mobile Snap-Height Bottom Sheet (< 1024px): docked below map when collapsed so MapLibre controls remain clear */}
          <div
            className={cn(
              "flex flex-col border-t border-(--lg-border) bg-(--lg-surface) transition-all duration-150 lg:hidden",
              mobileSheetHeightClass,
            )}
          >
            <button
              type="button"
              onClick={() =>
                setMobileSnap((prev) =>
                  prev === "collapsed"
                    ? "half"
                    : prev === "half"
                      ? "expanded"
                      : "collapsed",
                )
              }
              className="flex min-h-12 w-full shrink-0 items-center justify-between border-b border-(--lg-border) px-4 py-2 text-xs font-semibold text-(--lg-ink-primary)"
            >
              <span>
                {selectedParcel ? selectedParcel.name : tp("mobileSheetToggle")}
              </span>
              <ChevronUp
                className={cn(
                  "h-4 w-4 text-(--lg-ink-muted) transition-transform duration-150",
                  mobileSnap === "expanded" ? "rotate-180" : "",
                )}
                strokeWidth={1.75}
              />
            </button>

            {mobileSnap !== "collapsed" ? (
              <div className="min-h-0 flex-1 overflow-y-auto">
                {selectedParcel ? (
                  <ParcelInspectorDrawer
                    parcel={selectedParcel}
                    detail={effectiveSelectedDetail}
                    cropPresets={cropPresets}
                    seasonYear={seasonYear}
                    preferredUnits={preferredUnits}
                    canWriteParcels={permissions.canWriteParcels}
                    canWriteOperations={permissions.canWriteOperations}
                    canTriggerAnalysis={permissions.canTriggerAnalysis}
                    userRole={farm.my_role}
                    onClose={clearSelectedParcel}
                    onStartEditBoundary={(pid) => {
                      setEditingParcelId(pid);
                      setDrawMode("edit_parcel");
                      setMobileSnap("collapsed");
                    }}
                    onRequestArchiveParcel={(p) => setArchivingParcel(p)}
                    onOpenAddSeason={() => {
                      setEditingSeason(null);
                      setSeasonDialogOpen(true);
                    }}
                    onOpenEditSeason={(season) => {
                      setEditingSeason(season);
                      setSeasonDialogOpen(true);
                    }}
                    onRequestArchiveSeason={(season) => setArchivingSeason(season)}
                    onSoilSamplesChanged={() => {
                      if (selectedParcel) {
                        void loadSoilSamples(selectedParcel.id);
                      }
                    }}
                    onDevicesChanged={() => {
                      if (resolvedFarmId) {
                        void loadDevices(resolvedFarmId);
                      }
                    }}
                    onFieldEventsChanged={() => {
                      if (selectedParcel) {
                        void loadScoutingEvents(selectedParcel.id);
                      }
                    }}
                    selectedSceneId={selectedScene?.id ?? null}
                    activeSpectralIndex={activeSpectralIndex}
                    selectedSceneDetail={effectiveSceneDetail}
                    onSelectSatelliteScene={setSelectedSceneId}
                    onChangeSpectralIndex={setActiveSpectralIndex}
                    onSatelliteScenesLoaded={handleSatelliteScenesLoaded}
                    selectedZoneMapId={selectedZoneMapId}
                    onSelectZoneMap={handleSelectZoneMap}
                    zoneOverlayVisible={zoneOverlayVisible}
                    onToggleZoneOverlayVisible={handleToggleZoneOverlayVisible}
                    highlightedZoneId={highlightedZoneId}
                    onHoverZone={setHighlightedZoneId}
                    onSelectZone={(zid) => {
                      handleToggleZoneOverlayVisible(true);
                      setHighlightedZoneId((prev) => (prev === zid ? null : zid));
                    }}
                    onActiveZoneDetailLoaded={handleActiveZoneDetailLoaded}
                    vraPreviewFeatureCollection={vraPreviewFeatureCollection}
                    onPreviewVraRatesOnMap={handlePreviewVraRatesOnMap}
                    showDeepLinkMapButton={showDeepLinkMapButton}
                  />
                ) : (
                  <ParcelSidebar
                    farm={farm}
                    parcels={parcels}
                    features={features}
                    quotas={quotas}
                    seasonYear={seasonYear}
                    availableYears={AVAILABLE_SEASON_YEARS}
                    onChangeSeasonYear={(yr) => setSeasonYear(yr)}
                    searchQuery={searchQuery}
                    onChangeSearchQuery={setSearchQuery}
                    searchInputRef={searchInputRef}
                    selectedParcelId={selectedParcelId}
                    selectedFeatureId={selectedFeatureId}
                    preferredUnits={preferredUnits}
                    canWriteParcels={permissions.canWriteParcels}
                    onSelectParcel={handleSelectParcel}
                    onSelectFeature={handleSelectFeature}
                    onRequestArchiveFeature={(feat) => setArchivingFeature(feat)}
                  />
                )}
              </div>
            ) : null}
          </div>

          {/* Dialogs */}
          <SaveParcelDialog
            open={saveParcelOpen}
            onOpenChange={setSaveParcelOpen}
            farmId={farm.id}
            seasonYear={seasonYear}
            geometry={pendingParcelGeom}
            cropPresets={cropPresets}
            onSaved={(created) => {
              void refreshParcelsAndQuotas().then(() => {
                handleSelectParcel(created.id);
              });
            }}
          />

          <GeoJsonImportDialog
            open={importDialogOpen}
            onOpenChange={setImportDialogOpen}
            farmId={farm.id}
            seasonYear={seasonYear}
            onImported={(createdIds) => {
              void refreshParcelsAndQuotas().then(() => {
                if (createdIds[0]) {
                  handleSelectParcel(createdIds[0]);
                }
              });
            }}
          />

          <FeatureGeometryPickerDialog
            open={featurePickerOpen}
            onOpenChange={setFeaturePickerOpen}
            onChooseGeometryType={(geomType) => {
              if (geomType === "Point") setDrawMode("draw_feature_point");
              else if (geomType === "LineString") setDrawMode("draw_feature_line");
              else setDrawMode("draw_feature_polygon");
            }}
          />

          <SaveFarmFeatureDialog
            open={saveFeatureOpen}
            onOpenChange={setSaveFeatureOpen}
            farmId={farm.id}
            geometry={pendingFeatureGeom}
            onSaved={(created) => {
              void refreshParcelsAndQuotas().then(() => {
                setSelectedFeatureId(created.id);
              });
            }}
          />

          {selectedParcel ? (
            <SeasonFormDialog
              open={seasonDialogOpen}
              onOpenChange={setSeasonDialogOpen}
              parcelId={selectedParcel.id}
              defaultSeasonYear={seasonYear}
              editingSeason={editingSeason}
              cropPresets={cropPresets}
              onSaved={(saved) => {
                void refreshParcelsAndQuotas(saved.season_year).then(() =>
                  loadParcelDetail(selectedParcel.id, seasonYear),
                );
              }}
            />
          ) : null}

          <ConfirmDialog
            open={Boolean(archivingParcel)}
            onOpenChange={(open) => !open && setArchivingParcel(null)}
            title={
              archivingParcel
                ? tp("archiveConfirmTitle", { name: archivingParcel.name })
                : ""
            }
            description={
              archivingParcel
                ? tp("archiveConfirmBody", {
                    name: archivingParcel.name,
                    code: archivingParcel.parcel_code,
                  })
                : undefined
            }
            confirmLabel={tp("archiveConfirmAction")}
            variant="destructive"
            loading={archiveBusy}
            onConfirm={handleConfirmArchiveParcel}
          />

          <ConfirmDialog
            open={Boolean(archivingFeature)}
            onOpenChange={(open) => !open && setArchivingFeature(null)}
            title={
              archivingFeature
                ? tfeat("archiveConfirmTitle", { name: archivingFeature.name })
                : ""
            }
            description={
              archivingFeature
                ? tfeat("archiveConfirmBody", { name: archivingFeature.name })
                : undefined
            }
            confirmLabel={tfeat("archiveButton")}
            variant="destructive"
            loading={archiveBusy}
            onConfirm={handleConfirmArchiveFeature}
          />

          <ConfirmDialog
            open={Boolean(archivingSeason)}
            onOpenChange={(open) => !open && setArchivingSeason(null)}
            title={
              archivingSeason
                ? ts("archiveConfirmTitle", {
                    year: archivingSeason.season_year,
                    crop: archivingSeason.crop_name,
                  })
                : ""
            }
            confirmLabel={ts("archiveConfirmButton")}
            variant="destructive"
            loading={archiveBusy}
            onConfirm={handleConfirmArchiveSeason}
          />
        </div>
      ) : null}
    </DataPanel>
  );
}
