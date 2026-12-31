// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { Check, Copy, Radio, X } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type DeviceItem,
  type DeviceMqttConfigResponse,
  type MqttPayloadProfile,
} from "@/lib/api/client";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";

export interface MqttSetupDialogProps {
  device: DeviceItem | null;
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
}

const PAYLOAD_PROFILES: readonly MqttPayloadProfile[] = [
  "loamgrid_v1",
  "flat_kv_json",
  "ttn_lorawan_uplink",
];

const INTERVAL_OPTIONS = [60, 300, 900, 1800, 3600] as const;

function CopyableCodeBlock({
  label,
  value,
  copyLabel,
  copiedLabel,
  testId,
}: {
  label: string;
  value: string;
  copyLabel: string;
  copiedLabel: string;
  testId: string;
}) {
  const [copied, setCopied] = React.useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard unavailable in headless environments.
    }
  }

  return (
    <div className="min-w-0 max-w-full space-y-1">
      <div className="flex min-w-0 items-center justify-between gap-2">
        <span className="min-w-0 truncate text-[11px] font-semibold text-(--lg-ink-primary)">
          {label}
        </span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="inline-flex shrink-0 items-center gap-1 rounded-[6px] border border-(--lg-border) bg-(--lg-surface) px-2 py-0.5 text-[11px] font-medium text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)"
        >
          {copied ? (
            <>
              <Check className="h-3 w-3 text-(--lg-pine)" strokeWidth={1.75} />
              <span>{copiedLabel}</span>
            </>
          ) : (
            <>
              <Copy className="h-3 w-3" strokeWidth={1.75} />
              <span>{copyLabel}</span>
            </>
          )}
        </button>
      </div>
      <pre
        data-testid={testId}
        className="tabular-data min-w-0 w-full max-w-full overflow-x-auto rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3 py-2 text-[11px] text-(--lg-ink-primary)"
      >
        <code className="block min-w-0">{value}</code>
      </pre>
    </div>
  );
}

