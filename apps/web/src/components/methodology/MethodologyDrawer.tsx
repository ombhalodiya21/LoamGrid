// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { BookOpen, ExternalLink, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { apiClient, extractErrorMessage } from "@/lib/api/client";
import type { components } from "@/lib/api/generated";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { DataPanel, type DataPanelStatus } from "@/components/epistemic/DataPanel";

type MethodologyResponse = components["schemas"]["MethodologyResponse"];
type ErrorEnvelope = components["schemas"]["ErrorEnvelope"];

interface FetchState {
  status: DataPanelStatus;
  data: MethodologyResponse | null;
  errorMessage: string | null;
  requestId: string | null;
}

interface MethodologyFallbacks {
  serviceUnavailable: string;
  fetchError: string;
  controlPlaneUnavailable: string;
}

interface MethodologyContextValue {
  isOpen: boolean;
  initialFormulaId: string | null;
  openMethodology: (formulaId?: string) => void;
  closeMethodology: () => void;
  refreshMethodology: () => Promise<void>;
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
  const editableAncestor = target.closest("[contenteditable]");
  if (
    editableAncestor &&
    editableAncestor.getAttribute("contenteditable") !== "false"
  ) {
    return true;
  }
  return false;
}

function hasOtherOpenModalDialog(target: EventTarget | null): boolean {
  const nonMethodologyDialogSelector =
    '[role="dialog"]:not([data-methodology-drawer="true"]), [role="alertdialog"], dialog[open], [aria-modal="true"]:not([data-methodology-drawer="true"])';
  if (target instanceof Element && target.closest(nonMethodologyDialogSelector)) {
    return true;
  }
  if (typeof document !== "undefined") {
    return document.querySelector(nonMethodologyDialogSelector) !== null;
  }
  return false;
}

async function fetchMethodologyData(
  fallbacks: MethodologyFallbacks,
): Promise<FetchState> {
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
        errorMessage: extractErrorMessage(res.error, fallbacks.serviceUnavailable),
        requestId: null,
      };
    }

    const errObj = res.error as Partial<ErrorEnvelope> | undefined;
    return {
      status: "error",
      data: null,
      errorMessage: extractErrorMessage(res.error, fallbacks.fetchError),
      requestId: errObj?.error?.request_id ?? null,
    };
  } catch (err) {
    return {
      status: "provider_unavailable",
      data: null,
      errorMessage: extractErrorMessage(err, fallbacks.controlPlaneUnavailable),
      requestId: null,
    };
  }
}

