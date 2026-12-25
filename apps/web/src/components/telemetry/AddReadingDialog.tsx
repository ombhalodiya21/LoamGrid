// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type DeviceItem,
  type SensorMetricCode,
} from "@/lib/api/client";
import type { PreferredUnitSystem } from "@/lib/map/units";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface AddReadingDialogProps {
  device: DeviceItem | null;
  preferredUnits: PreferredUnitSystem;
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
}

interface MetricUiMeta {
  siUnit: string;
  minSi: number;
  maxSi: number;
  isTemp?: boolean;
  isRain?: boolean;
}

const METRIC_META: Record<SensorMetricCode, MetricUiMeta> = {
  soil_moisture_pct: { siUnit: "%", minSi: 0, maxSi: 100 },
  soil_temp_c: { siUnit: "C", minSi: -20, maxSi: 65, isTemp: true },
  soil_ec_ds_m: { siUnit: "dS/m", minSi: 0, maxSi: 30 },
  rainfall_mm: { siUnit: "mm", minSi: 0, maxSi: 500, isRain: true },
  air_temp_c: { siUnit: "C", minSi: -50, maxSi: 65, isTemp: true },
  air_rh_pct: { siUnit: "%", minSi: 0, maxSi: 100 },
  battery_pct: { siUnit: "%", minSi: 0, maxSi: 100 },
};

const METRIC_OPTIONS: readonly SensorMetricCode[] = [
  "soil_moisture_pct",
  "soil_temp_c",
  "soil_ec_ds_m",
  "rainfall_mm",
  "air_temp_c",
  "air_rh_pct",
  "battery_pct",
];

function currentLocalDateTimeInput(): string {
  const now = new Date();
  const offsetMs = now.getTimezoneOffset() * 60_000;
  return new Date(now.getTime() - offsetMs).toISOString().slice(0, 16);
}

function AddReadingForm({
  device,
  preferredUnits,
  onOpenChange,
  onSaved,
}: {
  device: DeviceItem;
  preferredUnits: PreferredUnitSystem;
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
}) {
  const tt = useTranslations("telemetry");
  const tc = useTranslations("common");

  const [metricCode, setMetricCode] = React.useState<SensorMetricCode>("soil_moisture_pct");
  const [valueInput, setValueInput] = React.useState("");
  const [observedLocal, setObservedLocal] = React.useState<string>(() =>
    currentLocalDateTimeInput(),
  );
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  const meta = METRIC_META[metricCode];
  const displayUnit =
    preferredUnits === "imperial" && meta.isTemp
      ? "°F"
      : preferredUnits === "imperial" && meta.isRain
        ? "in"
        : meta.isTemp
          ? "°C"
          : meta.siUnit;

  const displayMin =
    preferredUnits === "imperial" && meta.isTemp
      ? Number(((meta.minSi * 9) / 5 + 32).toFixed(1))
      : preferredUnits === "imperial" && meta.isRain
        ? Math.ceil((meta.minSi / 25.4) * 100) / 100
        : meta.minSi;

  const displayMax =
    preferredUnits === "imperial" && meta.isTemp
      ? Number(((meta.maxSi * 9) / 5 + 32).toFixed(1))
      : preferredUnits === "imperial" && meta.isRain
        ? Math.floor((meta.maxSi / 25.4) * 100) / 100
        : meta.maxSi;

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setErrorMsg(null);

    const parsedDisplay = Number.parseFloat(valueInput);
    if (!Number.isFinite(parsedDisplay)) {
      setErrorMsg(tt("invalidValueError"));
      return;
    }

    let siValue = parsedDisplay;
    if (preferredUnits === "imperial" && meta.isTemp) {
      siValue = ((parsedDisplay - 32) * 5) / 9;
    } else if (preferredUnits === "imperial" && meta.isRain) {
      siValue = parsedDisplay * 25.4;
    }

    if (siValue < meta.minSi || siValue > meta.maxSi) {
      setErrorMsg(tt("invalidValueError"));
      return;
    }

    const parsedDate = new Date(observedLocal);
    const observedIso = Number.isNaN(parsedDate.getTime())
      ? new Date().toISOString()
      : parsedDate.toISOString();

    setSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/devices/{device_id}/readings", {
        params: { path: { device_id: device.id } },
        body: {
          readings: [
            {
              metric_code: metricCode,
              value: Number(siValue.toFixed(4)),
              unit: meta.siUnit,
              observed_at: observedIso,
            },
          ],
        },
      });
      if (res.data) {
        setValueInput("");
        onSaved();
        onOpenChange(false);
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, tt("readingErrorFallback")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, tt("readingErrorFallback")));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <DialogPrimitive.Content
      onEscapeKeyDown={(e) => submitting && e.preventDefault()}
      onPointerDownOutside={(e) => submitting && e.preventDefault()}
      className="fixed top-1/2 left-1/2 z-[55] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <DialogPrimitive.Title className="font-display text-base font-semibold">
            {tt("addReadingTitle")}
          </DialogPrimitive.Title>
          <DialogPrimitive.Description className="mt-1 text-xs text-(--lg-ink-secondary)">
            {tt("addReadingSubtitle", {
              device: `${device.name} (${device.device_code})`,
            })}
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

        <FormField label={tt("metricLabel")} htmlFor="obs-metric" required>
          <select
            id="obs-metric"
            value={metricCode}
            onChange={(e) => setMetricCode(e.target.value as SensorMetricCode)}
            className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary)"
          >
            {METRIC_OPTIONS.map((code) => (
              <option key={code} value={code}>
                {tt(`metrics.${code}`)}
              </option>
            ))}
          </select>
        </FormField>

        <FormField
          label={tt("valueLabel", { unit: displayUnit })}
          htmlFor="obs-value"
          required
          hint={tt("rangeHint", {
            min: displayMin,
            max: displayMax,
            unit: displayUnit,
          })}
        >
          <Input
            id="obs-value"
            type="number"
            step="any"
            required
            value={valueInput}
            onChange={(e) => setValueInput(e.target.value)}
            className="tabular-data"
          />
        </FormField>

        <FormField label={tt("observedAtLabel")} htmlFor="obs-time" required>
          <Input
            id="obs-time"
            type="datetime-local"
            required
            value={observedLocal}
            onChange={(e) => setObservedLocal(e.target.value)}
            className="tabular-data"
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
            {submitting ? tt("submittingReadingButton") : tt("submitReadingButton")}
          </Button>
        </div>
      </form>
    </DialogPrimitive.Content>
  );
}

export function AddReadingDialog({
  device,
  preferredUnits,
  onOpenChange,
  onSaved,
}: AddReadingDialogProps) {
  return (
    <DialogPrimitive.Root open={Boolean(device)} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
        {device ? (
          <AddReadingForm
            key={device.id}
            device={device}
            preferredUnits={preferredUnits}
            onOpenChange={onOpenChange}
            onSaved={onSaved}
          />
        ) : null}
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
