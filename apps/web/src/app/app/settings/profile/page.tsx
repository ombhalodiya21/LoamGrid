// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type ErrorEnvelope,
  type UserProfileResponse,
} from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";
import { DigestPreferencesCard } from "@/components/advisories/DigestPreferencesCard";
import { SettingsSubNav } from "@/components/workspace/SettingsSubNav";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

const CURRENCY_OPTIONS = ["USD", "EUR", "INR", "GBP"] as const;

interface ProfileFetchResult {
  status: DataPanelStatus;
  profile: UserProfileResponse | null;
  error: string | null;
  requestId: string | null;
}

async function fetchProfileSnapshot(loadErrorFallback: string): Promise<ProfileFetchResult> {
  try {
    const res = await apiClient.GET("/api/v1/me");
    if (res.data) {
      return {
        status: "ready",
        profile: res.data,
        error: null,
        requestId: null,
      };
    }
    const errObj = res.error as Partial<ErrorEnvelope> | undefined;
    return {
      status: res.response.status === 503 ? "provider_unavailable" : "error",
      profile: null,
      error: extractErrorMessage(res.error, loadErrorFallback),
      requestId: errObj?.error?.request_id ?? null,
    };
  } catch (err) {
    return {
      status: "provider_unavailable",
      profile: null,
      error: extractErrorMessage(err, loadErrorFallback),
      requestId: null,
    };
  }
}

export default function ProfileSettingsPage() {
  const t = useTranslations("profile");
  const { refreshUser } = useAuth();

  const [loadStatus, setLoadStatus] = React.useState<DataPanelStatus>("loading");
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [requestId, setRequestId] = React.useState<string | null>(null);

  const [email, setEmail] = React.useState("");
  const [displayName, setDisplayName] = React.useState("");
  const [preferredUnits, setPreferredUnits] = React.useState<"metric" | "imperial">("metric");
  const [currencyCode, setCurrencyCode] = React.useState("USD");
  const [locale, setLocale] = React.useState("en");

  const [saving, setSaving] = React.useState(false);
  const [saveSuccess, setSaveSuccess] = React.useState(false);
  const [saveError, setSaveError] = React.useState<string | null>(null);

  const applyProfile = React.useCallback((profile: UserProfileResponse) => {
    setEmail(profile.email);
    setDisplayName(profile.display_name);
    setPreferredUnits(profile.preferred_units);
    setCurrencyCode(profile.currency_code);
    setLocale(profile.locale);
  }, []);

  const loadErrorFallback = t("loadErrorFallback");

  const applyFetchResult = React.useCallback(
    (result: ProfileFetchResult) => {
      if (result.profile) {
        applyProfile(result.profile);
      }
      setLoadStatus(result.status);
      setLoadError(result.error);
      setRequestId(result.requestId);
    },
    [applyProfile],
  );

  const loadProfile = React.useCallback(() => {
    setLoadStatus("loading");
    setLoadError(null);
    void fetchProfileSnapshot(loadErrorFallback).then(applyFetchResult);
  }, [loadErrorFallback, applyFetchResult]);

  React.useEffect(() => {
    let cancelled = false;
    void fetchProfileSnapshot(loadErrorFallback).then((result) => {
      if (!cancelled) {
        applyFetchResult(result);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [loadErrorFallback, applyFetchResult]);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaveSuccess(false);
    setSaveError(null);
    setSaving(true);

    try {
      const res = await apiClient.PATCH("/api/v1/me", {
        body: {
          display_name: displayName.trim(),
          preferred_units: preferredUnits,
          currency_code: currencyCode,
          locale,
        },
      });
      if (res.data) {
        applyProfile(res.data);
        if (typeof document !== "undefined") {
          document.cookie = `loamgrid_locale=${encodeURIComponent(res.data.locale)}; Path=/; Max-Age=31536000; SameSite=Lax`;
        }
        await refreshUser();
        setSaveSuccess(true);
        return;
      }
      setSaveError(extractErrorMessage(res.error, t("saveErrorFallback")));
    } catch (err) {
      setSaveError(extractErrorMessage(err, t("saveErrorFallback")));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <SettingsSubNav />
      <div className="space-y-1">
        <h1 className="font-display text-2xl font-semibold tracking-[-0.02em] text-(--lg-ink-primary)">
          {t("title")}
        </h1>
        <p className="text-sm text-(--lg-ink-secondary)">{t("subtitle")}</p>
      </div>

      <DataPanel
        status={loadStatus}
        errorMessage={loadError}
        requestId={requestId}
        onRetry={() => void loadProfile()}
        loadingSkeletonCount={4}
      >
        <Card>
          <CardHeader>
            <CardTitle>{t("title")}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {saveSuccess ? (
              <InlineAlert variant="success" title={t("saveSuccessTitle")}>
                {t("saveSuccessBody")}
              </InlineAlert>
            ) : null}

            {saveError ? <InlineAlert variant="error">{saveError}</InlineAlert> : null}

            <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
              <FormField label={t("emailReadOnlyLabel")}>
                <Input type="email" value={email} disabled className="tabular-data" />
              </FormField>

              <FormField label={t("displayNameLabel")} required>
                <Input
                  type="text"
                  required
                  minLength={2}
                  maxLength={120}
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  disabled={saving}
                />
              </FormField>

              <FormField label={t("unitsLabel")} required>
                <select
                  aria-label={t("unitsLabel")}
                  value={preferredUnits}
                  onChange={(e) =>
                    setPreferredUnits(e.target.value === "imperial" ? "imperial" : "metric")
                  }
                  disabled={saving}
                  className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine)"
                >
                  <option value="metric">{t("unitsMetricLabel")}</option>
                  <option value="imperial">{t("unitsImperialLabel")}</option>
                </select>
              </FormField>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <FormField label={t("currencyLabel")} required>
                  <select
                    aria-label={t("currencyLabel")}
                    value={currencyCode}
                    onChange={(e) => setCurrencyCode(e.target.value)}
                    disabled={saving}
                    className="tabular-data h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine)"
                  >
                    {CURRENCY_OPTIONS.map((code) => (
                      <option key={code} value={code}>
                        {code}
                      </option>
                    ))}
                  </select>
                </FormField>

                <FormField label={t("localeLabel")} required>
                  <select
                    aria-label={t("localeLabel")}
                    value={locale}
                    onChange={(e) => setLocale(e.target.value)}
                    disabled={saving}
                    className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine)"
                  >
                    <option value="en">{t("localeEnglish")}</option>
                  </select>
                </FormField>
              </div>

              <div className="flex justify-end pt-2">
                <Button type="submit" variant="primary" disabled={saving}>
                  {saving ? t("savingButton") : t("saveButton")}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      </DataPanel>

      <DigestPreferencesCard />
    </div>
  );
}
