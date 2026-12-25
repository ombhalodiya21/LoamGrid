// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { FlaskConical, Play, Plus } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type DeviceItem,
  type ParcelSummary,
  type SimulateDeviceRequest,
} from "@/lib/api/client";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { Button } from "@/components/ui/button";
import { InlineAlert } from "@/components/ui/inline-alert";

export interface VirtualSimulatorPanelProps {
  parcel: ParcelSummary;
  devices: DeviceItem[];
  canWriteParcels: boolean;
  canWriteOperations: boolean;
  onSimulated: () => void;
  onDevicesChanged: () => void;
}

type ScenarioChoice = SimulateDeviceRequest["scenario"];

const SCENARIO_OPTIONS: readonly ScenarioChoice[] = ["drought", "rain", "irrigation"];

export function VirtualSimulatorPanel({
  parcel,
  devices,
  canWriteParcels,
  canWriteOperations,
  onSimulated,
  onDevicesChanged,
}: VirtualSimulatorPanelProps) {
  const ts = useTranslations("simulator");

  const virtualDevices = React.useMemo(
    () => devices.filter((d) => d.is_virtual && d.status === "active"),
    [devices],
  );

  const [selectedDeviceId, setSelectedDeviceId] = React.useState<string>("");
  const [scenario, setScenario] = React.useState<ScenarioChoice>("drought");
  const [steps, setSteps] = React.useState<number>(24);
  const [clearPrevious, setClearPrevious] = React.useState<boolean>(true);
  const [running, setRunning] = React.useState(false);
  const [creatingNode, setCreatingNode] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  const activeVirtualId =
    virtualDevices.find((d) => d.id === selectedDeviceId)?.id ??
    virtualDevices[0]?.id ??
    "";

  async function handleCreateVirtualNode() {
    setCreatingNode(true);
    setErrorMsg(null);
    try {
      const existingCodes = new Set(devices.map((d) => d.device_code.toUpperCase()));
      let idx = 1;
      let candidateCode = "VSIM-001";
      while (existingCodes.has(candidateCode)) {
        idx += 1;
        candidateCode = `VSIM-${String(idx).padStart(3, "0")}`;
      }
      const lon = parcel.label_point?.longitude ?? parcel.centroid.lon;
      const lat = parcel.label_point?.latitude ?? parcel.centroid.lat;
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/devices", {
        params: { path: { farm_id: parcel.farm_id } },
        body: {
          device_code: candidateCode,
          name: `${parcel.name} Virtual Node`,
          device_type: "virtual_node",
          parcel_id: parcel.id,
          longitude: lon,
          latitude: lat,
          is_virtual: true,
        },
      });
      if (res.data) {
        setSelectedDeviceId(res.data.device.id);
        onDevicesChanged();
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, ts("errorFallback")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, ts("errorFallback")));
    } finally {
      setCreatingNode(false);
    }
  }

  async function handleRunScenario() {
    if (!activeVirtualId) return;
    setRunning(true);
    setErrorMsg(null);
    try {
      const res = await apiClient.POST("/api/v1/devices/{device_id}/simulate", {
        params: { path: { device_id: activeVirtualId } },
        body: {
          scenario,
          steps,
          interval_minutes: 60,
          clear_previous_simulated: clearPrevious,
        },
      });
      if (res.data) {
        onSimulated();
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, ts("errorFallback")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, ts("errorFallback")));
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3.5 text-xs">
      {/* Permanent calm violet-neutral SYNTHETIC banner */}
      <div
        data-testid="virtual-simulator-banner"
        className="flex items-start gap-2.5 rounded-[8px] border border-(--lg-badge-synthetic-border) bg-(--lg-badge-synthetic-bg) p-3 text-(--lg-badge-synthetic-text)"
      >
        <FlaskConical className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <EpistemicBadge badge="SYNTHETIC" />
            <span className="font-display font-semibold">{ts("bannerTitle")}</span>
          </div>
          <p className="leading-relaxed">{ts("bannerBody")}</p>
        </div>
      </div>

      {errorMsg ? (
        <InlineAlert variant="error" className="mt-3">
          {errorMsg}
        </InlineAlert>
      ) : null}

      {virtualDevices.length === 0 ? (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-3">
          <span className="text-(--lg-ink-secondary)">{ts("noVirtualNodesHint")}</span>
          {canWriteParcels ? (
            <Button
              variant="secondary"
              size="sm"
              disabled={creatingNode}
              onClick={() => void handleCreateVirtualNode()}
            >
              <Plus className="h-3.5 w-3.5 text-(--lg-badge-synthetic-text)" strokeWidth={1.75} />
              {creatingNode ? ts("creatingNodeButton") : ts("createVirtualNodeButton")}
            </Button>
          ) : null}
        </div>
      ) : (
        <div className="mt-3 space-y-3">
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            <label className="block space-y-1">
              <span className="text-[11px] font-medium text-(--lg-ink-secondary)">
                {ts("virtualDeviceLabel")}
              </span>
              <select
                value={activeVirtualId}
                onChange={(e) => setSelectedDeviceId(e.target.value)}
                className="h-8 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
              >
                {virtualDevices.map((dev) => (
                  <option key={dev.id} value={dev.id}>
                    {dev.name} ({dev.device_code})
                  </option>
                ))}
              </select>
            </label>

            <label className="block space-y-1">
              <span className="text-[11px] font-medium text-(--lg-ink-secondary)">
                {ts("stepsLabel")}
              </span>
              <select
                value={String(steps)}
                onChange={(e) => setSteps(Number.parseInt(e.target.value, 10))}
                className="tabular-data h-8 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs text-(--lg-ink-primary)"
              >
                <option value="12">12 h</option>
                <option value="24">24 h</option>
                <option value="48">48 h</option>
              </select>
            </label>
          </div>

          <div className="space-y-1.5">
            <div className="text-[11px] font-medium text-(--lg-ink-secondary)">
              {ts("scenarioLabel")}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {SCENARIO_OPTIONS.map((opt) => (
                <button
                  key={opt}
                  type="button"
                  onClick={() => setScenario(opt)}
                  aria-pressed={scenario === opt}
                  className={
                    scenario === opt
                      ? "rounded-[8px] border border-(--lg-badge-synthetic-border) bg-(--lg-badge-synthetic-bg) px-2.5 py-1 text-xs font-semibold text-(--lg-badge-synthetic-text)"
                      : "rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-2.5 py-1 text-xs font-medium text-(--lg-ink-secondary) hover:text-(--lg-ink-primary)"
                  }
                >
                  {ts(`scenarios.${opt}`)}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
            <label className="inline-flex cursor-pointer items-center gap-2 text-[11px] text-(--lg-ink-secondary)">
              <input
                type="checkbox"
                checked={clearPrevious}
                onChange={(e) => setClearPrevious(e.target.checked)}
                className="h-3.5 w-3.5 accent-(--lg-pine)"
              />
              <span>{ts("clearPreviousLabel")}</span>
            </label>

            {canWriteOperations ? (
              <Button
                variant="secondary"
                size="sm"
                disabled={running || !activeVirtualId}
                onClick={() => void handleRunScenario()}
              >
                <Play
                  className="h-3.5 w-3.5 text-(--lg-badge-synthetic-text)"
                  strokeWidth={1.75}
                  aria-hidden="true"
                />
                {running ? ts("runningButton") : ts("runButton")}
              </Button>
            ) : (
              <span className="text-[11px] text-(--lg-ink-muted)">{ts("readOnlyHint")}</span>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
