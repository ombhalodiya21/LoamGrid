// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.
/* LoamGrid Zero-Dependency Service Worker: static shell + bounded tile cache (<= 250 tiles). */

const SHELL_CACHE = "loamgrid-shell-v1";
const TILE_CACHE = "loamgrid-tiles-v1";
const MAX_CACHED_TILES = 250;
const MAX_PREFETCH_TILES = 120;

const SHELL_PRECACHE_URLS = [
  "/manifest.webmanifest",
  "/favicon.svg",
  "/icons/icon.svg",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/maplibre-gl-worker.mjs",
];

const ALLOWED_TILE_HOSTS = new Set([
  "tiles.openfreemap.org",
  "tiles.maps.eox.at",
]);

function isBypassedSecurityUrl(url) {
  if (
    url.pathname.startsWith("/api/") ||
    url.pathname === "/login" ||
    url.pathname === "/signup" ||
    url.pathname === "/verify-email" ||
    url.pathname === "/forgot-password" ||
    url.pathname === "/reset-password" ||
    url.pathname.startsWith("/invitations")
  ) {
    return true;
  }
  for (const key of url.searchParams.keys()) {
    if (key.toLowerCase().startsWith("x-amz-")) {
      return true;
    }
  }
  if (
    url.port === "8333" ||
    url.hostname.endsWith(".r2.cloudflarestorage.com") ||
    url.hostname.includes(".s3.") ||
    (url.origin !== self.location.origin &&
      (url.pathname.includes("/staging/attachments/") ||
        url.pathname.includes("/attachments/")))
  ) {
    return true;
  }
  return false;
}

function isAllowedTileRequest(url) {
  if (isBypassedSecurityUrl(url)) return false;
  if (ALLOWED_TILE_HOSTS.has(url.hostname)) return true;
  if (
    url.origin === self.location.origin &&
    (url.pathname.startsWith("/tiles/") || url.pathname.endsWith(".pmtiles"))
  ) {
    return true;
  }
  return false;
}

function isStaticShellAsset(url) {
  if (url.origin !== self.location.origin) return false;
  return (
    url.pathname.startsWith("/_next/static/") ||
    url.pathname.startsWith("/icons/") ||
    url.pathname === "/manifest.webmanifest" ||
    url.pathname === "/favicon.svg" ||
    url.pathname === "/maplibre-gl-worker.mjs"
  );
}

async function trimTileCache() {
  const cache = await caches.open(TILE_CACHE);
  const keys = await cache.keys();
  if (keys.length <= MAX_CACHED_TILES) {
    return keys.length;
  }
  const excess = keys.length - MAX_CACHED_TILES;
  for (let i = 0; i < excess; i += 1) {
    await cache.delete(keys[i]);
  }
  return MAX_CACHED_TILES;
}

async function getTileCount() {
  const cache = await caches.open(TILE_CACHE);
  const keys = await cache.keys();
  return keys.length;
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) =>
        Promise.allSettled(
          SHELL_PRECACHE_URLS.map((u) => cache.add(u).catch(() => null)),
        ),
      )
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) =>
        Promise.all(
          names
            .filter((name) => name !== SHELL_CACHE && name !== TILE_CACHE)
            .map((name) => caches.delete(name)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;

  let url;
  try {
    url = new URL(request.url);
  } catch {
    return;
  }

  if (url.protocol !== "http:" && url.protocol !== "https:") return;

  // Never intercept API calls or presigned S3 URLs.
  if (isBypassedSecurityUrl(url)) return;

  // Bounded basemap tile caching for allowlisted hosts.
  if (isAllowedTileRequest(url)) {
    event.respondWith(
      caches.open(TILE_CACHE).then(async (cache) => {
        const cached = await cache.match(request);
        if (cached) return cached;
        const networkResponse = await fetch(request);
        if (networkResponse && (networkResponse.ok || networkResponse.type === "opaque")) {
          await cache.put(request, networkResponse.clone());
          await trimTileCache();
        }
        return networkResponse;
      }),
    );
    return;
  }

  // Static build & PWA assets: stale-while-revalidate.
  if (isStaticShellAsset(url)) {
    event.respondWith(
      caches.open(SHELL_CACHE).then(async (cache) => {
        const cached = await cache.match(request);
        const fetchPromise = fetch(request)
          .then((res) => {
            if (res && res.ok) {
              void cache.put(request, res.clone());
            }
            return res;
          })
          .catch(() => null);
        if (cached) {
          void fetchPromise;
          return cached;
        }
        const net = await fetchPromise;
        return net || new Response("Offline asset unavailable", { status: 503 });
      }),
    );
    return;
  }

  // App shell navigations: network-first with shell fallback for offline scouting route.
  if (
    request.mode === "navigate" &&
    url.origin === self.location.origin &&
    url.pathname.startsWith("/app")
  ) {
    event.respondWith(
      fetch(request)
        .then(async (res) => {
          if (res && res.ok) {
            const cache = await caches.open(SHELL_CACHE);
            void cache.put(request, res.clone());
          }
          return res;
        })
        .catch(async () => {
          const cache = await caches.open(SHELL_CACHE);
          const cached = await cache.match(request);
          if (cached) return cached;
          const appFallback = await cache.match("/app");
          if (appFallback) return appFallback;
          return new Response(
            "LoamGrid is offline. Reconnect once to load this page shell.",
            { status: 503, headers: { "Content-Type": "text/plain; charset=utf-8" } },
          );
        }),
    );
  }
});

