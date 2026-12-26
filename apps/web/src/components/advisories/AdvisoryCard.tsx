// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertCircle,
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronUp,
  Clock,
  Info,
  ListPlus,
  RotateCcw,
  XCircle,
} from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type AdvisorySeverity,
  type AdvisorySchema,
} from "@/lib/api/client";
import type { DataKind, EpistemicBadgeState, ProvenanceEnvelope } from "@/lib/api/provenance";
import { useFarmPermissions } from "@/lib/workspace/permissions";
import { cn } from "@/lib/utils";
import { EpistemicBadge } from "@/components/epistemic/EpistemicBadge";
import { ProvenanceStrip } from "@/components/epistemic/ProvenanceStrip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export interface AdvisoryCardProps {
  advisory: AdvisorySchema;
  canWriteOperations?: boolean;
  compact?: boolean;
  onUpdated?: () => void;
  onTaskCreated?: () => void;
}

const SEVERITY_STYLE_MAP: Record<
  AdvisorySeverity,
  {
    bgVar: string;
    borderVar: string;
    textVar: string;
    Icon: typeof AlertTriangle;
  }
> = {
  high: {
    bgVar: "var(--lg-badge-inspect-bg)",
    borderVar: "var(--lg-badge-inspect-border)",
    textVar: "var(--lg-badge-inspect-text)",
    Icon: AlertTriangle,
  },
  moderate: {
    bgVar: "var(--lg-badge-provisional-bg)",
    borderVar: "var(--lg-badge-provisional-border)",
    textVar: "var(--lg-badge-provisional-text)",
    Icon: AlertCircle,
  },
  info: {
    bgVar: "var(--lg-badge-estimated-bg)",
    borderVar: "var(--lg-badge-estimated-border)",
    textVar: "var(--lg-badge-estimated-text)",
    Icon: Info,
  },
};

function toBadgeVariant(raw: string): EpistemicBadgeState {
  if (
    raw === "ESTIMATED" ||
    raw === "MEASURED" ||
    raw === "SYNTHETIC" ||
    raw === "PROVISIONAL" ||
    raw === "INSUFFICIENT_INPUTS" ||
    raw === "UNAVAILABLE"
  ) {
    return raw;
  }
  return "PROVISIONAL";
}

function toDataKind(raw: string): DataKind {
  if (
    raw === "observed" ||
    raw === "forecast" ||
    raw === "reanalysis" ||
    raw === "satellite_derived" ||
    raw === "global_model" ||
    raw === "lab_measured" ||
    raw === "simulated"
  ) {
    return raw;
  }
  return "reanalysis";
}

function buildAdvisoryProvenance(advisory: AdvisorySchema): ProvenanceEnvelope {
  const ev = advisory.evidence_json ?? {};
  const nativeRes =
    typeof ev.native_resolution_m === "number" ? ev.native_resolution_m : null;
  const resampling =
    typeof ev.resampling_method === "string" ? ev.resampling_method : null;
  const validFrac =
    typeof ev.current_valid_pixel_fraction === "number"
      ? ev.current_valid_pixel_fraction
      : null;

  const sourceId =
    typeof ev.current_stac_item_id === "string"
      ? ev.current_stac_item_id
      : typeof ev.device_code === "string"
        ? ev.device_code
        : typeof ev.batch_code === "string"
          ? ev.batch_code
          : advisory.fingerprint;

  return {
    data_kind: toDataKind(advisory.data_kind),
    epistemic_badge: toBadgeVariant(advisory.epistemic_badge),
    source_name: `LoamGrid Rule (${advisory.rule_code})`,
    source_identifier: sourceId,
    source_citation: "Deterministic LoamGrid inspection rule evaluated from farm records.",
    retrieved_at: advisory.last_evaluated_at,
    observed_at: advisory.last_evaluated_at,
    method_name: advisory.rule_code,
    method_version: advisory.method_version,
    spatial_resolution_m: nativeRes,
    resampling_method: resampling,
    uncertainty: {
      metric: "rule_thresholds",
      value: null,
      unit: null,
      valid_pixel_fraction: validFrac,
      missing_days: null,
      notes: advisory.advisory_boundary_note,
    },
    assumptions: [],
    missing_inputs: [],
    advisory_boundary_note: advisory.advisory_boundary_note,
  };
}

function formatJsonValue(value: unknown): string {
  if (value === null || value === undefined) return "--";
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : value.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}

