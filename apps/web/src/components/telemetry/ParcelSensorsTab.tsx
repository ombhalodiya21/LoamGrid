// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import type { DeviceItem, ParcelSummary } from "@/lib/api/client";
import type { PreferredUnitSystem } from "@/lib/map/units";
import {
  useTelemetryStream,
  type TelemetryConnectionState,
} from "@/lib/telemetry/use-telemetry-stream";
import { cn } from "@/lib/utils";
import { DataPanel } from "@/components/epistemic/DataPanel";
import { Button } from "@/components/ui/button";
import { AddReadingDialog } from "./AddReadingDialog";
import { DeviceListCard } from "./DeviceListCard";
import { MqttIngestLogsPanel } from "./MqttIngestLogsPanel";
import { TelemetryChartCard } from "./TelemetryChartCard";
import { VirtualSimulatorPanel } from "./VirtualSimulatorPanel";

export interface ParcelSensorsTabProps {
  parcel: ParcelSummary;
  preferredUnits: PreferredUnitSystem;
  canWriteParcels: boolean;
  canWriteOperations: boolean;
  onDevicesChanged?: () => void;
}

function ConnectionStatusPill({ state }: { state: TelemetryConnectionState }) {
  const tw = useTranslations("websocket");
  const label =
    state === "live"
      ? tw("liveStream")
      : state === "polling_fallback"
        ? tw("pollingFallback")
        : state === "paused"
          ? tw("paused")
          : tw("connecting");

  const dotClass =
    state === "live" ? "bg-(--lg-meadow)" : "bg-(--lg-ink-muted)";

  return (
    <span
      data-testid="telemetry-connection-pill"
      data-connection-state={state}
      className="inline-flex items-center gap-1.5 rounded-full border border-(--lg-border) bg-(--lg-canvas) px-2.5 py-0.5 text-[11px] font-medium text-(--lg-ink-secondary)"
    >
      <span className={cn("h-2 w-2 rounded-full", dotClass)} aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

export function ParcelSensorsTab({
  parcel,
  preferredUnits,
  canWriteParcels,
  canWriteOperations,
  onDevicesChanged,
}: ParcelSensorsTabProps) {
  const tt = useTranslations("telemetry");
  const {
    sensors,
    devices,
    connectionState,
    isLoading,
    error,
    requestId,
    reload,
  } = useTelemetryStream({
    farmId: parcel.farm_id,
    parcelId: parcel.id,
    loadErrorFallback: tt("loadErrorFallback"),
  });

  const [readingDevice, setReadingDevice] = React.useState<DeviceItem | null>(null);
  const [refreshing, setRefreshing] = React.useState(false);
  const [activeSubTab, setActiveSubTab] = React.useState<"telemetry" | "mqtt_logs">("telemetry");

  async function handleRefresh() {
    setRefreshing(true);
    try {
      await reload();
      onDevicesChanged?.();
    } finally {
      setRefreshing(false);
    }
  }

  const panelStatus = isLoading
    ? "loading"
    : error && !sensors
      ? "error"
      : "ready";

  return (
    <div className="min-w-0 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
              {tt("title")}
            </h3>
            <ConnectionStatusPill state={connectionState} />
          </div>
          <p className="mt-0.5 text-[11px] text-(--lg-ink-secondary)">{tt("subtitle")}</p>
        </div>

        <Button
          variant="secondary"
          size="sm"
          disabled={refreshing}
          onClick={() => void handleRefresh()}
        >
          <RefreshCw
            className={cn("h-3.5 w-3.5 text-(--lg-pine)", refreshing ? "animate-spin" : "")}
            strokeWidth={1.75}
            aria-hidden="true"
          />
          {tt("refreshButton")}
        </Button>
      </div>

      <div
        role="tablist"
        aria-label={tt("title")}
        className="inline-flex max-w-full flex-wrap items-center gap-1 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-1"
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeSubTab === "telemetry"}
          onClick={() => setActiveSubTab("telemetry")}
          className={cn(
            "rounded-[6px] px-2.5 py-1 text-xs font-medium transition-colors duration-150",
            activeSubTab === "telemetry"
              ? "bg-(--lg-surface) text-(--lg-pine) shadow-xs"
              : "text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)",
          )}
        >
          {tt("subTabLiveTelemetry")}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeSubTab === "mqtt_logs"}
          onClick={() => setActiveSubTab("mqtt_logs")}
          className={cn(
            "rounded-[6px] px-2.5 py-1 text-xs font-medium transition-colors duration-150",
            activeSubTab === "mqtt_logs"
              ? "bg-(--lg-surface) text-(--lg-pine) shadow-xs"
              : "text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)",
          )}
        >
          {tt("subTabGatewayLogs")}
        </button>
      </div>

      {activeSubTab === "mqtt_logs" ? (
        <MqttIngestLogsPanel farmId={parcel.farm_id} />
      ) : (
        <DataPanel
          status={panelStatus}
          errorMessage={error}
          requestId={requestId}
          onRetry={() => void reload()}
          loadingSkeletonCount={3}
        >
          {sensors ? (
            <div className="space-y-3">
              <DeviceListCard
                parcel={parcel}
                devices={devices}
                canWriteParcels={canWriteParcels}
                canWriteOperations={canWriteOperations}
                onDevicesChanged={() => {
                  void reload();
                  onDevicesChanged?.();
                }}
                onOpenLogReading={(dev) => setReadingDevice(dev)}
              />

              <VirtualSimulatorPanel
                parcel={parcel}
                devices={devices}
                canWriteParcels={canWriteParcels}
                canWriteOperations={canWriteOperations}
                onSimulated={() => void reload()}
                onDevicesChanged={() => {
                  void reload();
                  onDevicesChanged?.();
                }}
              />

              <TelemetryChartCard
                sensors={sensors}
                preferredUnits={preferredUnits}
              />
            </div>
          ) : null}
        </DataPanel>
      )}

      <AddReadingDialog
        device={readingDevice}
        preferredUnits={preferredUnits}
        onOpenChange={(open) => !open && setReadingDevice(null)}
        onSaved={() => void reload()}
      />
    </div>
  );
}
