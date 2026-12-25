// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import {
  apiClient,
  extractErrorMessage,
  type DeviceItem,
  type ErrorEnvelope,
  type ParcelSensorsResponse,
  type SensorReadingItem,
} from "@/lib/api/client";
import { getInMemoryAccessToken } from "@/lib/auth/token-store";
import { clientEnv } from "@/lib/env";

export type TelemetryConnectionState =
  | "connecting"
  | "live"
  | "polling_fallback"
  | "paused";

export const TELEMETRY_POLL_FALLBACK_MS = 10_000;
export const WS_KEEPALIVE_PING_MS = 45_000;
export const WS_RECONNECT_BACKOFF_MS = [5_000, 15_000, 30_000, 60_000] as const;

export function buildWebSocketUrl(apiBaseUrl: string, ticket: string): string {
  const fallbackOrigin =
    typeof window !== "undefined" ? window.location.origin : "http://localhost:8000";
  const parsed = new URL(apiBaseUrl, fallbackOrigin);
  parsed.protocol = parsed.protocol === "https:" ? "wss:" : "ws:";
  const basePath = parsed.pathname.replace(/\/+$/, "");
  parsed.pathname = `${basePath}/api/v1/ws`;
  parsed.search = `?ticket=${encodeURIComponent(ticket)}`;
  parsed.hash = "";
  return parsed.toString();
}

export function mergeSensorReadings(
  existing: SensorReadingItem[],
  incoming: SensorReadingItem[],
): SensorReadingItem[] {
  if (incoming.length === 0) return existing;
  const map = new Map<string, SensorReadingItem>();
  for (const row of existing) {
    map.set(`${row.device_id}:${row.data_kind}:${row.metric_code}:${row.observed_at}`, row);
  }
  for (const row of incoming) {
    map.set(`${row.device_id}:${row.data_kind}:${row.metric_code}:${row.observed_at}`, row);
  }
  return Array.from(map.values()).sort((a, b) => {
    const timeDiff = Date.parse(a.observed_at) - Date.parse(b.observed_at);
    if (timeDiff !== 0) return timeDiff;
    return a.metric_code.localeCompare(b.metric_code);
  });
}

export interface UseTelemetryStreamOptions {
  farmId: string;
  parcelId: string | null;
  enabled?: boolean;
  hours?: number;
  loadErrorFallback?: string;
}

export interface UseTelemetryStreamResult {
  sensors: ParcelSensorsResponse | null;
  devices: DeviceItem[];
  connectionState: TelemetryConnectionState;
  isLoading: boolean;
  error: string | null;
  requestId: string | null;
  reload: () => Promise<void>;
}

interface TelemetryWsReadingFrame {
  type?: string;
  topic?: string;
  farm_id?: string;
  device_id?: string;
  parcel_id?: string | null;
  data_kind?: "observed" | "simulated";
  epistemic_badge?: string;
  reading?: SensorReadingItem | null;
  readings?: SensorReadingItem[];
}