function MqttSetupDialogInner({
  device,
  onOpenChange,
  onSaved,
}: {
  device: DeviceItem;
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
}) {
  const tm = useTranslations("mqttSetup");
  const tc = useTranslations("common");

  const [mqttEnabled, setMqttEnabled] = React.useState(device.mqtt_enabled ?? false);
  const [profile, setProfile] = React.useState<MqttPayloadProfile>(
    device.mqtt_payload_profile ?? "loamgrid_v1",
  );
  const [intervalSeconds, setIntervalSeconds] = React.useState<number>(
    device.min_ingest_interval_seconds ?? 900,
  );
  const [config, setConfig] = React.useState<DeviceMqttConfigResponse | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);
  const [savedNotice, setSavedNotice] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  const fetchConfig = React.useCallback(async () => {
    try {
      const res = await apiClient.GET("/api/v1/devices/{device_id}/mqtt-config", {
        params: { path: { device_id: device.id } },
      });
      if (res.data) {
        setConfig(res.data);
        setMqttEnabled(res.data.mqtt_enabled);
        setProfile(res.data.mqtt_payload_profile);
        setIntervalSeconds(res.data.min_ingest_interval_seconds);
        setErrorMsg(null);
      } else {
        setErrorMsg(extractErrorMessage(res.error, tm("loadErrorFallback")));
      }
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, tm("loadErrorFallback")));
    } finally {
      setLoading(false);
    }
  }, [device.id, tm]);

  React.useEffect(() => {
    let active = true;
    const controller = new AbortController();
    void (async () => {
      try {
        const res = await apiClient.GET("/api/v1/devices/{device_id}/mqtt-config", {
          params: { path: { device_id: device.id } },
          signal: controller.signal,
        });
        if (!active) return;
        if (res.data) {
          setConfig(res.data);
          setMqttEnabled(res.data.mqtt_enabled);
          setProfile(res.data.mqtt_payload_profile);
          setIntervalSeconds(res.data.min_ingest_interval_seconds);
          setErrorMsg(null);
        } else {
          setErrorMsg(extractErrorMessage(res.error, tm("loadErrorFallback")));
        }
      } catch (err) {
        if (!active) return;
        setErrorMsg(extractErrorMessage(err, tm("loadErrorFallback")));
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    })();
    return () => {
      active = false;
      controller.abort();
    };
  }, [device.id, tm]);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setSavedNotice(false);
    setErrorMsg(null);
    try {
      const res = await apiClient.PATCH("/api/v1/devices/{device_id}/mqtt", {
        params: { path: { device_id: device.id } },
        body: {
          mqtt_enabled: mqttEnabled,
          mqtt_payload_profile: profile,
          min_ingest_interval_seconds: intervalSeconds,
        },
      });
      if (res.data) {
        setSavedNotice(true);
        await fetchConfig();
        onSaved();
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, tm("saveErrorFallback")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, tm("saveErrorFallback")));
    } finally {
      setSaving(false);
    }
  }

  return (
    <DialogPrimitive.Root
      open
      onOpenChange={(next) => !saving && onOpenChange(next)}
    >
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)]" />
        <DialogPrimitive.Content
          onEscapeKeyDown={(e) => saving && e.preventDefault()}
          onPointerDownOutside={(e) => saving && e.preventDefault()}
          className="fixed top-1/2 left-1/2 z-[55] max-h-[90dvh] w-[calc(100%-2rem)] max-w-2xl -translate-x-1/2 -translate-y-1/2 overflow-x-hidden overflow-y-auto rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-4 text-(--lg-ink-primary) shadow-(--lg-overlay-shadow) outline-none sm:p-6"
        >
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <Radio className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <DialogPrimitive.Title className="font-display text-base font-semibold">
                  {tm("dialogTitle")}
                </DialogPrimitive.Title>
              </div>
              <DialogPrimitive.Description className="mt-1 text-xs text-(--lg-ink-secondary)">
                {tm("dialogSubtitle", { name: device.name, code: device.device_code })}
              </DialogPrimitive.Description>
            </div>
            <DialogPrimitive.Close
              aria-label={tc("close")}
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-[8px] border border-(--lg-border) text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted)"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} />
            </DialogPrimitive.Close>
          </div>

          <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-4 text-xs">
            {errorMsg ? <InlineAlert variant="error">{errorMsg}</InlineAlert> : null}
            {savedNotice ? <InlineAlert variant="success">{tm("savedBanner")}</InlineAlert> : null}

            <div className="flex items-start justify-between gap-3 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3">
              <div>
                <label
                  htmlFor="mqtt-enable-toggle"
                  className="font-semibold text-(--lg-ink-primary)"
                >
                  {tm("enableLabel")}
                </label>
                <p className="mt-0.5 text-[11px] text-(--lg-ink-secondary)">{tm("enableHint")}</p>
              </div>
              <input
                id="mqtt-enable-toggle"
                type="checkbox"
                checked={mqttEnabled}
                onChange={(e) => setMqttEnabled(e.target.checked)}
                className="mt-0.5 h-4 w-4 accent-(--lg-pine)"
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <FormField label={tm("profileLabel")} htmlFor="mqtt-payload-profile">
                <select
                  id="mqtt-payload-profile"
                  value={profile}
                  onChange={(e) => setProfile(e.target.value as MqttPayloadProfile)}
                  className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs text-(--lg-ink-primary)"
                >
                  {PAYLOAD_PROFILES.map((p) => (
                    <option key={p} value={p}>
                      {tm(`profiles.${p}`)}
                    </option>
                  ))}
                </select>
              </FormField>

              <FormField
                label={tm("intervalLabel")}
                htmlFor="mqtt-min-interval"
                hint={tm("intervalHelper")}
              >
                <select
                  id="mqtt-min-interval"
                  value={String(intervalSeconds)}
                  onChange={(e) => setIntervalSeconds(Number.parseInt(e.target.value, 10))}
                  className="tabular-data h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs text-(--lg-ink-primary)"
                >
                  {INTERVAL_OPTIONS.map((sec) => (
                    <option key={sec} value={String(sec)}>
                      {tm(`intervals.${sec}`)}
                    </option>
                  ))}
                </select>
              </FormField>
            </div>

            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => onOpenChange(false)}
                disabled={saving}
              >
                {tc("close")}
              </Button>
              <Button type="submit" variant="primary" size="sm" disabled={saving || loading}>
                {saving ? tm("savingButton") : tm("saveButton")}
              </Button>
            </div>
          </form>

          {config ? (
            <div className="mt-5 min-w-0 max-w-full space-y-3 border-t border-(--lg-border) pt-4">
              <InlineAlert variant="info">{tm("secretPlaceholderNote")}</InlineAlert>

              <CopyableCodeBlock
                label={tm("canonicalTopicLabel")}
                value={config.canonical_topic}
                copyLabel={tm("copyButton")}
                copiedLabel={tm("copiedButton")}
                testId="mqtt-canonical-topic"
              />
              <CopyableCodeBlock
                label={tm("emqxSqlLabel")}
                value={config.emqx_rule_sql}
                copyLabel={tm("copyButton")}
                copiedLabel={tm("copiedButton")}
                testId="mqtt-emqx-sql"
              />
              <CopyableCodeBlock
                label={tm("samplePayloadLabel")}
                value={JSON.stringify(config.sample_payload_json, null, 2)}
                copyLabel={tm("copyButton")}
                copiedLabel={tm("copiedButton")}
                testId="mqtt-sample-payload"
              />
              <CopyableCodeBlock
                label={tm("mosquittoCmdLabel")}
                value={config.mosquitto_pub_example}
                copyLabel={tm("copyButton")}
                copiedLabel={tm("copiedButton")}
                testId="mqtt-mosquitto-cmd"
              />
            </div>
          ) : null}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

export function MqttSetupDialog({
  device,
  onOpenChange,
  onSaved,
}: MqttSetupDialogProps) {
  if (!device || device.is_virtual) {
    return null;
  }
  return (
    <MqttSetupDialogInner
      key={device.id}
      device={device}
      onOpenChange={onOpenChange}
      onSaved={onSaved}
    />
  );
}
