// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import {
  Check,
  Copy,
  Cpu,
  FlaskConical,
  KeyRound,
  Plus,
  Radio,
  Trash2,
  Wifi,
  X,
} from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type DeviceItem,
  type DeviceType,
  type ParcelSummary,
} from "@/lib/api/client";
import { formatCoordinatePair } from "@/lib/map/units";
import { formatUtcTimestamp } from "@/lib/utils";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";
import { MqttSetupDialog } from "./MqttSetupDialog";

export interface DeviceListCardProps {
  parcel: ParcelSummary;
  devices: DeviceItem[];
  canWriteParcels: boolean;
  canWriteOperations: boolean;
  onDevicesChanged: () => void;
  onOpenLogReading: (device: DeviceItem) => void;
}

const PHYSICAL_DEVICE_TYPES: readonly DeviceType[] = [
  "soil_probe",
  "weather_station",
  "rain_gauge",
  "flow_meter",
];

function AddDeviceDialog({
  open,
  onOpenChange,
  parcel,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  parcel: ParcelSummary;
  onCreated: (secretInfo: { code: string; secret: string } | null) => void;
}) {
  const td = useTranslations("devices");
  const tc = useTranslations("common");

  const defaultLon = parcel.label_point?.longitude ?? parcel.centroid.lon;
  const defaultLat = parcel.label_point?.latitude ?? parcel.centroid.lat;

  const [isVirtual, setIsVirtual] = React.useState(false);
  const [deviceCode, setDeviceCode] = React.useState("");
  const [name, setName] = React.useState("");
  const [deviceType, setDeviceType] = React.useState<DeviceType>("soil_probe");
  const [longitude, setLongitude] = React.useState(String(Number(defaultLon.toFixed(5))));
  const [latitude, setLatitude] = React.useState(String(Number(defaultLat.toFixed(5))));
  const [notes, setNotes] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/devices", {
        params: { path: { farm_id: parcel.farm_id } },
        body: {
          device_code: deviceCode.trim(),
          name: name.trim(),
          device_type: isVirtual ? "virtual_node" : deviceType,
          parcel_id: parcel.id,
          longitude: Number.parseFloat(longitude),
          latitude: Number.parseFloat(latitude),
          is_virtual: isVirtual,
          notes: notes.trim() || null,
        },
      });
      if (res.data) {
        const secret = res.data.ingest_secret;
        const createdCode = res.data.device.device_code;
        setDeviceCode("");
        setName("");
        setNotes("");
        onCreated(secret ? { code: createdCode, secret } : null);
        onOpenChange(false);
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, td("errorFallback")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, td("errorFallback")));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <DialogPrimitive.Root open={open} onOpenChange={(next) => !submitting && onOpenChange(next)}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
        <DialogPrimitive.Content
          onEscapeKeyDown={(e) => submitting && e.preventDefault()}
          onPointerDownOutside={(e) => submitting && e.preventDefault()}
          className="fixed top-1/2 left-1/2 z-[55] max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none"
        >
          <div className="flex items-start justify-between gap-3">
            <div>
              <DialogPrimitive.Title className="font-display text-base font-semibold">
                {td("dialogTitle")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Description className="mt-1 text-xs text-(--lg-ink-secondary)">
                {td("dialogSubtitle")}
              </DialogPrimitive.Description>
            </div>
            <DialogPrimitive.Close
              aria-label={tc("close")}
              className="inline-flex h-7 w-7 items-center justify-center rounded-[8px] border border-(--lg-border) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} />
            </DialogPrimitive.Close>
          </div>

          <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-3">
            {errorMsg ? <InlineAlert variant="error">{errorMsg}</InlineAlert> : null}

            <div className="space-y-1.5">
              <div className="text-xs font-medium text-(--lg-ink-primary)">{td("modeLabel")}</div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <button
                  type="button"
                  onClick={() => {
                    setIsVirtual(false);
                    if (deviceType === "virtual_node") setDeviceType("soil_probe");
                  }}
                  aria-pressed={!isVirtual}
                  className={
                    !isVirtual
                      ? "rounded-[8px] border border-(--lg-pine) bg-(--lg-pine-soft) px-3 py-2 text-left text-xs font-semibold text-(--lg-pine)"
                      : "rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-3 py-2 text-left text-xs font-medium text-(--lg-ink-secondary)"
                  }
                >
                  {td("modePhysical")}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setIsVirtual(true);
                    setDeviceType("virtual_node");
                  }}
                  aria-pressed={isVirtual}
                  className={
                    isVirtual
                      ? "rounded-[8px] border border-(--lg-badge-synthetic-border) bg-(--lg-badge-synthetic-bg) px-3 py-2 text-left text-xs font-semibold text-(--lg-badge-synthetic-text)"
                      : "rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-3 py-2 text-left text-xs font-medium text-(--lg-ink-secondary)"
                  }
                >
                  {td("modeVirtual")}
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormField label={td("deviceCodeLabel")} htmlFor="dev-code" required>
                <Input
                  id="dev-code"
                  required
                  value={deviceCode}
                  onChange={(e) => setDeviceCode(e.target.value)}
                  placeholder={isVirtual ? "VSIM-001" : td("deviceCodePlaceholder")}
                  className="tabular-data"
                />
              </FormField>
              <FormField label={td("deviceNameLabel")} htmlFor="dev-name" required>
                <Input
                  id="dev-name"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder={td("deviceNamePlaceholder")}
                />
              </FormField>
            </div>

            {!isVirtual ? (
              <FormField label={td("deviceTypeLabel")} htmlFor="dev-type" required>
                <select
                  id="dev-type"
                  value={deviceType}
                  onChange={(e) => setDeviceType(e.target.value as DeviceType)}
                  className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary)"
                >
                  {PHYSICAL_DEVICE_TYPES.map((dt) => (
                    <option key={dt} value={dt}>
                      {td(`types.${dt}`)}
                    </option>
                  ))}
                </select>
              </FormField>
            ) : null}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormField label={td("longitudeLabel")} htmlFor="dev-lon" required>
                <Input
                  id="dev-lon"
                  type="number"
                  step="any"
                  required
                  value={longitude}
                  onChange={(e) => setLongitude(e.target.value)}
                  className="tabular-data"
                />
              </FormField>
              <FormField label={td("latitudeLabel")} htmlFor="dev-lat" required>
                <Input
                  id="dev-lat"
                  type="number"
                  step="any"
                  required
                  value={latitude}
                  onChange={(e) => setLatitude(e.target.value)}
                  className="tabular-data"
                />
              </FormField>
            </div>

            <FormField label={td("notesLabel")} htmlFor="dev-notes">
              <Input
                id="dev-notes"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </FormField>

            <div className="flex justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => onOpenChange(false)}
                disabled={submitting}
              >
                {tc("cancel")}
              </Button>
              <Button type="submit" variant="primary" size="sm" disabled={submitting}>
                {submitting ? td("submittingButton") : td("submitButton")}
              </Button>
            </div>
          </form>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