self.addEventListener("message", (event) => {
  const data = event.data;
  if (!data || typeof data !== "object") return;

  const reply = (payload) => {
    if (event.ports && event.ports[0]) {
      event.ports[0].postMessage(payload);
    } else if (event.source && "postMessage" in event.source) {
      event.source.postMessage(payload);
    }
  };

  if (data.type === "GET_CACHE_STATS") {
    event.waitUntil(
      getTileCount().then((tileCount) => {
        reply({ type: "CACHE_STATS", tileCount, maxTiles: MAX_CACHED_TILES });
      }),
    );
    return;
  }

  if (data.type === "CLEAR_TILE_CACHE") {
    event.waitUntil(
      caches.delete(TILE_CACHE).then(() => {
        reply({ type: "CACHE_STATS", tileCount: 0, maxTiles: MAX_CACHED_TILES });
      }),
    );
    return;
  }

  if (data.type === "CACHE_APP_ROUTE" && typeof data.path === "string") {
    event.waitUntil(
      (async () => {
        try {
          const parsed = new URL(data.path, self.location.origin);
          if (parsed.origin !== self.location.origin || !parsed.pathname.startsWith("/app")) {
            reply({ type: "ROUTE_CACHED", ok: false });
            return;
          }
          const cache = await caches.open(SHELL_CACHE);
          const res = await fetch(parsed.href, { credentials: "same-origin" });
          if (res && res.ok) {
            await cache.put(parsed.href, res);
          }
          reply({ type: "ROUTE_CACHED", ok: Boolean(res && res.ok) });
        } catch {
          reply({ type: "ROUTE_CACHED", ok: false });
        }
      })(),
    );
    return;
  }

  if (data.type === "PREFETCH_FARM_TILES" && Array.isArray(data.urls)) {
    const rawUrls = data.urls.slice(0, MAX_PREFETCH_TILES);
    event.waitUntil(
      (async () => {
        const cache = await caches.open(TILE_CACHE);
        for (const rawUrl of rawUrls) {
          if (typeof rawUrl !== "string") continue;
          let parsed;
          try {
            parsed = new URL(rawUrl, self.location.origin);
          } catch {
            continue;
          }
          if (!isAllowedTileRequest(parsed)) continue;
          try {
            const existing = await cache.match(parsed.href);
            if (!existing) {
              const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
              const timer = controller ? setTimeout(() => controller.abort(), 5000) : null;
              try {
                const fetchOpts = controller ? { mode: "cors", signal: controller.signal } : { mode: "cors" };
                const res = await fetch(parsed.href, fetchOpts).catch(() =>
                  fetch(parsed.href, controller ? { mode: "no-cors", signal: controller.signal } : { mode: "no-cors" }),
                );
                if (res && (res.ok || res.type === "opaque")) {
                  await cache.put(parsed.href, res);
                }
              } finally {
                if (timer !== null) clearTimeout(timer);
              }
            }
          } catch {
            // Skip transient tile fetch errors without aborting remaining tiles.
          }
        }
        const tileCount = await trimTileCache();
        reply({ type: "CACHE_STATS", tileCount, maxTiles: MAX_CACHED_TILES });
      })(),
    );
  }
});