export function useTelemetryStream({
  farmId,
  parcelId,
  enabled = true,
  hours = 72,
  loadErrorFallback = "Unable to load parcel telemetry.",
}: UseTelemetryStreamOptions): UseTelemetryStreamResult {
  const [snapshot, setSnapshot] = React.useState<{
    parcelId: string | null;
    data: ParcelSensorsResponse | null;
    error: string | null;
    requestId: string | null;
  }>({
    parcelId: null,
    data: null,
    error: null,
    requestId: null,
  });
  const [connectionState, setConnectionState] =
    React.useState<TelemetryConnectionState>("connecting");

  const mountedRef = React.useRef(true);
  const activeParcelRef = React.useRef<string | null>(parcelId);
  const seqRef = React.useRef(0);
  const devicesRef = React.useRef<DeviceItem[]>([]);

  React.useEffect(() => {
    mountedRef.current = true;
    activeParcelRef.current = parcelId;
    return () => {
      mountedRef.current = false;
    };
  }, [parcelId]);

  React.useEffect(() => {
    devicesRef.current = snapshot.parcelId === parcelId ? (snapshot.data?.devices ?? []) : [];
  }, [parcelId, snapshot]);

  const fetchSnapshot = React.useCallback(
    async (signal?: AbortSignal) => {
      if (!parcelId) return;
      const seq = ++seqRef.current;
      try {
        const res = await apiClient.GET("/api/v1/parcels/{parcel_id}/sensors", {
          params: {
            path: { parcel_id: parcelId },
            query: { hours },
          },
          signal,
        });
        if (signal?.aborted || !mountedRef.current || activeParcelRef.current !== parcelId) {
          return;
        }
        if (seq < seqRef.current) return;

        if (res.data) {
          setSnapshot({
            parcelId,
            data: res.data,
            error: null,
            requestId: null,
          });
        } else {
          const errEnv = res.error as Partial<ErrorEnvelope> | undefined;
          setSnapshot((prev) => ({
            parcelId,
            data: prev.parcelId === parcelId ? prev.data : null,
            error: extractErrorMessage(res.error, loadErrorFallback),
            requestId: errEnv?.error?.request_id ?? null,
          }));
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (signal?.aborted || !mountedRef.current || activeParcelRef.current !== parcelId) {
          return;
        }
        setSnapshot((prev) => ({
          parcelId,
          data: prev.parcelId === parcelId ? prev.data : null,
          error: extractErrorMessage(err, loadErrorFallback),
          requestId: null,
        }));
      }
    },
    [parcelId, hours, loadErrorFallback],
  );

  const reload = React.useCallback(async () => {
    await fetchSnapshot();
  }, [fetchSnapshot]);

  React.useEffect(() => {
    if (!parcelId || !enabled) return;

    let cancelled = false;
    let ws: WebSocket | null = null;
    let pollTimer: ReturnType<typeof setInterval> | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let fetchController: AbortController | null = null;
    let ticketController: AbortController | null = null;
    let retryAttempt = 0;

    const clearTimers = () => {
      if (pollTimer !== null) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
      if (reconnectTimer !== null) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      if (pingTimer !== null) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
    };

    const closeSocket = () => {
      if (pingTimer !== null) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
      if (ws) {
        ws.onopen = null;
        ws.onmessage = null;
        ws.onerror = null;
        ws.onclose = null;
        try {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "unsubscribe", topic: `farm:${farmId}` }));
          }
          if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
            ws.close(1000, "telemetry_cleanup");
          }
        } catch {
          // Ignore socket close errors on teardown.
        }
        ws = null;
      }
    };

    const startPollingFallback = () => {
      if (cancelled) return;
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        setConnectionState("paused");
        return;
      }
      setConnectionState("polling_fallback");
      if (pollTimer === null) {
        pollTimer = setInterval(() => {
          if (cancelled) return;
          if (typeof document !== "undefined" && document.visibilityState === "hidden") {
            return;
          }
          fetchController?.abort();
          fetchController = new AbortController();
          void fetchSnapshot(fetchController.signal);
        }, TELEMETRY_POLL_FALLBACK_MS);
      }
    };

    const scheduleReconnect = () => {
      if (cancelled || reconnectTimer !== null) return;
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        return;
      }
      const delay =
        WS_RECONNECT_BACKOFF_MS[
          Math.min(retryAttempt, WS_RECONNECT_BACKOFF_MS.length - 1)
        ] ?? 60_000;
      retryAttempt += 1;
      reconnectTimer = setTimeout(() => {
        reconnectTimer = null;
        void connectWs();
      }, delay);
    };

    const applyIncomingReadings = (frame: TelemetryWsReadingFrame) => {
      if (frame.type !== "sensor.reading") return;
      const kind = frame.data_kind;
      if (kind !== "observed" && kind !== "simulated") return;

      const targetMatch =
        frame.parcel_id === parcelId ||
        Boolean(frame.device_id && devicesRef.current.some((d) => d.id === frame.device_id));
      if (!targetMatch) return;

      const incomingList = Array.isArray(frame.readings)
        ? frame.readings
        : frame.reading
          ? [frame.reading]
          : [];
      if (incomingList.length === 0) return;

      const filteredIncoming = incomingList.filter((r) => r.data_kind === kind);
      if (filteredIncoming.length === 0) return;

      setSnapshot((prev) => {
        if (prev.parcelId !== parcelId || !prev.data) return prev;
        const current = prev.data;
        const updatedDevices = (current.devices ?? []).map((dev) => {
          const devReadings = filteredIncoming.filter((r) => r.device_id === dev.id);
          if (devReadings.length === 0) return dev;
          const newest = devReadings[devReadings.length - 1]!.observed_at;
          if (!dev.last_seen_at || Date.parse(newest) > Date.parse(dev.last_seen_at)) {
            return { ...dev, last_seen_at: newest };
          }
          return dev;
        });

        if (kind === "observed") {
          const merged = mergeSensorReadings(
            current.observed_series.data.readings ?? [],
            filteredIncoming,
          );
          return {
            ...prev,
            data: {
              ...current,
              devices: updatedDevices,
              observed_series: {
                ...current.observed_series,
                data: {
                  ...current.observed_series.data,
                  readings: merged,
                },
              },
            },
          };
        }

        if (kind === "simulated") {
          const merged = mergeSensorReadings(
            current.simulated_series.data.readings ?? [],
            filteredIncoming,
          );
          return {
            ...prev,
            data: {
              ...current,
              devices: updatedDevices,
              simulated_series: {
                ...current.simulated_series,
                data: {
                  ...current.simulated_series.data,
                  readings: merged,
                },
              },
            },
          };
        }

        return prev;
      });
    };

    const connectWs = async () => {
      if (cancelled) return;
      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        setConnectionState("paused");
        return;
      }
      if (typeof WebSocket === "undefined" || !getInMemoryAccessToken()) {
        startPollingFallback();
        return;
      }

      closeSocket();
      ticketController?.abort();
      const localTicketController = new AbortController();
      ticketController = localTicketController;
      setConnectionState("connecting");

      try {
        const ticketRes = await apiClient.POST("/api/v1/ws/ticket", {
          signal: localTicketController.signal,
        });
        if (
          cancelled ||
          localTicketController.signal.aborted ||
          (typeof document !== "undefined" && document.visibilityState === "hidden")
        ) {
          return;
        }
        const ticket = ticketRes.data?.ticket;
        if (!ticket) {
          startPollingFallback();
          scheduleReconnect();
          return;
        }

        const socket = new WebSocket(buildWebSocketUrl(clientEnv.NEXT_PUBLIC_API_BASE_URL, ticket));
        ws = socket;

        socket.onopen = () => {
          if (cancelled || ws !== socket) return;
          retryAttempt = 0;
          if (pollTimer !== null) {
            clearInterval(pollTimer);
            pollTimer = null;
          }
          socket.send(JSON.stringify({ type: "subscribe", topic: `farm:${farmId}` }));
        };

        socket.onmessage = (event) => {
          if (cancelled || ws !== socket) return;
          try {
            const parsed = JSON.parse(String(event.data)) as TelemetryWsReadingFrame;
            if (parsed.type === "subscribed") {
              setConnectionState("live");
              if (pingTimer === null) {
                pingTimer = setInterval(() => {
                  if (
                    cancelled ||
                    ws !== socket ||
                    socket.readyState !== WebSocket.OPEN ||
                    (typeof document !== "undefined" && document.visibilityState === "hidden")
                  ) {
                    return;
                  }
                  socket.send(JSON.stringify({ type: "ping" }));
                }, WS_KEEPALIVE_PING_MS);
              }
            } else if (parsed.type === "sensor.reading") {
              applyIncomingReadings(parsed);
            }
          } catch {
            // Ignore malformed WS payloads cleanly.
          }
        };

        socket.onerror = () => {
          if (cancelled || ws !== socket) return;
          closeSocket();
          startPollingFallback();
          scheduleReconnect();
        };

        socket.onclose = () => {
          if (cancelled || ws !== socket) return;
          ws = null;
          if (pingTimer !== null) {
            clearInterval(pingTimer);
            pingTimer = null;
          }
          if (typeof document !== "undefined" && document.visibilityState === "hidden") {
            setConnectionState("paused");
            return;
          }
          startPollingFallback();
          scheduleReconnect();
        };
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        if (
          !cancelled &&
          !localTicketController.signal.aborted &&
          (typeof document === "undefined" || document.visibilityState !== "hidden")
        ) {
          startPollingFallback();
          scheduleReconnect();
        }
      }
    };

    const handleVisibilityChange = () => {
      if (cancelled || typeof document === "undefined") return;
      if (document.visibilityState === "hidden") {
        clearTimers();
        closeSocket();
        fetchController?.abort();
        ticketController?.abort();
        setConnectionState("paused");
      } else {
        retryAttempt = 0;
        fetchController?.abort();
        fetchController = new AbortController();
        void fetchSnapshot(fetchController.signal);
        void connectWs();
      }
    };

    fetchController = new AbortController();
    void fetchSnapshot(fetchController.signal);
    if (typeof document !== "undefined" && document.visibilityState === "hidden") {
      setConnectionState("paused");
    } else {
      void connectWs();
    }

    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", handleVisibilityChange);
    }

    return () => {
      cancelled = true;
      clearTimers();
      closeSocket();
      fetchController?.abort();
      ticketController?.abort();
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", handleVisibilityChange);
      }
    };
  }, [farmId, parcelId, enabled, fetchSnapshot]);

  const isCurrent = parcelId !== null && snapshot.parcelId === parcelId;
  const sensors = isCurrent ? snapshot.data : null;
  const devices = React.useMemo(() => sensors?.devices ?? [], [sensors]);
  const isLoading = parcelId !== null && !isCurrent;
  const error = isCurrent ? snapshot.error : null;
  const requestId = isCurrent ? snapshot.requestId : null;

  return {
    sensors,
    devices,
    connectionState,
    isLoading,
    error,
    requestId,
    reload,
  };
}
