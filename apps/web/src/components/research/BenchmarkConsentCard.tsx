// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { ChevronDown, ChevronUp, ShieldCheck, ShieldOff } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type BenchmarkOptInResponse,
  type FarmRole,
} from "@/lib/api/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface BenchmarkConsentCardProps {
  farmId: string;
  optIn: BenchmarkOptInResponse;
  canManageFarm: boolean;
  userRole: FarmRole;
  onConsentUpdated: () => Promise<void> | void;
}

const REGION_CODE_RE = /^[A-Z0-9_-]{2,64}$/;

export function BenchmarkConsentCard({
  farmId,
  optIn,
  canManageFarm,
  userRole,
  onConsentUpdated,
}: BenchmarkConsentCardProps) {
  const t = useTranslations("benchmarkConsent");
  const tf = useTranslations("farms");

  const [prevOptIn, setPrevOptIn] = React.useState<BenchmarkOptInResponse>(optIn);
  const [collapsed, setCollapsed] = React.useState<boolean>(optIn.is_opted_in);
  const [regionCode, setRegionCode] = React.useState<string>(optIn.region_code);
  const [shareYield, setShareYield] = React.useState<boolean>(optIn.share_yield);
  const [shareWater, setShareWater] = React.useState<boolean>(optIn.share_water_efficiency);
  const [shareNutrients, setShareNutrients] = React.useState<boolean>(optIn.share_nutrients);
  const [shareEconomics, setShareEconomics] = React.useState<boolean>(optIn.share_economics);

  const [isSaving, setIsSaving] = React.useState<boolean>(false);
  const [isRevoking, setIsRevoking] = React.useState<boolean>(false);
  const [revokeDialogOpen, setRevokeDialogOpen] = React.useState<boolean>(false);
  const [actionError, setActionError] = React.useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = React.useState<string | null>(null);

  if (prevOptIn !== optIn) {
    setPrevOptIn(optIn);
    setRegionCode(optIn.region_code);
    setShareYield(optIn.share_yield);
    setShareWater(optIn.share_water_efficiency);
    setShareNutrients(optIn.share_nutrients);
    setShareEconomics(optIn.share_economics);
  }

  const normalizedRegion = regionCode.trim().toUpperCase().replace(/\s+/g, "_");
  const regionValid = REGION_CODE_RE.test(normalizedRegion);

  async function handleSaveConsent(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setActionError(null);
    setActionSuccess(null);
    if (!regionValid) {
      setActionError(t("regionError"));
      return;
    }

    setIsSaving(true);
    try {
      const res = await apiClient.PUT("/api/v1/farms/{farm_id}/benchmark-opt-in", {
        params: { path: { farm_id: farmId } },
        body: {
          is_opted_in: true,
          region_code: normalizedRegion,
          share_yield: shareYield,
          share_water_efficiency: shareWater,
          share_nutrients: shareNutrients,
          share_economics: shareEconomics,
        },
      });
      if (res.error || !res.data) {
        setActionError(extractErrorMessage(res.error, t("saveErrorFallback")));
        return;
      }
      setActionSuccess(t("savedSuccess"));
      await onConsentUpdated();
    } catch (err) {
      setActionError(extractErrorMessage(err, t("saveErrorFallback")));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleConfirmRevoke() {
    setActionError(null);
    setActionSuccess(null);
    setIsRevoking(true);
    try {
      const res = await apiClient.POST("/api/v1/farms/{farm_id}/benchmark-opt-in/revoke", {
        params: { path: { farm_id: farmId } },
      });
      if (res.error || !res.data) {
        setActionError(extractErrorMessage(res.error, t("saveErrorFallback")));
        return;
      }
      setRevokeDialogOpen(false);
      setCollapsed(false);
      setActionSuccess(
        t("revokedSuccess", {
          pruned: res.data.cohorts_pruned_under_k5 ?? 0,
        }),
      );
      await onConsentUpdated();
    } catch (err) {
      setActionError(extractErrorMessage(err, t("saveErrorFallback")));
    } finally {
      setIsRevoking(false);
    }
  }

  return (
    <Card className="min-w-0 max-w-full overflow-hidden">
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <ShieldCheck
                className="h-4 w-4 shrink-0 text-(--lg-pine)"
                strokeWidth={1.75}
                aria-hidden="true"
              />
              <CardTitle>{t("cardTitle")}</CardTitle>
              <Badge variant={optIn.is_opted_in ? "pine" : "neutral"}>
                {optIn.is_opted_in ? t("statusOptedIn") : t("statusOptedOut")}
              </Badge>
            </div>
            <p className="text-xs text-(--lg-ink-secondary)">{t("cardSubtitle")}</p>
          </div>

          {optIn.is_opted_in ? (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => setCollapsed((prev) => !prev)}
            >
              {collapsed ? (
                <>
                  <ChevronDown className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                  <span>{t("collapseToggleShow")}</span>
                </>
              ) : (
                <>
                  <ChevronUp className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                  <span>{t("collapseToggleHide")}</span>
                </>
              )}
            </Button>
          ) : null}
        </div>
      </CardHeader>

      {!collapsed || !optIn.is_opted_in ? (
        <CardContent className="space-y-4">
          {actionError ? <InlineAlert variant="error">{actionError}</InlineAlert> : null}
          {actionSuccess ? <InlineAlert variant="success">{actionSuccess}</InlineAlert> : null}

          <div className="grid grid-cols-1 gap-2 rounded-[10px] border border-(--lg-border) bg-(--lg-canvas) p-3 text-xs text-(--lg-ink-secondary) sm:grid-cols-2">
            <div>{t("guaranteeMinK5")}</div>
            <div>{t("guaranteeQuartilesOnly")}</div>
            <div>{t("guaranteeCurrencies")}</div>
            <div>{t("guaranteeRevocation")}</div>
          </div>

          {!canManageFarm ? (
            <InlineAlert variant="info">
              {t("readOnlyNotice", { role: tf(`roles.${userRole}`) })}
            </InlineAlert>
          ) : (
            <form onSubmit={(e) => void handleSaveConsent(e)} className="space-y-4">
              <div className="max-w-xs space-y-1">
                <label
                  htmlFor="benchmark-region-code"
                  className="block text-xs font-semibold text-(--lg-ink-primary)"
                >
                  {t("regionLabel")}
                </label>
                <Input
                  id="benchmark-region-code"
                  value={regionCode}
                  onChange={(e) => setRegionCode(e.target.value.toUpperCase())}
                  placeholder={t("regionPlaceholder")}
                  className="tabular-data uppercase"
                />
                <p className="text-[11px] text-(--lg-ink-muted)">{t("regionHelp")}</p>
              </div>

              <fieldset className="space-y-2">
                <legend className="text-xs font-semibold text-(--lg-ink-primary)">
                  {t("categoriesHeading")}
                </legend>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <label className="flex min-h-11 cursor-pointer items-center gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-3 py-2 text-xs text-(--lg-ink-primary) sm:min-h-9">
                    <input
                      type="checkbox"
                      checked={shareYield}
                      onChange={(e) => setShareYield(e.target.checked)}
                      className="h-4 w-4 accent-(--lg-pine)"
                    />
                    <span>{t("shareYieldLabel")}</span>
                  </label>
                  <label className="flex min-h-11 cursor-pointer items-center gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-3 py-2 text-xs text-(--lg-ink-primary) sm:min-h-9">
                    <input
                      type="checkbox"
                      checked={shareWater}
                      onChange={(e) => setShareWater(e.target.checked)}
                      className="h-4 w-4 accent-(--lg-pine)"
                    />
                    <span>{t("shareWaterLabel")}</span>
                  </label>
                  <label className="flex min-h-11 cursor-pointer items-center gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-3 py-2 text-xs text-(--lg-ink-primary) sm:min-h-9">
                    <input
                      type="checkbox"
                      checked={shareNutrients}
                      onChange={(e) => setShareNutrients(e.target.checked)}
                      className="h-4 w-4 accent-(--lg-pine)"
                    />
                    <span>{t("shareNutrientsLabel")}</span>
                  </label>
                  <label className="flex min-h-11 cursor-pointer items-center gap-2 rounded-[8px] border border-(--lg-border) bg-(--lg-surface) px-3 py-2 text-xs text-(--lg-ink-primary) sm:min-h-9">
                    <input
                      type="checkbox"
                      checked={shareEconomics}
                      onChange={(e) => setShareEconomics(e.target.checked)}
                      className="h-4 w-4 accent-(--lg-pine)"
                    />
                    <span>{t("shareEconomicsLabel")}</span>
                  </label>
                </div>
              </fieldset>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-(--lg-border) pt-3">
                {optIn.is_opted_in ? (
                  <Button
                    type="button"
                    variant="destructive"
                    size="sm"
                    className="min-h-11 sm:min-h-8"
                    disabled={isSaving || isRevoking}
                    onClick={() => setRevokeDialogOpen(true)}
                  >
                    <ShieldOff className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                    <span>{isRevoking ? t("revokingButton") : t("revokeButton")}</span>
                  </Button>
                ) : (
                  <span />
                )}

                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  className="min-h-11 sm:min-h-8"
                  disabled={isSaving || isRevoking || !regionValid}
                >
                  {isSaving ? t("savingOptInButton") : t("saveOptInButton")}
                </Button>
              </div>
            </form>
          )}
        </CardContent>
      ) : null}

      <ConfirmDialog
        open={revokeDialogOpen}
        onOpenChange={(open) => {
          if (!isRevoking) setRevokeDialogOpen(open);
        }}
        title={t("revokeDialogTitle")}
        description={t("revokeDialogBody")}
        confirmLabel={t("revokeDialogConfirm")}
        variant="destructive"
        loading={isRevoking}
        onConfirm={handleConfirmRevoke}
      />
    </Card>
  );
}
