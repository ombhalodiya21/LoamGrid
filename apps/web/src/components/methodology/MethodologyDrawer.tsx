// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import { BookOpen } from "lucide-react";
import { useTranslations } from "next-intl";
import { apiClient, extractErrorMessage } from "@/lib/api/client";
import type { MethodologyResponse } from "@/lib/api/provenance";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";

interface MethodologyContextValue {
  isOpen: boolean;
  initialFormulaId: string | null;
  openMethodology: (formulaId?: string) => void;
  closeMethodology: () => void;
}

const MethodologyContext = React.createContext<MethodologyContextValue | null>(null);

export function useMethodology(): MethodologyContextValue {
  const ctx = React.useContext(MethodologyContext);
  if (!ctx) {
    throw new Error("useMethodology must be used within a MethodologyProvider.");
  }
  return ctx;
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  const tag = target.tagName.toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") {
    return true;
  }
  if (target instanceof HTMLElement && target.isContentEditable) {
    return true;
  }
  return target.closest('[contenteditable="true"]') !== null;
}

export function MethodologyProvider({ children }: { children: React.ReactNode }) {
  const [isOpen, setIsOpen] = React.useState(false);
  const [initialFormulaId, setInitialFormulaId] = React.useState<string | null>(null);

  const openMethodology = React.useCallback((formulaId?: string) => {
    setInitialFormulaId(formulaId ?? null);
    setIsOpen(true);
  }, []);

  const closeMethodology = React.useCallback(() => {
    setIsOpen(false);
  }, []);

  React.useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (isEditableTarget(event.target)) return;
      if (event.key === "m" || event.key === "M") {
        event.preventDefault();
        setIsOpen((prev) => !prev);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  const value = React.useMemo(
    () => ({ isOpen, initialFormulaId, openMethodology, closeMethodology }),
    [isOpen, initialFormulaId, openMethodology, closeMethodology],
  );

  return (
    <MethodologyContext.Provider value={value}>
      {children}
      <MethodologyDrawer
        open={isOpen}
        onOpenChange={setIsOpen}
        initialFormulaId={initialFormulaId}
      />
    </MethodologyContext.Provider>
  );
}

interface FetchState {
  status: DataPanelStatus;
  data: MethodologyResponse | null;
  errorMessage: string | null;
  requestId: string | null;
}

async function fetchMethodologyData(): Promise<FetchState> {
  try {
    const res = await apiClient.GET("/api/v1/methodology");
    if (res.data) {
      return {
        status: "ready",
        data: res.data,
        errorMessage: null,
        requestId: res.data.request_id,
      };
    }

    const httpStatus = res.response.status;
    if (httpStatus === 503) {
      return {
        status: "provider_unavailable",
        data: null,
        errorMessage: extractErrorMessage(res.error, "Methodology service unavailable."),
        requestId: null,
      };
    }

    const errObj = res.error as { error?: { request_id?: string } } | undefined;
    return {
      status: "error",
      data: null,
      errorMessage: extractErrorMessage(res.error, "Unable to fetch methodology registry."),
      requestId: errObj?.error?.request_id ?? null,
    };
  } catch (err) {
    return {
      status: "provider_unavailable",
      data: null,
      errorMessage: extractErrorMessage(err, "Control plane unavailable."),
      requestId: null,
    };
  }
}

export function MethodologyDrawer({
  open,
  onOpenChange,
  initialFormulaId,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialFormulaId: string | null;
}) {
  const t = useTranslations("methodology");
  const tc = useTranslations("common");
  const [fetchState, setFetchState] = React.useState<FetchState>({
    status: "loading",
    data: null,
    errorMessage: null,
    requestId: null,
  });

  const reload = React.useCallback(async () => {
    setFetchState((prev) => ({ ...prev, status: "loading", errorMessage: null }));
    const next = await fetchMethodologyData();
    setFetchState(next);
  }, []);

  React.useEffect(() => {
    if (!open) return;
    let cancelled = false;
    void fetchMethodologyData().then((next) => {
      if (!cancelled) {
        setFetchState(next);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [open]);

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent closeLabel={tc("close")} className="overflow-hidden">
        <SheetHeader>
          <div className="flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-[var(--lg-pine)]" strokeWidth={1.75} aria-hidden="true" />
            <SheetTitle>{t("title")}</SheetTitle>
          </div>
          <SheetDescription>{t("subtitle")}</SheetDescription>
        </SheetHeader>

        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          <div className="space-y-2 rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-3.5 text-xs text-[var(--lg-ink-secondary)]">
            <p>{t("ndmiVsNdwiNote")}</p>
            <p className="border-t border-[var(--lg-border)] pt-2">{t("redEdgeNote")}</p>
          </div>

          <DataPanel
            status={fetchState.status}
            errorMessage={fetchState.errorMessage}
            requestId={fetchState.requestId}
            onRetry={() => void reload()}
            loadingSkeletonCount={5}
          >
            {fetchState.data ? (
              <div className="space-y-6">
                <section aria-labelledby="methodology-formulas-heading" className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h3
                      id="methodology-formulas-heading"
                      className="font-[family-name:var(--font-display)] text-sm font-semibold text-[var(--lg-ink-primary)]"
                    >
                      {t("formulasHeading")}
                    </h3>
                    <span className="tabular-data text-xs text-[var(--lg-ink-muted)]">
                      {fetchState.data.formulas.length}
                    </span>
                  </div>

                  <div className="space-y-3">
                    {fetchState.data.formulas.map((formula) => {
                      const isHighlighted = initialFormulaId === formula.id;
                      return (
                        <article
                          key={formula.id}
                          className={cn(
                            "rounded-[12px] border bg-[var(--lg-surface)] p-4",
                            isHighlighted
                              ? "border-[var(--lg-meadow)] bg-[var(--lg-pine-soft)]/35"
                              : "border-[var(--lg-border)]",
                          )}
                        >
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div>
                              <h4 className="text-sm font-semibold text-[var(--lg-ink-primary)]">
                                {formula.name}
                              </h4>
                              <div className="mt-1 flex flex-wrap items-center gap-1.5">
                                <Badge variant="neutral">
                                  <span className="tabular-data">{formula.method_version}</span>
                                </Badge>
                                <Badge variant="neutral">
                                  <span className="tabular-data">{formula.data_kind}</span>
                                </Badge>
                                {formula.native_resolution_m !== null &&
                                formula.native_resolution_m !== undefined ? (
                                  <Badge variant="pine">
                                    <span className="tabular-data">
                                      {t("resolutionPrefix")} {formula.native_resolution_m} m
                                    </span>
                                  </Badge>
                                ) : null}
                              </div>
                            </div>
                          </div>

                          <pre className="tabular-data mt-3 overflow-x-auto rounded-[8px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] px-3 py-2 text-xs text-[var(--lg-ink-primary)]">
                            {formula.formula}
                          </pre>

                          {formula.resampling_note ? (
                            <p className="mt-2 text-xs text-[var(--lg-ink-secondary)]">
                              {formula.resampling_note}
                            </p>
                          ) : null}

                          {formula.assumptions && formula.assumptions.length > 0 ? (
                            <div className="mt-2">
                              <div className="text-[11px] font-semibold uppercase tracking-[0.04em] text-[var(--lg-ink-muted)]">
                                {t("assumptionsHeading")}
                              </div>
                              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-[var(--lg-ink-secondary)]">
                                {formula.assumptions.map((item) => (
                                  <li key={item}>{item}</li>
                                ))}
                              </ul>
                            </div>
                          ) : null}

                          {formula.limitations && formula.limitations.length > 0 ? (
                            <div className="mt-2">
                              <div className="text-[11px] font-semibold uppercase tracking-[0.04em] text-[var(--lg-ink-muted)]">
                                {t("limitationsHeading")}
                              </div>
                              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-[var(--lg-ink-muted)]">
                                {formula.limitations.map((item) => (
                                  <li key={item}>{item}</li>
                                ))}
                              </ul>
                            </div>
                          ) : null}
                        </article>
                      );
                    })}
                  </div>
                </section>

                <section aria-labelledby="methodology-attributions-heading" className="space-y-3">
                  <h3
                    id="methodology-attributions-heading"
                    className="font-[family-name:var(--font-display)] text-sm font-semibold text-[var(--lg-ink-primary)]"
                  >
                    {t("attributionsHeading")}
                  </h3>
                  <div className="divide-y divide-[var(--lg-border)] rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-surface)]">
                    {fetchState.data.attributions.map((attr) => (
                      <div key={attr.provider} className="p-3.5 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-semibold text-[var(--lg-ink-primary)]">
                            {attr.provider}
                          </span>
                          <Badge variant="neutral">{attr.license}</Badge>
                        </div>
                        <p className="mt-1 text-[var(--lg-ink-secondary)]">{attr.attribution}</p>
                        <p className="mt-1 text-[11px] text-[var(--lg-ink-muted)]">
                          {attr.terms_note}
                        </p>
                      </div>
                    ))}
                  </div>
                </section>

                <p className="rounded-[12px] border border-[var(--lg-border)] bg-[var(--lg-canvas)] p-3.5 text-xs leading-relaxed text-[var(--lg-ink-secondary)]">
                  {fetchState.data.advisory_boundary}
                </p>
              </div>
            ) : null}
          </DataPanel>
        </div>
      </SheetContent>
    </Sheet>
  );
}