export function AdvisoryCard({
  advisory,
  canWriteOperations,
  compact = false,
  onUpdated,
  onTaskCreated,
}: AdvisoryCardProps) {
  const t = useTranslations("advisories");
  const permissions = useFarmPermissions();
  const canWrite = canWriteOperations ?? permissions.canWriteOperations;

  const [evidenceOpen, setEvidenceOpen] = React.useState(false);
  const [busyAction, setBusyAction] = React.useState<string | null>(null);
  const [actionError, setActionError] = React.useState<string | null>(null);
  const [dismissOpen, setDismissOpen] = React.useState(false);
  const [dismissReason, setDismissReason] = React.useState("");

  const sevCfg = SEVERITY_STYLE_MAP[advisory.severity];
  const SevIcon = sevCfg.Icon;
  const provenance = React.useMemo(() => buildAdvisoryProvenance(advisory), [advisory]);
  const evidenceEntries = Object.entries(advisory.evidence_json ?? {});
  const thresholdEntries = Object.entries(advisory.thresholds_json ?? {});
  const is20mNative = advisory.evidence_json?.native_resolution_m === 20;

  async function runAdvisoryAction(
    action: "acknowledge" | "snooze" | "dismiss" | "resolve" | "reopen",
    extra?: { snooze_days?: number; dismissed_reason?: string | null },
  ) {
    setBusyAction(action);
    setActionError(null);
    try {
      const res = await apiClient.PATCH("/api/v1/advisories/{advisory_id}", {
        params: { path: { advisory_id: advisory.id } },
        body: {
          action,
          snooze_days: extra?.snooze_days ?? null,
          dismissed_reason: extra?.dismissed_reason ?? null,
        },
      });
      if (res.data) {
        setDismissOpen(false);
        setDismissReason("");
        onUpdated?.();
        return;
      }
      setActionError(extractErrorMessage(res.error, t("actionErrorFallback")));
    } catch (err) {
      setActionError(extractErrorMessage(err, t("actionErrorFallback")));
    } finally {
      setBusyAction(null);
    }
  }

  async function handleConvertToTask() {
    setBusyAction("convert");
    setActionError(null);
    try {
      const res = await apiClient.POST("/api/v1/advisories/{advisory_id}/convert-to-task", {
        params: { path: { advisory_id: advisory.id } },
        body: {},
      });
      if (res.data) {
        onTaskCreated?.();
        onUpdated?.();
        return;
      }
      setActionError(extractErrorMessage(res.error, t("actionErrorFallback")));
    } catch (err) {
      setActionError(extractErrorMessage(err, t("actionErrorFallback")));
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <article
      data-testid={`advisory-card-${advisory.rule_code}`}
      className={cn(
        "overflow-hidden rounded-[12px] border border-(--lg-border) bg-(--lg-surface)",
        compact ? "text-xs" : "text-sm",
      )}
    >
      <div className={cn("space-y-3", compact ? "p-3.5" : "p-4")}>
        {/* Header chips */}
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              style={{
                backgroundColor: sevCfg.bgVar,
                borderColor: sevCfg.borderVar,
                color: sevCfg.textVar,
              }}
              className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold tracking-[0.04em] uppercase"
            >
              <SevIcon className="h-3 w-3 shrink-0" strokeWidth={1.75} aria-hidden="true" />
              <span>{t(`severity.${advisory.severity}`)}</span>
            </span>

            <EpistemicBadge badge={toBadgeVariant(advisory.epistemic_badge)} />

            <Badge variant={advisory.status === "open" ? "neutral" : "pine"}>
              {t(`status.${advisory.status}`)}
            </Badge>

            {advisory.parcel_id && advisory.parcel_name ? (
              <Link
                href={`/app/parcels/${advisory.parcel_id}`}
                className="inline-flex items-center rounded-full border border-(--lg-border) bg-(--lg-canvas) px-2.5 py-0.5 text-[11px] font-medium text-(--lg-pine) hover:bg-(--lg-surface-muted)"
              >
                {advisory.parcel_name}
              </Link>
            ) : (
              <span className="inline-flex items-center rounded-full border border-(--lg-border) bg-(--lg-canvas) px-2.5 py-0.5 text-[11px] text-(--lg-ink-muted)">
                {t("farmWideScope")}
              </span>
            )}

            {advisory.task_count > 0 ? (
              <Badge variant="neutral">
                <span className="tabular-data">{t("linkedTasksCount", { count: advisory.task_count })}</span>
              </Badge>
            ) : null}
          </div>

          <span className="tabular-data text-[11px] text-(--lg-ink-muted)">
            {advisory.last_evaluated_at.slice(0, 10)}
          </span>
        </div>

        {/* Title & Summary */}
        <div className="min-w-0 space-y-1.5">
          <h3 className="font-display break-words text-sm font-semibold text-(--lg-ink-primary)">
            {advisory.title}
          </h3>
          <p className="break-words text-xs leading-relaxed text-(--lg-ink-secondary)">
            {advisory.summary}
          </p>
          <p className="break-words text-xs leading-relaxed text-(--lg-ink-primary)">
            <span className="font-semibold">{t("recommendedInspectionLabel")}: </span>
            {advisory.recommended_action}
          </p>
          {advisory.snoozed_until ? (
            <p className="tabular-data text-[11px] text-(--lg-ink-muted)">
              {t("snoozedUntilLabel", { date: advisory.snoozed_until.slice(0, 10) })}
            </p>
          ) : null}
        </div>

        {/* Collapsible Evidence & Thresholds */}
        <div className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas)">
          <button
            type="button"
            onClick={() => setEvidenceOpen((prev) => !prev)}
            aria-expanded={evidenceOpen}
            className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs font-medium text-(--lg-ink-primary) hover:bg-(--lg-surface-muted)"
          >
            <span>{t("inspectEvidenceToggle")}</span>
            {evidenceOpen ? (
              <ChevronUp className="h-3.5 w-3.5 text-(--lg-ink-muted)" strokeWidth={1.75} aria-hidden="true" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5 text-(--lg-ink-muted)" strokeWidth={1.75} aria-hidden="true" />
            )}
          </button>

          {evidenceOpen ? (
            <div className="min-w-0 space-y-3 overflow-x-auto border-t border-(--lg-border) px-3 py-2.5 text-xs">
              {is20mNative ? (
                <InlineAlert variant="info">{t("native20mDisclosure")}</InlineAlert>
              ) : null}

              <div className="grid min-w-0 grid-cols-1 gap-3 md:grid-cols-2">
                <div className="min-w-0 space-y-1">
                  <div className="text-[11px] font-semibold tracking-[0.03em] uppercase text-(--lg-ink-muted)">
                    {t("thresholdsHeading")}
                  </div>
                  <dl className="min-w-0 space-y-1">
                    {thresholdEntries.map(([k, v]) => (
                      <div key={k} className="flex min-w-0 items-baseline justify-between gap-2 text-[11px]">
                        <dt className="min-w-0 truncate text-(--lg-ink-secondary)">{k}</dt>
                        <dd className="tabular-data max-w-[55%] break-words text-right font-medium text-(--lg-ink-primary)">
                          {formatJsonValue(v)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </div>

                <div className="min-w-0 space-y-1">
                  <div className="text-[11px] font-semibold tracking-[0.03em] uppercase text-(--lg-ink-muted)">
                    {t("evidenceHeading")}
                  </div>
                  <dl className="min-w-0 space-y-1">
                    {evidenceEntries.map(([k, v]) => (
                      <div key={k} className="flex min-w-0 items-baseline justify-between gap-2 text-[11px]">
                        <dt className="min-w-0 truncate text-(--lg-ink-secondary)">{k}</dt>
                        <dd className="tabular-data max-w-[60%] truncate font-medium text-(--lg-ink-primary)">
                          {formatJsonValue(v)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </div>
              </div>

              <p className="break-words rounded-[6px] border border-(--lg-border) bg-(--lg-surface) px-2.5 py-2 text-[11px] leading-relaxed text-(--lg-ink-secondary)">
                {advisory.advisory_boundary_note}
              </p>
            </div>
          ) : null}
        </div>

        {actionError ? <InlineAlert variant="error">{actionError}</InlineAlert> : null}

        {/* Action Footer */}
        {canWrite ? (
          <div className="flex flex-wrap items-center gap-2 pt-0.5">
            {advisory.status === "open" || advisory.status === "acknowledged" ? (
              <Button
                type="button"
                variant="primary"
                size="sm"
                disabled={busyAction !== null}
                onClick={() => void handleConvertToTask()}
              >
                <ListPlus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                {busyAction === "convert" ? t("creatingTaskButton") : t("createTaskButton")}
              </Button>
            ) : null}

            {advisory.status === "open" ? (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={busyAction !== null}
                onClick={() => void runAdvisoryAction("acknowledge")}
              >
                <Check className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                {t("acknowledgeButton")}
              </Button>
            ) : null}

            {advisory.status === "open" || advisory.status === "acknowledged" ? (
              <>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={busyAction !== null}
                  onClick={() => void runAdvisoryAction("snooze", { snooze_days: 7 })}
                >
                  <Clock className="h-3.5 w-3.5 text-(--lg-ink-secondary)" strokeWidth={1.75} aria-hidden="true" />
                  {t("snooze7dButton")}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={busyAction !== null}
                  onClick={() => setDismissOpen(true)}
                >
                  <XCircle className="h-3.5 w-3.5 text-(--lg-destructive)" strokeWidth={1.75} aria-hidden="true" />
                  {t("dismissButton")}
                </Button>
              </>
            ) : (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={busyAction !== null}
                onClick={() => void runAdvisoryAction("reopen")}
              >
                <RotateCcw className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                {t("reopenButton")}
              </Button>
            )}
          </div>
        ) : null}
      </div>

      <ProvenanceStrip provenance={provenance} />

      <ConfirmDialog
        open={dismissOpen}
        onOpenChange={setDismissOpen}
        title={t("dismissDialogTitle")}
        description={t("dismissDialogBody")}
        confirmLabel={t("dismissButton")}
        variant="destructive"
        loading={busyAction === "dismiss"}
        onConfirm={() =>
          void runAdvisoryAction("dismiss", {
            dismissed_reason: dismissReason.trim() || null,
          })
        }
      >
        <div className="space-y-1.5">
          <label className="block text-xs font-medium text-(--lg-ink-primary)">
            {t("dismissReasonLabel")}
          </label>
          <Input
            type="text"
            maxLength={240}
            placeholder={t("dismissReasonPlaceholder")}
            value={dismissReason}
            onChange={(e) => setDismissReason(e.target.value)}
          />
        </div>
      </ConfirmDialog>
    </article>
  );
}
