// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { usePathname } from "next/navigation";
import {
  apiClient,
  extractErrorMessage,
  type ErrorEnvelope,
  type FarmSummary,
} from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";

const ACTIVE_FARM_STORAGE_KEY = "loamgrid_active_farm_id";
const FARM_ROUTE_RE = /^\/app\/farms\/([0-9a-f-]{36})(?:\/|$)/i;

export interface FarmContextValue {
  farms: FarmSummary[];
  activeFarm: FarmSummary | null;
  activeFarmId: string | null;
  isLoading: boolean;
  error: string | null;
  requestId: string | null;
  selectFarm: (farmId: string | null) => void;
  refreshFarms: () => Promise<FarmSummary[]>;
}

const FarmContext = React.createContext<FarmContextValue | null>(null);

export function useFarms(): FarmContextValue {
  const ctx = React.useContext(FarmContext);
  if (!ctx) {
    throw new Error("useFarms must be used within a FarmProvider.");
  }
  return ctx;
}

export function useOptionalFarms(): FarmContextValue | null {
  return React.useContext(FarmContext);
}

export function readStoredFarmId(): string | null {
  try {
    if (typeof window === "undefined") return null;
    return window.sessionStorage.getItem(ACTIVE_FARM_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function writeStoredFarmId(farmId: string | null): void {
  try {
    if (typeof window === "undefined") return;
    if (farmId) {
      window.sessionStorage.setItem(ACTIVE_FARM_STORAGE_KEY, farmId);
    } else {
      window.sessionStorage.removeItem(ACTIVE_FARM_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}

interface FarmsSnapshot {
  items: FarmSummary[];
  error: string | null;
  requestId: string | null;
}

async function fetchFarmsSnapshot(): Promise<FarmsSnapshot> {
  try {
    const res = await apiClient.GET("/api/v1/farms", {
      params: { query: { limit: 100, offset: 0 } },
    });
    if (res.data) {
      return { items: res.data.items, error: null, requestId: null };
    }
    const errObj = res.error as Partial<ErrorEnvelope> | undefined;
    return {
      items: [],
      error: extractErrorMessage(res.error, "Unable to load your farms."),
      requestId: errObj?.error?.request_id ?? null,
    };
  } catch (err) {
    return {
      items: [],
      error: extractErrorMessage(err, "Unable to load your farms."),
      requestId: null,
    };
  }
}

export function FarmProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { status, user } = useAuth();
  const currentUserId = user?.id ?? null;

  const [farms, setFarms] = React.useState<FarmSummary[]>([]);
  const [ownerUserId, setOwnerUserId] = React.useState<string | null>(null);
  const [selectedFarmId, setSelectedFarmId] = React.useState<string | null>(() =>
    readStoredFarmId(),
  );
  const [hasLoadedOnce, setHasLoadedOnce] = React.useState(false);
  const [refreshing, setRefreshing] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [requestId, setRequestId] = React.useState<string | null>(null);
  const mountedRef = React.useRef(true);
  const previousUserIdRef = React.useRef<string | null>(null);

  React.useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const routeFarmId = React.useMemo(() => {
    if (!pathname) return null;
    const match = FARM_ROUTE_RE.exec(pathname);
    return match ? match[1] ?? null : null;
  }, [pathname]);

  const selectFarm = React.useCallback((farmId: string | null) => {
    setSelectedFarmId(farmId);
    writeStoredFarmId(farmId);
  }, []);

  const applySnapshot = React.useCallback((snapshot: FarmsSnapshot, forUserId: string | null) => {
    if (!mountedRef.current) return;
    setOwnerUserId((prevOwner) => {
      if (prevOwner !== null && prevOwner !== forUserId) {
        setSelectedFarmId(null);
      }
      return forUserId;
    });
    setFarms(snapshot.items);
    setError(snapshot.error);
    setRequestId(snapshot.requestId);
    setHasLoadedOnce(true);
    setRefreshing(false);
  }, []);

  const refreshFarms = React.useCallback(async (): Promise<FarmSummary[]> => {
    if (mountedRef.current) {
      setRefreshing(true);
      setError(null);
      setRequestId(null);
    }
    const snapshot = await fetchFarmsSnapshot();
    applySnapshot(snapshot, currentUserId);
    return snapshot.items;
  }, [applySnapshot, currentUserId]);

  React.useEffect(() => {
    if (status === "unauthenticated") {
      previousUserIdRef.current = null;
      writeStoredFarmId(null);
      return;
    }

    if (status !== "authenticated" || !currentUserId) {
      return;
    }

    if (previousUserIdRef.current !== null && previousUserIdRef.current !== currentUserId) {
      writeStoredFarmId(null);
    }
    previousUserIdRef.current = currentUserId;

    let cancelled = false;
    void fetchFarmsSnapshot().then((snapshot) => {
      if (!cancelled) {
        applySnapshot(snapshot, currentUserId);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [status, currentUserId, applySnapshot]);

  const isCurrentUserLoaded =
    status === "authenticated" && currentUserId !== null && ownerUserId === currentUserId;

  const effectiveFarms = React.useMemo(
    () => (isCurrentUserLoaded ? farms : []),
    [isCurrentUserLoaded, farms],
  );

  const effectiveSelectedFarmId = isCurrentUserLoaded
    ? selectedFarmId
    : status === "authenticated" && ownerUserId === null
      ? selectedFarmId
      : null;

  const isLoading =
    status === "loading" ||
    (status === "authenticated" && (!hasLoadedOnce || !isCurrentUserLoaded || refreshing));

  const activeFarm = React.useMemo(() => {
    if (effectiveFarms.length === 0) return null;
    if (routeFarmId) {
      const fromRoute = effectiveFarms.find((item) => item.id === routeFarmId);
      if (fromRoute) return fromRoute;
    }
    if (effectiveSelectedFarmId) {
      const fromSelected = effectiveFarms.find((item) => item.id === effectiveSelectedFarmId);
      if (fromSelected) return fromSelected;
    }
    return effectiveFarms[0] ?? null;
  }, [effectiveFarms, routeFarmId, effectiveSelectedFarmId]);

  const activeFarmId = activeFarm?.id ?? null;

  React.useEffect(() => {
    if (routeFarmId && effectiveFarms.some((f) => f.id === routeFarmId)) {
      writeStoredFarmId(routeFarmId);
    }
  }, [routeFarmId, effectiveFarms]);

  const value = React.useMemo<FarmContextValue>(
    () => ({
      farms: effectiveFarms,
      activeFarm,
      activeFarmId,
      isLoading,
      error,
      requestId,
      selectFarm,
      refreshFarms,
    }),
    [effectiveFarms, activeFarm, activeFarmId, isLoading, error, requestId, selectFarm, refreshFarms],
  );

  return <FarmContext.Provider value={value}>{children}</FarmContext.Provider>;
}
