// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { Download, FileArchive, FileCode2, FileJson2 } from "lucide-react";
import { useTranslations } from "next-intl";
import type {
  CreateResearchExportRequest,
  ExportDomainCode,
  ExportFormat,
  ParcelSummary,
} from "@/lib/api/client";
import type { EpistemicBadgeVariant } from "@/lib/api/provenance";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export interface ExportBuilderCardProps {
  farmId: string;
  parcels: ParcelSummary[];
  canExport: boolean;
  isSubmitting: boolean;
  actionError?: string | null;
  onSubmit: (payload: CreateResearchExportRequest) => Promise<void>;
}

interface DomainOption {
  code: Exclude<ExportDomainCode, "telemetry_simulated">;
  badge: EpistemicBadgeVariant;
}

const RELEASE1_DOMAIN_OPTIONS: readonly DomainOption[] = [
  { code: "parcels", badge: "MEASURED" },
  { code: "seasons", badge: "MEASURED" },
  { code: "weather_daily", badge: "ESTIMATED" },
  { code: "water_balance", badge: "ESTIMATED" },
  { code: "soil_estimates", badge: "ESTIMATED" },
  { code: "soil_lab", badge: "MEASURED" },
  { code: "satellite_indices", badge: "ESTIMATED" },
  { code: "telemetry_observed", badge: "MEASURED" },
];

const RELEASE2_DOMAIN_OPTIONS: readonly DomainOption[] = [
  { code: "field_events", badge: "MEASURED" },
  { code: "application_logs", badge: "MEASURED" },
  { code: "cost_entries", badge: "MEASURED" },
  { code: "harvest_records", badge: "MEASURED" },
  { code: "advisories", badge: "PROVISIONAL" },
  { code: "parcel_calibrations", badge: "MEASURED" },
];

const RELEASE3_DOMAIN_OPTIONS: readonly DomainOption[] = [
  { code: "season_rollups", badge: "ESTIMATED" },
];

const DEFAULT_SELECTED_DOMAINS: readonly Exclude<ExportDomainCode, "telemetry_simulated">[] = [
  ...RELEASE1_DOMAIN_OPTIONS.map((item) => item.code),
  ...RELEASE2_DOMAIN_OPTIONS.map((item) => item.code),
  ...RELEASE3_DOMAIN_OPTIONS.map((item) => item.code),
];