export function DeviceListCard({
  parcel,
  devices,
  canWriteParcels,
  canWriteOperations,
  onDevicesChanged,
  onOpenLogReading,
}: DeviceListCardProps) {
  const td = useTranslations("devices");
  const [addOpen, setAddOpen] = React.useState(false);
  const [secretBanner, setSecretBanner] = React.useState<{ code: string; secret: string } | null>(
    null,
  );
  const [copiedSecret, setCopiedSecret] = React.useState(false);
  const [rotatingId, setRotatingId] = React.useState<string | null>(null);
  const [mqttSetupDevice, setMqttSetupDevice] = React.useState<DeviceItem | null>(null);
  const [archivingDevice, setArchivingDevice] = React.useState<DeviceItem | null>(null);
  const [archiveBusy, setArchiveBusy] = React.useState(false);
  const [actionError, setActionError] = React.useState<string | null>(null);

  async function handleCopySecret(secret: string) {
    try {
      await navigator.clipboard.writeText(secret);
      setCopiedSecret(true);
      window.setTimeout(() => setCopiedSecret(false), 2000);
    } catch {
      // Clipboard API may be unavailable in headless test environments.
    }
  }

  async function handleRotateSecret(device: DeviceItem) {
    setRotatingId(device.id);
    setActionError(null);
    try {
      const res = await apiClient.POST("/api/v1/devices/{device_id}/rotate-credential", {
        params: { path: { device_id: device.id } },
      });
      if (res.data) {
        setSecretBanner({ code: res.data.device.device_code, secret: res.data.ingest_secret });
        setCopiedSecret(false);
        onDevicesChanged();
        return;
      }
      setActionError(extractErrorMessage(res.error, td("errorFallback")));
    } catch (err) {
      setActionError(extractErrorMessage(err, td("errorFallback")));
    } finally {
      setRotatingId(null);
    }
  }

  async function handleConfirmArchive() {
    if (!archivingDevice) return;
    setArchiveBusy(true);
    setActionError(null);
    try {
      const res = await apiClient.DELETE("/api/v1/devices/{device_id}", {
        params: { path: { device_id: archivingDevice.id } },
      });
      if (res.data) {
        setArchivingDevice(null);
        onDevicesChanged();
        return;
      }
      setActionError(extractErrorMessage(res.error, td("errorFallback")));
    } finally {
      setArchiveBusy(false);
    }
  }

  return (
    <div className="min-w-0 max-w-full rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-3.5 text-xs">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="font-display text-sm font-semibold text-(--lg-ink-primary)">
            {td("title")}
          </h3>
          <p className="mt-0.5 text-[11px] text-(--lg-ink-secondary)">{td("subtitle")}</p>
        </div>

        {canWriteParcels ? (
          <Button variant="secondary" size="sm" onClick={() => setAddOpen(true)}>
            <Plus className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            {td("addButton")}
          </Button>
        ) : null}
      </div>

      {actionError ? (
        <InlineAlert variant="error" className="mt-3">
          {actionError}
        </InlineAlert>
      ) : null}

      {secretBanner ? (
        <div
          data-testid="device-ingest-secret-banner"
          className="mt-3 rounded-[8px] border border-(--lg-badge-measured-border) bg-(--lg-badge-measured-bg) p-3 text-(--lg-badge-measured-text)"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold">
              {td("secretOnceTitle")} ({secretBanner.code})
            </span>
            <button
              type="button"
              onClick={() => void handleCopySecret(secretBanner.secret)}
              className="inline-flex items-center gap-1 rounded-[6px] border border-(--lg-badge-measured-border) bg-(--lg-surface) px-2 py-0.5 text-[11px] font-medium text-(--lg-ink-primary)"
            >
              {copiedSecret ? (
                <>
                  <Check className="h-3 w-3 text-(--lg-pine)" strokeWidth={1.75} />
                  {td("copiedSecretLabel")}
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3" strokeWidth={1.75} />
                  {td("copySecretButton")}
                </>
              )}
            </button>
          </div>
          <p className="mt-1 text-[11px]">{td("secretOnceBody")}</p>
          <code className="tabular-data mt-1.5 block break-all rounded-[6px] border border-(--lg-badge-measured-border) bg-(--lg-surface) px-2 py-1 text-[11px] text-(--lg-ink-primary)">
            {secretBanner.secret}
          </code>
        </div>
      ) : null}

      {devices.length === 0 ? (
        <div className="mt-3 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-3.5">
          <div className="font-semibold text-(--lg-ink-primary)">{td("emptyTitle")}</div>
          <p className="mt-1 leading-relaxed text-(--lg-ink-secondary)">{td("emptyBody")}</p>
        </div>
      ) : (
        <div className="mt-3 divide-y divide-(--lg-border) rounded-[8px] border border-(--lg-border)">
          {devices.map((device) => (
            <div key={device.id} className="space-y-2 p-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {device.is_virtual ? (
                      <FlaskConical
                        className="h-3.5 w-3.5 shrink-0 text-(--lg-badge-synthetic-text)"
                        strokeWidth={1.75}
                        aria-hidden="true"
                      />
                    ) : (
                      <Radio
                        className="h-3.5 w-3.5 shrink-0 text-(--lg-pine)"
                        strokeWidth={1.75}
                        aria-hidden="true"
                      />
                    )}
                    <span className="font-display font-semibold text-(--lg-ink-primary)">
                      {device.name}
                    </span>
                    <Badge variant="neutral">
                      <span className="tabular-data">{device.device_code}</span>
                    </Badge>
                    {!device.is_virtual && device.mqtt_enabled ? (
                      <Badge variant="pine">{td("mqttActiveBadge")}</Badge>
                    ) : null}
                  </div>

                  <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-(--lg-ink-muted)">
                    <span>{td(`types.${device.device_type}`)}</span>
                    <span>·</span>
                    <span className="tabular-data">
                      {formatCoordinatePair(device.longitude, device.latitude)}
                    </span>
                    <span>·</span>
                    <span>
                      {device.within_parcel_boundary ? td("withinBoundary") : td("withinBuffer")}
                    </span>
                  </div>
                </div>

                <EpistemicBadge badge={device.is_virtual ? "SYNTHETIC" : "MEASURED"} />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <div className="tabular-data text-(--lg-ink-muted)">
                  {td("lastSeenLabel")}:{" "}
                  {device.last_seen_at ? formatUtcTimestamp(device.last_seen_at) : td("neverSeen")}
                  {device.credential_prefix ? (
                    <span className="ml-2 inline-flex items-center gap-1">
                      <Cpu className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                      {device.credential_prefix}...
                    </span>
                  ) : null}
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  {!device.is_virtual && canWriteOperations ? (
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => onOpenLogReading(device)}
                      className="h-7 px-2 text-[11px]"
                    >
                      {td("logReadingButton")}
                    </Button>
                  ) : null}

                  {!device.is_virtual && canWriteParcels ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setMqttSetupDevice(device)}
                      className="h-7 px-2 text-[11px]"
                    >
                      <Wifi className="h-3 w-3 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                      {td("mqttSetupButton")}
                    </Button>
                  ) : null}

                  {!device.is_virtual && canWriteParcels ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={rotatingId === device.id}
                      onClick={() => void handleRotateSecret(device)}
                      className="h-7 px-2 text-[11px]"
                    >
                      <KeyRound className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                      {td("rotateSecretButton")}
                    </Button>
                  ) : null}

                  {canWriteParcels ? (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setArchivingDevice(device)}
                      className="h-7 px-2 text-[11px] text-(--lg-destructive)"
                    >
                      <Trash2 className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                      {td("archiveButton")}
                    </Button>
                  ) : null}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {addOpen ? (
        <AddDeviceDialog
          key={`${parcel.id}:open`}
          open={addOpen}
          onOpenChange={setAddOpen}
          parcel={parcel}
          onCreated={(secretInfo) => {
            if (secretInfo) {
              setSecretBanner(secretInfo);
              setCopiedSecret(false);
            }
            onDevicesChanged();
          }}
        />
      ) : null}

      <MqttSetupDialog
        device={mqttSetupDevice}
        onOpenChange={(open) => !open && setMqttSetupDevice(null)}
        onSaved={onDevicesChanged}
      />

      <ConfirmDialog
        open={Boolean(archivingDevice)}
        onOpenChange={(open) => !open && setArchivingDevice(null)}
        title={
          archivingDevice
            ? td("archiveConfirmTitle", { code: archivingDevice.device_code })
            : ""
        }
        description={
          archivingDevice
            ? td("archiveConfirmBody", {
                name: archivingDevice.name,
                code: archivingDevice.device_code,
              })
            : undefined
        }
        confirmLabel={td("archiveConfirmAction")}
        variant="destructive"
        loading={archiveBusy}
        onConfirm={handleConfirmArchive}
      />
    </div>
  );
}
