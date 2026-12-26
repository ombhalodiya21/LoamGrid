// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { Mail, Send } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type DigestFrequency,
  type NotificationPreferenceResponse,
  type TestDigestResponse,
} from "@/lib/api/client";
import { useOptionalFarms } from "@/lib/workspace/farm-context";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";

const FREQUENCIES: DigestFrequency[] = ["off", "daily", "weekly"];
const HOURS = Array.from({ length: 24 }, (_, idx) => idx);
const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6] as const;

export function DigestPreferencesCard() {
  const t = useTranslations("digests");
  const farmCtx = useOptionalFarms();
  const farms = React.useMemo(() => farmCtx?.farms ?? [], [farmCtx?.farms]);
  const activeFarmId = farmCtx?.activeFarmId ?? null;
  const farmsLoading = farmCtx?.isLoading ?? false;

  const [selectedFarmId, setSelectedFarmId] = React.useState<string>("");
  const effectiveFarmId = selectedFarmId || activeFarmId || farms[0]?.id || "";
  const effectiveFarm = farms.find((f) => f.id === effectiveFarmId) ?? null;

  const [loadSeq, setLoadSeq] = React.useState(0);
  const [snapshot, setSnapshot] = React.useState<{
    farmId: string;
    status: DataPanelStatus;
    errorMsg: string | null;
  } | null>(null);

  const [farmTimezone, setFarmTimezone] = React.useState("UTC");
  const [frequency, setFrequency] = React.useState<DigestFrequency>("off");
  const [hourLocal, setHourLocal] = React.useState(7);
  const [weekday, setWeekday] = React.useState(0);
  const [includeAdvisories, setIncludeAdvisories] = React.useState(true);
  const [includeTasks, setIncludeTasks] = React.useState(true);
  const [includeLowStock, setIncludeLowStock] = React.useState(true);
  const [sendWhenEmpty, setSendWhenEmpty] = React.useState(false);
  const [lastSentAt, setLastSentAt] = React.useState<string | null>(null);

  const [saving, setSaving] = React.useState(false);
  const [sendingTest, setSendingTest] = React.useState(false);
  const [saveSuccess, setSaveSuccess] = React.useState(false);
  const [testResult, setTestResult] = React.useState<TestDigestResponse | null>(null);
  const [actionError, setActionError] = React.useState<string | null>(null);

  const applyPref = React.useCallback((pref: NotificationPreferenceResponse) => {
    setFarmTimezone(pref.farm_timezone);
    setFrequency(pref.digest_frequency);
    setHourLocal(pref.digest_hour_local);
    setWeekday(pref.digest_weekday);
    setIncludeAdvisories(pref.include_open_advisories);
    setIncludeTasks(pref.include_due_tasks);
    setIncludeLowStock(pref.include_low_stock);
    setSendWhenEmpty(pref.send_when_empty);
    setLastSentAt(pref.last_digest_sent_at ?? null);
  }, []);

  React.useEffect(() => {
    if (!effectiveFarmId) return;
    let cancelled = false;

    void apiClient
      .GET("/api/v1/farms/{farm_id}/notification-preferences", {
        params: { path: { farm_id: effectiveFarmId } },
      })
      .then((res) => {
        if (cancelled) return;
        if (res.data) {
          applyPref(res.data);
          setSnapshot({ farmId: effectiveFarmId, status: "ready", errorMsg: null });
          return;
        }
        setSnapshot({
          farmId: effectiveFarmId,
          status: "error",
          errorMsg: extractErrorMessage(res.error, t("loadErrorFallback")),
        });
      })
      .catch((err) => {
        if (cancelled) return;
        setSnapshot({
          farmId: effectiveFarmId,
          status: "error",
          errorMsg: extractErrorMessage(err, t("loadErrorFallback")),
        });
      });

    return () => {
      cancelled = true;
    };
  }, [effectiveFarmId, loadSeq, applyPref, t]);

  const activeSnap = effectiveFarmId && snapshot?.farmId === effectiveFarmId ? snapshot : null;
  const status: DataPanelStatus = activeSnap ? activeSnap.status : "loading";
  const loadError = activeSnap?.errorMsg ?? null;

  async function handleSave(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!effectiveFarmId) return;
    setSaving(true);
    setSaveSuccess(false);
    setActionError(null);

    try {
      const res = await apiClient.PATCH("/api/v1/farms/{farm_id}/notification-preferences", {
        params: { path: { farm_id: effectiveFarmId } },
        body: {
          digest_frequency: frequency,
          digest_hour_local: hourLocal,
          digest_weekday: weekday,
          include_open_advisories: includeAdvisories,
          include_due_tasks: includeTasks,
          include_low_stock: includeLowStock,
          send_when_empty: sendWhenEmpty,
        },
      });
      if (res.data) {
        applyPref(res.data);
        setSaveSuccess(true);
        return;
      }
      setActionError(extractErrorMessage(res.error, t("saveErrorFallback")));
    } catch (err) {
      setActionError(extractErrorMessage(err, t("saveErrorFallback")));
    } finally {
      setSaving(false);
    }
  }

  async function handleSendTestDigest() {
    if (!effectiveFarmId) return;
    setSendingTest(true);
    setTestResult(null);
    setActionError(null);

    try {
      const res = await apiClient.POST(
        "/api/v1/farms/{farm_id}/notification-preferences/test-digest",
        { params: { path: { farm_id: effectiveFarmId } } },
      );
      if (res.data) {
        setTestResult(res.data);
        return;
      }
      setActionError(extractErrorMessage(res.error, t("testErrorFallback")));
    } catch (err) {
      setActionError(extractErrorMessage(err, t("testErrorFallback")));
    } finally {
      setSendingTest(false);
    }
  }

  if (!farmCtx || farmsLoading) {
    return null;
  }

  return (
    <Card data-testid="digest-preferences-card">
      <CardHeader>
        <div className="space-y-1">
          <CardTitle className="flex items-center gap-2">
            <Mail className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
            <span>{t("cardTitle")}</span>
          </CardTitle>
          <p className="text-xs text-(--lg-ink-secondary)">{t("cardSubtitle")}</p>
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        {!effectiveFarm ? (
          <InlineAlert variant="info">{t("noFarmsNotice")}</InlineAlert>
        ) : (
          <DataPanel
            status={status}
            errorMessage={loadError}
            onRetry={() => {
              setSnapshot(null);
              setLoadSeq((n) => n + 1);
            }}
            minHeightClassName="min-h-[140px]"
          >
            <form onSubmit={(e) => void handleSave(e)} className="space-y-4">
              {farms.length > 1 ? (
                <FormField label={t("farmSelectorLabel")}>
                  <select
                    aria-label={t("farmSelectorLabel")}
                    value={effectiveFarmId}
                    onChange={(e) => {
                      setSelectedFarmId(e.target.value);
                      setSaveSuccess(false);
                      setTestResult(null);
                      setActionError(null);
                    }}
                    className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary)"
                  >
                    {farms.map((f) => (
                      <option key={f.id} value={f.id}>
                        {f.name} ({f.timezone})
                      </option>
                    ))}
                  </select>
                </FormField>
              ) : null}

              {saveSuccess ? (
                <InlineAlert variant="success" title={t("saveSuccessTitle")}>
                  {t("saveSuccessBody", {
                    frequency: t(`frequency.${frequency}`),
                    timezone: farmTimezone,
                  })}
                </InlineAlert>
              ) : null}

              {testResult ? (
                <InlineAlert variant="success" title={t("testSuccessTitle")}>
                  {t("testSuccessBody", {
                    email: testResult.recipient_email,
                    advisories: testResult.advisory_count,
                    tasks: testResult.due_task_count,
                    lots: testResult.low_stock_count,
                  })}
                </InlineAlert>
              ) : null}

              {actionError ? <InlineAlert variant="error">{actionError}</InlineAlert> : null}

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <FormField label={t("frequencyLabel")}>
                  <select
                    aria-label={t("frequencyLabel")}
                    value={frequency}
                    onChange={(e) => setFrequency(e.target.value as DigestFrequency)}
                    disabled={saving}
                    className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary)"
                  >
                    {FREQUENCIES.map((freq) => (
                      <option key={freq} value={freq}>
                        {t(`frequency.${freq}`)}
                      </option>
                    ))}
                  </select>
                </FormField>

                <FormField label={t("hourLabel", { timezone: farmTimezone })}>
                  <select
                    aria-label={t("hourLabel", { timezone: farmTimezone })}
                    value={hourLocal}
                    onChange={(e) => setHourLocal(Number.parseInt(e.target.value, 10))}
                    disabled={saving || frequency === "off"}
                    className="tabular-data h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary)"
                  >
                    {HOURS.map((hr) => (
                      <option key={hr} value={hr}>
                        {`${String(hr).padStart(2, "0")}:00`}
                      </option>
                    ))}
                  </select>
                </FormField>
              </div>

              {frequency === "weekly" ? (
                <FormField label={t("weekdayLabel")}>
                  <select
                    aria-label={t("weekdayLabel")}
                    value={weekday}
                    onChange={(e) => setWeekday(Number.parseInt(e.target.value, 10))}
                    disabled={saving}
                    className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary)"
                  >
                    {WEEKDAYS.map((day) => (
                      <option key={day} value={day}>
                        {t(`weekdays.${day}`)}
                      </option>
                    ))}
                  </select>
                </FormField>
              ) : null}

              <fieldset className="space-y-2 rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-3 text-xs">
                <legend className="px-1 text-[11px] font-semibold tracking-[0.03em] uppercase text-(--lg-ink-muted)">
                  {t("includeHeading")}
                </legend>

                <label className="flex items-center gap-2 text-(--lg-ink-primary)">
                  <input
                    type="checkbox"
                    checked={includeAdvisories}
                    onChange={(e) => setIncludeAdvisories(e.target.checked)}
                    className="h-4 w-4 rounded border-(--lg-border-strong) accent-(--lg-pine)"
                  />
                  <span>{t("includeAdvisoriesLabel")}</span>
                </label>

                <label className="flex items-center gap-2 text-(--lg-ink-primary)">
                  <input
                    type="checkbox"
                    checked={includeTasks}
                    onChange={(e) => setIncludeTasks(e.target.checked)}
                    className="h-4 w-4 rounded border-(--lg-border-strong) accent-(--lg-pine)"
                  />
                  <span>{t("includeTasksLabel")}</span>
                </label>

                <label className="flex items-center gap-2 text-(--lg-ink-primary)">
                  <input
                    type="checkbox"
                    checked={includeLowStock}
                    onChange={(e) => setIncludeLowStock(e.target.checked)}
                    className="h-4 w-4 rounded border-(--lg-border-strong) accent-(--lg-pine)"
                  />
                  <span>{t("includeLowStockLabel")}</span>
                </label>

                <label className="flex items-center gap-2 pt-1 text-(--lg-ink-secondary)">
                  <input
                    type="checkbox"
                    checked={sendWhenEmpty}
                    onChange={(e) => setSendWhenEmpty(e.target.checked)}
                    className="h-4 w-4 rounded border-(--lg-border-strong) accent-(--lg-pine)"
                  />
                  <span>{t("sendWhenEmptyLabel")}</span>
                </label>
              </fieldset>

              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-(--lg-ink-muted)">
                <span>{t("lastSentLabel")}</span>
                <span className="tabular-data">
                  {lastSentAt ? lastSentAt.replace("T", " ").slice(0, 19) : t("neverSentLabel")}
                </span>
              </div>

              <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={sendingTest || saving}
                  onClick={() => void handleSendTestDigest()}
                >
                  <Send className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                  {sendingTest ? t("sendingTestButton") : t("testDigestButton")}
                </Button>

                <Button type="submit" variant="primary" size="sm" disabled={saving || sendingTest}>
                  {saving ? t("savingButton") : t("saveButton")}
                </Button>
              </div>
            </form>
          </DataPanel>
        )}
      </CardContent>
    </Card>
  );
}
