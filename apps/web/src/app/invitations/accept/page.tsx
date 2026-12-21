// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { CheckCircle2, LogOut, ShieldCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import {
  apiClient,
  extractErrorMessage,
  type InvitationPreviewResponse,
} from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";
import { persistPostAuthNextPath } from "@/lib/auth/redirect";
import { useOptionalFarms, writeStoredFarmId } from "@/lib/workspace/farm-context";
import { LoamGridWordmark } from "@/components/brand/LoamGridWordmark";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Skeleton } from "@/components/ui/skeleton";
import { formatUtcTimestamp } from "@/lib/utils";

function AcceptInvitationInner() {
  const ti = useTranslations("invitations");
  const tf = useTranslations("farms");
  const router = useRouter();
  const searchParams = useSearchParams();
  const tokenParam = searchParams?.get("token")?.trim() ?? "";

  const { status: authStatus, user, logout } = useAuth();
  const farmCtx = useOptionalFarms();

  const [loading, setLoading] = React.useState(true);
  const [preview, setPreview] = React.useState<InvitationPreviewResponse | null>(null);
  const [notFound, setNotFound] = React.useState(false);
  const [loadError, setLoadError] = React.useState<string | null>(null);

  const [accepting, setAccepting] = React.useState(false);
  const [acceptError, setAcceptError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!tokenParam || authStatus === "loading") {
      return;
    }

    let cancelled = false;

    void apiClient
      .GET("/api/v1/invitations/preview", {
        params: { query: { token: tokenParam } },
      })
      .then((res) => {
        if (cancelled) return;
        if (res.data) {
          setPreview(res.data);
          setNotFound(false);
          setLoadError(null);
          setLoading(false);
          return;
        }
        if (res.response.status === 404) {
          setPreview(null);
          setNotFound(true);
          setLoadError(null);
          setLoading(false);
          return;
        }
        setPreview(null);
        setNotFound(false);
        setLoadError(extractErrorMessage(res.error, ti("acceptErrorFallback")));
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setPreview(null);
        setNotFound(false);
        setLoadError(extractErrorMessage(err, ti("acceptErrorFallback")));
        setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [tokenParam, authStatus, ti]);

  async function handleAccept() {
    if (!tokenParam) return;
    setAcceptError(null);
    setAccepting(true);
    try {
      const res = await apiClient.POST("/api/v1/invitations/accept", {
        body: { token: tokenParam },
      });
      if (res.data) {
        if (farmCtx) {
          await farmCtx.refreshFarms();
          farmCtx.selectFarm(res.data.farm_id);
        } else {
          writeStoredFarmId(res.data.farm_id);
        }
        router.replace(`/app/farms/${res.data.farm_id}`);
        return;
      }
      setAcceptError(extractErrorMessage(res.error, ti("acceptErrorFallback")));
    } catch (err) {
      setAcceptError(extractErrorMessage(err, ti("acceptErrorFallback")));
    } finally {
      setAccepting(false);
    }
  }

  const returnToInvitePath = `/invitations/accept?token=${encodeURIComponent(tokenParam)}`;
  const loginHref = `/login?next=${encodeURIComponent(returnToInvitePath)}`;
  const signupHref = `/signup?next=${encodeURIComponent(returnToInvitePath)}`;

  return (
    <div className="min-h-screen bg-(--lg-canvas) text-(--lg-ink-primary)">
      <header className="border-b border-(--lg-border) bg-(--lg-surface)">
        <div className="mx-auto flex h-14 max-w-4xl items-center justify-between px-4 sm:px-6">
          <Link
            href="/"
            className="rounded-[8px] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)"
          >
            <LoamGridWordmark markSize={28} />
          </Link>
          <Link
            href="/demo"
            className="text-xs font-medium text-(--lg-ink-secondary) hover:text-(--lg-ink-primary) hover:underline"
          >
            {tf("onboardingSecondaryCta")}
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-lg px-4 py-12 sm:px-6">
        <Card>
          <CardHeader>
            <div>
              <CardTitle>{ti("pageTitle")}</CardTitle>
              <p className="mt-0.5 text-xs text-(--lg-ink-secondary)">{ti("pageSubtitle")}</p>
            </div>
          </CardHeader>

          <CardContent className="space-y-4">
            {!tokenParam ? (
              <InlineAlert variant="warning" title={ti("missingTokenTitle")}>
                {ti("missingTokenBody")}
              </InlineAlert>
            ) : loading ? (
              <div role="status" aria-label={ti("loadingPreview")} className="space-y-3">
                <p className="text-xs text-(--lg-ink-muted)">{ti("loadingPreview")}</p>
                <Skeleton className="h-8 w-full" />
                <Skeleton className="h-20 w-full" />
              </div>
            ) : notFound ? (
              <InlineAlert variant="error" title={ti("notFoundTitle")}>
                {ti("notFoundBody")}
              </InlineAlert>
            ) : loadError ? (
              <InlineAlert variant="error">{loadError}</InlineAlert>
            ) : preview ? (
              <div className="space-y-4">
                <dl className="space-y-2.5 rounded-[12px] border border-(--lg-border) bg-(--lg-canvas) p-4 text-xs">
                  <div className="flex items-center justify-between gap-4">
                    <dt className="text-(--lg-ink-secondary)">{ti("farmLabel")}</dt>
                    <dd className="font-semibold text-(--lg-ink-primary)">{preview.farm_name}</dd>
                  </div>
                  <div className="flex items-center justify-between gap-4">
                    <dt className="text-(--lg-ink-secondary)">{ti("roleLabel")}</dt>
                    <dd>
                      <Badge variant="pine">
                        <ShieldCheck className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                        {tf(`roles.${preview.role}`)}
                      </Badge>
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-4">
                    <dt className="text-(--lg-ink-secondary)">{ti("invitedByLabel")}</dt>
                    <dd className="font-medium text-(--lg-ink-primary)">
                      {preview.inviter_display_name ?? ti("unknownInviter")}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-4">
                    <dt className="text-(--lg-ink-secondary)">{ti("invitedEmailLabel")}</dt>
                    <dd className="tabular-data font-medium text-(--lg-ink-primary)">
                      {preview.invited_email_masked}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-4">
                    <dt className="text-(--lg-ink-secondary)">{ti("expiresLabel")}</dt>
                    <dd className="tabular-data text-(--lg-ink-muted)">
                      {formatUtcTimestamp(preview.expires_at)}
                    </dd>
                  </div>
                </dl>

                {preview.status === "expired" ? (
                  <InlineAlert variant="warning">
                    {ti("expiredAlert", { date: formatUtcTimestamp(preview.expires_at) })}
                  </InlineAlert>
                ) : preview.status === "revoked" ? (
                  <InlineAlert variant="error">{ti("revokedAlert")}</InlineAlert>
                ) : preview.status === "accepted" ? (
                  <InlineAlert variant="info">{ti("acceptedAlert")}</InlineAlert>
                ) : authStatus !== "authenticated" ? (
                  <div className="space-y-3">
                    <p className="text-xs leading-relaxed text-(--lg-ink-secondary)">
                      {ti("signInPrompt", { maskedEmail: preview.invited_email_masked })}
                    </p>
                    <div className="flex flex-wrap items-center gap-3">
                      <Link
                        href={loginHref}
                        onClick={() => persistPostAuthNextPath(returnToInvitePath)}
                        className="inline-flex h-10 flex-1 items-center justify-center rounded-[8px] bg-(--lg-pine) px-4 text-sm font-medium text-(--lg-ink-inverse) transition-colors duration-150 hover:bg-(--lg-pine-hover)"
                      >
                        {ti("signInCta")}
                      </Link>
                      <Link
                        href={signupHref}
                        onClick={() => persistPostAuthNextPath(returnToInvitePath)}
                        className="inline-flex h-10 flex-1 items-center justify-center rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-4 text-sm font-medium text-(--lg-ink-primary) transition-colors duration-150 hover:bg-(--lg-surface-muted)"
                      >
                        {ti("createAccountCta")}
                      </Link>
                    </div>
                  </div>
                ) : preview.email_matches === false ? (
                  <div className="space-y-3">
                    <InlineAlert variant="warning" title={ti("emailMismatchTitle")}>
                      {ti("emailMismatchBody", {
                        maskedEmail: preview.invited_email_masked,
                        currentEmail: user?.email ?? "",
                      })}
                    </InlineAlert>
                    <Button
                      variant="secondary"
                      size="md"
                      className="w-full"
                      onClick={() => void logout()}
                    >
                      <LogOut className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
                      {ti("signOutButton")}
                    </Button>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {acceptError ? <InlineAlert variant="error">{acceptError}</InlineAlert> : null}
                    <Button
                      variant="primary"
                      size="lg"
                      className="w-full"
                      disabled={accepting}
                      onClick={() => void handleAccept()}
                    >
                      <CheckCircle2 className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
                      {accepting ? ti("acceptingButton") : ti("acceptButton")}
                    </Button>
                  </div>
                )}
              </div>
            ) : null}
          </CardContent>
        </Card>
      </main>
    </div>
  );
}

export default function AcceptInvitationPage() {
  return (
    <React.Suspense fallback={null}>
      <AcceptInvitationInner />
    </React.Suspense>
  );
}