export function MethodologyProvider({ children }: { children: React.ReactNode }) {
  const t = useTranslations("methodology");
  const [isOpen, setIsOpen] = React.useState(false);
  const [initialFormulaId, setInitialFormulaId] = React.useState<string | null>(null);
  const [fetchState, setFetchState] = React.useState<FetchState>({
    status: "loading",
    data: null,
    errorMessage: null,
    requestId: null,
  });

  const cachedDataRef = React.useRef<MethodologyResponse | null>(null);
  const inFlightRef = React.useRef<Promise<void> | null>(null);
  const mountedRef = React.useRef(true);

  React.useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const fallbacks = React.useMemo<MethodologyFallbacks>(
    () => ({
      serviceUnavailable: t("serviceUnavailableFallback"),
      fetchError: t("fetchErrorFallback"),
      controlPlaneUnavailable: t("controlPlaneUnavailableFallback"),
    }),
    [t],
  );

  const loadMethodology = React.useCallback(
    async (force = false) => {
      if (!force && cachedDataRef.current !== null) {
        return;
      }
      if (inFlightRef.current && !force) {
        return inFlightRef.current;
      }

      if (force && mountedRef.current) {
        setFetchState((prev) => ({
          ...prev,
          status: "loading",
          errorMessage: null,
        }));
      }

      const request = fetchMethodologyData(fallbacks).then((next) => {
        cachedDataRef.current = next.data;
        if (mountedRef.current) {
          setFetchState(next);
        }
      });

      inFlightRef.current = request.finally(() => {
        if (inFlightRef.current === request) {
          inFlightRef.current = null;
        }
      });

      return inFlightRef.current;
    },
    [fallbacks],
  );

  const refreshMethodology = React.useCallback(async () => {
    await loadMethodology(true);
  }, [loadMethodology]);

  const openMethodology = React.useCallback((formulaId?: string) => {
    setInitialFormulaId(formulaId ?? null);
    setIsOpen(true);
  }, []);

  const closeMethodology = React.useCallback(() => {
    setIsOpen(false);
  }, []);

  React.useEffect(() => {
    if (!isOpen) return;
    if (cachedDataRef.current !== null) return;
    void loadMethodology(false);
  }, [isOpen, loadMethodology]);

  React.useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.repeat || event.metaKey || event.ctrlKey || event.altKey) return;
      if (isEditableTarget(event.target)) return;
      if (hasOtherOpenModalDialog(event.target)) return;
      if (event.key === "m" || event.key === "M") {
        event.preventDefault();
        setIsOpen((prev) => !prev);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  const value = React.useMemo(
    () => ({
      isOpen,
      initialFormulaId,
      openMethodology,
      closeMethodology,
      refreshMethodology,
    }),
    [isOpen, initialFormulaId, openMethodology, closeMethodology, refreshMethodology],
  );

  return (
    <MethodologyContext.Provider value={value}>
      {children}
      <MethodologyDrawer
        open={isOpen}
        onOpenChange={setIsOpen}
        initialFormulaId={initialFormulaId}
        fetchState={fetchState}
        onRefresh={refreshMethodology}
      />
    </MethodologyContext.Provider>
  );
}

