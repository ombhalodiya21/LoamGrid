// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import { clientEnv } from "@/lib/env";

export const MAX_CACHED_TILES = 250;
export const MAX_PREFETCH_TILES = 120;

export interface TileCacheStats {
  tileCount: number;
  maxTiles: number;
}

function lonLatToTileXY(lon: number, lat: number, zoom: number): { x: number; y: number } {
  const n = 2 ** zoom;
  const clampedLat = Math.max(-85.0511, Math.min(85.0511, lat));
  const latRad = (clampedLat * Math.PI) / 180;
  const x = Math.max(0, Math.min(n - 1, Math.floor(((lon + 180) / 360) * n)));
  const y = Math.max(
    0,
    Math.min(
      n - 1,
      Math.floor(
        ((1 - Math.log(Math.tan(latRad) + 1 / Math.cos(latRad)) / Math.PI) / 2) * n,
      ),
    ),
  );
  return { x, y };
}

/**
 * Compute bounded Slippy Map tile URLs for a farm/parcel bounding box across zooms 12-15.
 * Strictly capped at MAX_PREFETCH_TILES (120) so device storage stays lightweight.
 */
export function computeFarmTileUrlsFromBbox(
  bbox: [number, number, number, number],
  options: {
    templateUrl?: string;
    minZoom?: number;
    maxZoom?: number;
    maxTiles?: number;
  } = {},
): string[] {
  const [minLon, minLat, maxLon, maxLat] = bbox;
  const templateUrl = options.templateUrl ?? clientEnv.NEXT_PUBLIC_SATELLITE_TILES_URL;
  const minZoom = options.minZoom ?? 12;
  const maxZoom = options.maxZoom ?? 15;
  const cap = Math.min(options.maxTiles ?? MAX_PREFETCH_TILES, MAX_PREFETCH_TILES);

  const urls: string[] = [];
  const seen = new Set<string>();

  for (let z = minZoom; z <= maxZoom; z += 1) {
    const topLeft = lonLatToTileXY(minLon, maxLat, z);
    const bottomRight = lonLatToTileXY(maxLon, minLat, z);
    const xStart = Math.min(topLeft.x, bottomRight.x);
    const xEnd = Math.max(topLeft.x, bottomRight.x);
    const yStart = Math.min(topLeft.y, bottomRight.y);
    const yEnd = Math.max(topLeft.y, bottomRight.y);

    for (let x = xStart; x <= xEnd; x += 1) {
      for (let y = yStart; y <= yEnd; y += 1) {
        const url = templateUrl
          .replace("{z}", String(z))
          .replace("{x}", String(x))
          .replace("{y}", String(y));
        if (!seen.has(url)) {
          seen.add(url);
          urls.push(url);
          if (urls.length >= cap) {
            return urls;
          }
        }
      }
    }
  }
  return urls;
}

export async function registerLoamGridServiceWorker(): Promise<ServiceWorkerRegistration | null> {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) {
    return null;
  }
  try {
    return await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  } catch {
    return null;
  }
}

async function sendSwMessage(
  payload: Record<string, unknown>,
  timeoutMs = 5000,
): Promise<TileCacheStats | null> {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) {
    return null;
  }
  try {
    const reg =
      (await navigator.serviceWorker.getRegistration("/")) ??
      (await registerLoamGridServiceWorker());
    const target = navigator.serviceWorker.controller ?? reg?.active ?? reg?.waiting ?? reg?.installing;
    if (!target) {
      return null;
    }

    return await new Promise<TileCacheStats | null>((resolve) => {
      const channel = new MessageChannel();
      const timeout = window.setTimeout(() => resolve(null), timeoutMs);
      channel.port1.onmessage = (event) => {
        window.clearTimeout(timeout);
        const msg = event.data as { type?: string; tileCount?: number; maxTiles?: number } | null;
        if (msg && msg.type === "CACHE_STATS") {
          resolve({
            tileCount: Number(msg.tileCount ?? 0),
            maxTiles: Number(msg.maxTiles ?? MAX_CACHED_TILES),
          });
        } else {
          resolve(null);
        }
      };
      target.postMessage(payload, [channel.port2]);
    });
  } catch {
    return null;
  }
}

export async function prefetchFarmTiles(urls: string[]): Promise<TileCacheStats | null> {
  return sendSwMessage(
    {
      type: "PREFETCH_FARM_TILES",
      urls: urls.slice(0, MAX_PREFETCH_TILES),
    },
    30_000,
  );
}

export async function cacheAppRouteShell(path: string): Promise<void> {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) {
    return;
  }
  try {
    const reg =
      (await navigator.serviceWorker.getRegistration("/")) ??
      (await registerLoamGridServiceWorker());
    const target = navigator.serviceWorker.controller ?? reg?.active ?? reg?.waiting ?? reg?.installing;
    target?.postMessage({ type: "CACHE_APP_ROUTE", path });
  } catch {
    // Ignore non-fatal shell warm errors.
  }
}

export async function clearTileCache(): Promise<TileCacheStats | null> {
  return sendSwMessage({ type: "CLEAR_TILE_CACHE" });
}

export async function getTileCacheStats(): Promise<TileCacheStats | null> {
  return sendSwMessage({ type: "GET_CACHE_STATS" });
}