export function ExportBuilderCard({
  farmId,
  parcels,
  canExport,
  isSubmitting,
  actionError,
  onSubmit,
}: ExportBuilderCardProps) {
  const t = useTranslations("exports");

  const [title, setTitle] = React.useState("");
  const [format, setFormat] = React.useState<ExportFormat>("csv");
  const [parcelScope, setParcelScope] = React.useState<"all" | "selected">("all");
  const [selectedParcelIds, setSelectedParcelIds] = React.useState<string[]>([]);
  const [startDate, setStartDate] = React.useState("");
  const [endDate, setEndDate] = React.useState("");
  const [includeFarmFeatures, setIncludeFarmFeatures] = React.useState(true);
  const [selectedDomains, setSelectedDomains] = React.useState<
    Exclude<ExportDomainCode, "telemetry_simulated">[]
  >([...DEFAULT_SELECTED_DOMAINS]);
  const [includeSimulatedTelemetry, setIncludeSimulatedTelemetry] = React.useState(false);
  const [validationError, setValidationError] = React.useState<string | null>(null);

  const dateInvalid = Boolean(startDate && endDate && endDate < startDate);

  function toggleParcel(parcelId: string) {
    setSelectedParcelIds((prev) =>
      prev.includes(parcelId) ? prev.filter((id) => id !== parcelId) : [...prev, parcelId],
    );
  }

  function toggleDomain(code: Exclude<ExportDomainCode, "telemetry_simulated">) {
    setValidationError(null);
    setSelectedDomains((prev) =>
      prev.includes(code) ? prev.filter((item) => item !== code) : [...prev, code],
    );
  }

  async function handleFormSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setValidationError(null);

    if (dateInvalid) {
      setValidationError(t("dateRangeError"));
      return;
    }

    const domains: ExportDomainCode[] = [...selectedDomains];
    if (includeSimulatedTelemetry) {
      domains.push("telemetry_simulated");
    }

    if (domains.length === 0) {
      setValidationError(t("domainsRequiredError"));
      return;
    }

    const parcelIds =
      parcelScope === "selected" && selectedParcelIds.length > 0 ? selectedParcelIds : null;

    await onSubmit({
      farm_id: farmId,
      format,
      title: title.trim() || null,
      domains,
      parcel_ids: parcelIds,
      start_date: startDate || null,
      end_date: endDate || null,
      include_farm_features: includeFarmFeatures,
      include_simulated_telemetry: includeSimulatedTelemetry,
    });
  }

  const formatOptions: Array<{
    value: ExportFormat;
    title: string;
    desc: string;
    Icon: typeof FileArchive;
  }> = [
    {
      value: "geojson",
      title: t("formatGeojsonTitle"),
      desc: t("formatGeojsonDesc"),
      Icon: FileCode2,
    },
    {
      value: "csv",
      title: t("formatCsvTitle"),
      desc: t("formatCsvDesc"),
      Icon: FileArchive,
    },
    {
      value: "json",
      title: t("formatJsonTitle"),
      desc: t("formatJsonDesc"),
      Icon: FileJson2,
    },
  ];

  return (
    <Card>
      <CardHeader>
        <div>
          <CardTitle>{t("builderTitle")}</CardTitle>
          <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{t("builderSubtitle")}</p>
        </div>
      </CardHeader>
      <CardContent>
        <form onSubmit={(e) => void handleFormSubmit(e)} className="space-y-5">
          {!canExport ? (
            <InlineAlert variant="warning">{t("readOnlyNotice")}</InlineAlert>
          ) : null}

          {actionError ? <InlineAlert variant="error">{actionError}</InlineAlert> : null}
          {validationError ? <InlineAlert variant="error">{validationError}</InlineAlert> : null}

          {/* Dataset title */}
          <div className="space-y-1.5">
            <label
              htmlFor="export-title-input"
              className="block text-xs font-semibold text-(--lg-ink-primary)"
            >
              {t("titleLabel")}
            </label>
            <Input
              id="export-title-input"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder={t("titlePlaceholder")}
              maxLength={140}
              disabled={!canExport || isSubmitting}
            />
          </div>

          {/* Format selector (3 clean radio cards) */}
          <fieldset className="space-y-2">
            <legend className="text-xs font-semibold text-(--lg-ink-primary)">
              {t("formatLabel")}
            </legend>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
              {formatOptions.map((opt) => {
                const Icon = opt.Icon;
                const active = format === opt.value;
                return (
                  <label
                    key={opt.value}
                    className={cn(
                      "flex cursor-pointer flex-col gap-1 rounded-[10px] border p-3 transition-colors duration-150",
                      active
                        ? "border-(--lg-pine) bg-(--lg-pine-soft)"
                        : "border-(--lg-border) bg-(--lg-surface) hover:bg-(--lg-surface-muted)",
                    )}
                  >
                    <div className="flex items-center gap-2">
                      <input
                        type="radio"
                        name="export_format"
                        value={opt.value}
                        checked={active}
                        onChange={() => setFormat(opt.value)}
                        disabled={!canExport || isSubmitting}
                        className="h-4 w-4 accent-(--lg-pine)"
                      />
                      <Icon
                        className={cn(
                          "h-4 w-4 shrink-0",
                          active ? "text-(--lg-pine)" : "text-(--lg-ink-secondary)",
                        )}
                        strokeWidth={1.75}
                        aria-hidden="true"
                      />
                      <span className="text-xs font-semibold text-(--lg-ink-primary)">
                        {opt.title}
                      </span>
                    </div>
                    <p className="pl-6 text-[11px] leading-snug text-(--lg-ink-secondary)">
                      {opt.desc}
                    </p>
                  </label>
                );
              })}
            </div>
          </fieldset>

          {/* Parcel scope */}
          <fieldset className="space-y-2">
            <legend className="text-xs font-semibold text-(--lg-ink-primary)">
              {t("parcelScopeLabel")}
            </legend>
            {parcels.length === 0 ? (
              <p className="rounded-[8px] border border-(--lg-border) bg-(--lg-surface-muted) px-3 py-2 text-xs text-(--lg-ink-secondary)">
                {t("noParcelsHint")}
              </p>
            ) : (
              <div className="space-y-2">
                <div className="flex flex-wrap gap-3">
                  <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-(--lg-ink-primary)">
                    <input
                      type="radio"
                      name="parcel_scope"
                      checked={parcelScope === "all"}
                      onChange={() => setParcelScope("all")}
                      disabled={!canExport || isSubmitting}
                      className="h-4 w-4 accent-(--lg-pine)"
                    />
                    <span className="tabular-data">
                      {t("parcelScopeAll", { count: parcels.length })}
                    </span>
                  </label>
                  <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-(--lg-ink-primary)">
                    <input
                      type="radio"
                      name="parcel_scope"
                      checked={parcelScope === "selected"}
                      onChange={() => setParcelScope("selected")}
                      disabled={!canExport || isSubmitting}
                      className="h-4 w-4 accent-(--lg-pine)"
                    />
                    <span>{t("parcelScopeSelected")}</span>
                  </label>
                </div>

                {parcelScope === "selected" ? (
                  <div className="grid max-h-36 grid-cols-1 gap-1.5 overflow-y-auto rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) p-2.5 sm:grid-cols-2">
                    {parcels.map((p) => (
                      <label
                        key={p.id}
                        className="flex cursor-pointer items-center gap-2 rounded-[6px] px-2 py-1 text-xs hover:bg-(--lg-surface)"
                      >
                        <input
                          type="checkbox"
                          checked={selectedParcelIds.includes(p.id)}
                          onChange={() => toggleParcel(p.id)}
                          disabled={!canExport || isSubmitting}
                          className="h-3.5 w-3.5 accent-(--lg-pine)"
                        />
                        <span className="tabular-data font-medium text-(--lg-ink-muted)">
                          {p.parcel_code}
                        </span>
                        <span className="truncate text-(--lg-ink-primary)">{p.name}</span>
                      </label>
                    ))}
                  </div>
                ) : null}
              </div>
            )}
          </fieldset>

          {/* Date range */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label
                htmlFor="export-start-date"
                className="block text-xs font-semibold text-(--lg-ink-primary)"
              >
                {t("startDateLabel")}
              </label>
              <Input
                id="export-start-date"
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                disabled={!canExport || isSubmitting}
                className="tabular-data"
              />
            </div>
            <div className="space-y-1">
              <label
                htmlFor="export-end-date"
                className="block text-xs font-semibold text-(--lg-ink-primary)"
              >
                {t("endDateLabel")}
              </label>
              <Input
                id="export-end-date"
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                disabled={!canExport || isSubmitting}
                className="tabular-data"
              />
            </div>
          </div>

          {dateInvalid ? (
            <p role="alert" className="text-xs font-medium text-(--lg-destructive)">
              {t("dateRangeError")}
            </p>
          ) : null}

          {/* Permanent farm features toggle */}
          <label className="flex cursor-pointer items-center gap-2 text-xs text-(--lg-ink-primary)">
            <input
              type="checkbox"
              checked={includeFarmFeatures}
              onChange={(e) => setIncludeFarmFeatures(e.target.checked)}
              disabled={!canExport || isSubmitting}
              className="h-4 w-4 accent-(--lg-pine)"
            />
            <span>{t("includeFeaturesLabel")}</span>
          </label>

          {/* Domain checklist with epistemic badges */}
          <fieldset className="space-y-2">
            <legend className="text-xs font-semibold text-(--lg-ink-primary)">
              {t("domainsLabel")}
            </legend>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {RELEASE1_DOMAIN_OPTIONS.map((item) => {
                const checked = selectedDomains.includes(item.code);
                return (
                  <label
                    key={item.code}
                    className={cn(
                      "flex cursor-pointer items-center justify-between gap-2 rounded-[8px] border px-3 py-2 text-xs transition-colors duration-150",
                      checked
                        ? "border-(--lg-border-strong) bg-(--lg-surface)"
                        : "border-(--lg-border) bg-(--lg-canvas) text-(--lg-ink-secondary)",
                    )}
                  >
                    <span className="flex min-w-0 items-center gap-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleDomain(item.code)}
                        disabled={!canExport || isSubmitting}
                        className="h-3.5 w-3.5 shrink-0 accent-(--lg-pine)"
                      />
                      <span className="truncate font-medium text-(--lg-ink-primary)">
                        {t(`domainLabels.${item.code}`)}
                      </span>
                    </span>
                    <EpistemicBadge badge={item.badge} />
                  </label>
                );
              })}
            </div>
          </fieldset>

          {/* Release 2 Operations & Calibration Domains */}
          <fieldset className="space-y-2">
            <legend className="text-xs font-semibold text-(--lg-ink-primary)">
              {t("release2DomainsLabel")}
            </legend>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {RELEASE2_DOMAIN_OPTIONS.map((item) => {
                const checked = selectedDomains.includes(item.code);
                return (
                  <label
                    key={item.code}
                    className={cn(
                      "flex cursor-pointer items-center justify-between gap-2 rounded-[8px] border px-3 py-2 text-xs transition-colors duration-150",
                      checked
                        ? "border-(--lg-border-strong) bg-(--lg-surface)"
                        : "border-(--lg-border) bg-(--lg-canvas) text-(--lg-ink-secondary)",
                    )}
                  >
                    <span className="flex min-w-0 items-center gap-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleDomain(item.code)}
                        disabled={!canExport || isSubmitting}
                        className="h-3.5 w-3.5 shrink-0 accent-(--lg-pine)"
                      />
                      <span className="truncate font-medium text-(--lg-ink-primary)">
                        {t(`domainLabels.${item.code}`)}
                      </span>
                    </span>
                    <EpistemicBadge badge={item.badge} />
                  </label>
                );
              })}
            </div>
          </fieldset>

          {/* Release 3 Multi-Season Analytics Domains */}
          <fieldset className="space-y-2">
            <legend className="text-xs font-semibold text-(--lg-ink-primary)">
              {t("release3DomainsLabel")}
            </legend>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {RELEASE3_DOMAIN_OPTIONS.map((item) => {
                const checked = selectedDomains.includes(item.code);
                return (
                  <label
                    key={item.code}
                    className={cn(
                      "flex cursor-pointer items-center justify-between gap-2 rounded-[8px] border px-3 py-2 text-xs transition-colors duration-150",
                      checked
                        ? "border-(--lg-border-strong) bg-(--lg-surface)"
                        : "border-(--lg-border) bg-(--lg-canvas) text-(--lg-ink-secondary)",
                    )}
                  >
                    <span className="flex min-w-0 items-center gap-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleDomain(item.code)}
                        disabled={!canExport || isSubmitting}
                        className="h-3.5 w-3.5 shrink-0 accent-(--lg-pine)"
                      />
                      <span className="truncate font-medium text-(--lg-ink-primary)">
                        {t(`domainLabels.${item.code}`)}
                      </span>
                    </span>
                    <EpistemicBadge badge={item.badge} />
                  </label>
                );
              })}
            </div>
          </fieldset>

          {/* Explicitly separated opt-in toggle for SYNTHETIC telemetry */}
          <div
            style={{
              backgroundColor: "var(--lg-badge-synthetic-bg)",
              borderColor: "var(--lg-badge-synthetic-border)",
              color: "var(--lg-badge-synthetic-text)",
            }}
            className="space-y-1.5 rounded-[10px] border p-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="flex cursor-pointer items-center gap-2 text-xs font-semibold">
                <input
                  type="checkbox"
                  checked={includeSimulatedTelemetry}
                  onChange={(e) => setIncludeSimulatedTelemetry(e.target.checked)}
                  disabled={!canExport || isSubmitting}
                  className="h-4 w-4 accent-(--lg-pine)"
                />
                <span>{t("syntheticOptInLabel")}</span>
              </label>
              <EpistemicBadge badge="SYNTHETIC" />
            </div>
            <p className="pl-6 text-[11px] leading-relaxed">{t("syntheticNotice")}</p>
          </div>

          <div className="flex items-center justify-end border-t border-(--lg-border) pt-4">
            <Button
              type="submit"
              variant="primary"
              size="md"
              disabled={!canExport || isSubmitting || dateInvalid}
            >
              <Download className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
              {isSubmitting ? t("submittingButton") : t("submitButton")}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