export function MethodologyDrawer({
  open,
  onOpenChange,
  initialFormulaId,
  fetchState,
  onRefresh,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialFormulaId: string | null;
  fetchState: FetchState;
  onRefresh: () => Promise<void>;
}) {
  const t = useTranslations("methodology");
  const tc = useTranslations("common");

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        data-methodology-drawer="true"
        closeLabel={tc("close")}
        className="overflow-hidden"
      >
        <SheetHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2">
              <BookOpen className="h-4 w-4 shrink-0 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
              <SheetTitle>{t("title")}</SheetTitle>
            </div>
            <div className="flex items-center gap-2">
              <Link
                href="/methodology"
                onClick={() => onOpenChange(false)}
                className="inline-flex h-8 items-center gap-1.5 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-2.5 text-xs font-medium text-(--lg-pine) transition-colors duration-150 hover:bg-(--lg-surface-muted)"
              >
                <span>{t("openFullReferenceLink")}</span>
                <ExternalLink className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
              </Link>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void onRefresh()}
                disabled={fetchState.status === "loading"}
              >
                <RefreshCw
                  className={cn("h-3.5 w-3.5", fetchState.status === "loading" ? "animate-spin" : "")}
                  strokeWidth={1.75}
                  aria-hidden="true"
                />
                {tc("refresh")}
              </Button>
            </div>
          </div>
          <SheetDescription>{t("subtitle")}</SheetDescription>
        </SheetHeader>

        <div className="min-w-0 flex-1 space-y-5 overflow-y-auto px-6 py-5">
          <div className="space-y-2 rounded-[12px] border border-(--lg-border) bg-(--lg-canvas) p-3.5 text-xs text-(--lg-ink-secondary)">
            <p className="break-words [overflow-wrap:anywhere]">{t("ndmiVsNdwiNote")}</p>
            <p className="border-t border-(--lg-border) pt-2 break-words [overflow-wrap:anywhere]">
              {t("redEdgeNote")}
            </p>
          </div>

          <DataPanel
            status={fetchState.status}
            errorMessage={fetchState.errorMessage}
            requestId={fetchState.requestId}
            onRetry={() => void onRefresh()}
            loadingSkeletonCount={5}
          >
            {fetchState.data ? (
              <div className="min-w-0 space-y-6">
                <section aria-labelledby="methodology-formulas-heading" className="min-w-0 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <h3
                      id="methodology-formulas-heading"
                      className="font-display text-sm font-semibold text-(--lg-ink-primary)"
                    >
                      {t("formulasHeading")}
                    </h3>
                    <span className="tabular-data text-xs text-(--lg-ink-muted)">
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
                            "min-w-0 max-w-full rounded-[12px] border bg-(--lg-surface) p-4",
                            isHighlighted
                              ? "border-(--lg-meadow) bg-(--lg-pine-soft)/35"
                              : "border-(--lg-border)",
                          )}
                        >
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div className="min-w-0">
                              <h4 className="break-words [overflow-wrap:anywhere] text-sm font-semibold text-(--lg-ink-primary)">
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

                          <pre className="tabular-data mt-3 max-w-full overflow-x-auto rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3 py-2 text-xs text-(--lg-ink-primary)">
                            {formula.formula}
                          </pre>

                          {formula.resampling_note ? (
                            <p className="mt-2 break-words [overflow-wrap:anywhere] text-xs text-(--lg-ink-secondary)">
                              {formula.resampling_note}
                            </p>
                          ) : null}

                          {formula.assumptions && formula.assumptions.length > 0 ? (
                            <div className="mt-2">
                              <div className="text-[11px] font-semibold uppercase tracking-[0.04em] text-(--lg-ink-muted)">
                                {t("assumptionsHeading")}
                              </div>
                              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-(--lg-ink-secondary)">
                                {formula.assumptions.map((item) => (
                                  <li key={item} className="break-words [overflow-wrap:anywhere]">
                                    {item}
                                  </li>
                                ))}
                              </ul>
                            </div>
                          ) : null}

                          {formula.limitations && formula.limitations.length > 0 ? (
                            <div className="mt-2">
                              <div className="text-[11px] font-semibold uppercase tracking-[0.04em] text-(--lg-ink-muted)">
                                {t("limitationsHeading")}
                              </div>
                              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-(--lg-ink-muted)">
                                {formula.limitations.map((item) => (
                                  <li key={item} className="break-words [overflow-wrap:anywhere]">
                                    {item}
                                  </li>
                                ))}
                              </ul>
                            </div>
                          ) : null}
                        </article>
                      );
                    })}
                  </div>
                </section>

                <section aria-labelledby="methodology-attributions-heading" className="min-w-0 space-y-3">
                  <h3
                    id="methodology-attributions-heading"
                    className="font-display text-sm font-semibold text-(--lg-ink-primary)"
                  >
                    {t("attributionsHeading")}
                  </h3>
                  <div className="divide-y divide-(--lg-border) rounded-[12px] border border-(--lg-border) bg-(--lg-surface)">
                    {fetchState.data.attributions.map((attr) => (
                      <div key={attr.provider} className="min-w-0 p-3.5 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="min-w-0 break-words [overflow-wrap:anywhere] font-semibold text-(--lg-ink-primary)">
                            {attr.provider}
                          </span>
                          <Badge variant="neutral">{attr.license}</Badge>
                        </div>
                        <p className="mt-1 break-words [overflow-wrap:anywhere] text-(--lg-ink-secondary)">
                          {attr.attribution}
                        </p>
                        <p className="mt-1 break-words [overflow-wrap:anywhere] text-[11px] text-(--lg-ink-muted)">
                          {attr.terms_note}
                        </p>
                      </div>
                    ))}
                  </div>
                </section>

                <p className="break-words [overflow-wrap:anywhere] rounded-[12px] border border-(--lg-border) bg-(--lg-canvas) p-3.5 text-xs leading-relaxed text-(--lg-ink-secondary)">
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
