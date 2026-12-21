// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { apiClient, extractErrorMessage } from "@/lib/api/client";
import { readPostAuthNextPath, sanitizeNextPath } from "@/lib/auth/redirect";
import { SplitAuthLayout } from "@/components/auth/SplitAuthLayout";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

function VerifyEmailInner() {
  const t = useTranslations("auth");
  const searchParams = useSearchParams();
  const tokenParam = searchParams?.get("token")?.trim() ?? "";
  const queryNext = searchParams?.get("next");
  const storedNext = React.useSyncExternalStore(
    () => () => {},
    () => readPostAuthNextPath(null, "/app"),
    () => "/app",
  );
  const nextPath = queryNext ? sanitizeNextPath(queryNext, "/app") : storedNext;

  const loginHref =
    nextPath !== "/app" ? `/login?next=${encodeURIComponent(nextPath)}` : "/login";

  const inFlightRef = React.useRef(false);
  const [verifyState, setVerifyState] = React.useState<
    "idle" | "verifying" | "verified" | "error"
  >("idle");
  const [verifyMessage, setVerifyMessage] = React.useState<string | null>(null);

  const [resendEmail, setResendEmail] = React.useState("");
  const [resending, setResending] = React.useState(false);
  const [resendMessage, setResendMessage] = React.useState<string | null>(null);
  const [resendError, setResendError] = React.useState<string | null>(null);

  async function handleConfirmVerification() {
    if (!tokenParam || inFlightRef.current || verifyState === "verified") {
      return;
    }
    inFlightRef.current = true;
    setVerifyState("verifying");
    setVerifyMessage(null);

    try {
      const res = await apiClient.POST("/api/v1/auth/verify", {
        body: { token: tokenParam },
      });
      if (res.data) {
        setVerifyState("verified");
        setVerifyMessage(res.data.message);
        return;
      }
      setVerifyState("error");
      setVerifyMessage(extractErrorMessage(res.error, t("genericRequestError")));
    } catch (err) {
      setVerifyState("error");
      setVerifyMessage(extractErrorMessage(err, t("genericRequestError")));
    } finally {
      inFlightRef.current = false;
    }
  }

  async function handleResend(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setResendMessage(null);
    setResendError(null);
    setResending(true);

    try {
      const res = await apiClient.POST("/api/v1/auth/resend-verification", {
        body: { email: resendEmail.trim() },
      });
      if (res.data) {
        setResendMessage(res.data.message);
        return;
      }
      setResendError(extractErrorMessage(res.error, t("genericRequestError")));
    } catch (err) {
      setResendError(extractErrorMessage(err, t("genericRequestError")));
    } finally {
      setResending(false);
    }
  }

  return (
    <SplitAuthLayout title={t("verifyTitle")} subtitle={t("verifySubtitle")}>
      {tokenParam && (verifyState === "idle" || verifyState === "verifying") ? (
        <div className="space-y-4 rounded-[12px] border border-(--lg-border) bg-(--lg-canvas) p-4">
          <p className="text-sm leading-relaxed text-(--lg-ink-secondary)">
            {t("verifyConfirmPrompt")}
          </p>
          <Button
            type="button"
            variant="primary"
            size="lg"
            className="w-full"
            onClick={() => void handleConfirmVerification()}
            disabled={verifyState === "verifying"}
          >
            {verifyState === "verifying" ? t("verifyingStatus") : t("verifyConfirmButton")}
          </Button>
        </div>
      ) : null}

      {verifyState === "verified" ? (
        <div className="space-y-4">
          <InlineAlert variant="success" title={t("verifySuccessTitle")}>
            {verifyMessage}
          </InlineAlert>
          <Link
            href={loginHref}
            className="inline-flex h-11 w-full items-center justify-center rounded-[8px] bg-(--lg-pine) px-5 text-sm font-medium text-(--lg-ink-inverse) transition-colors duration-150 hover:bg-(--lg-pine-hover)"
          >
            {t("verifySuccessCta")}
          </Link>
        </div>
      ) : null}

      {verifyState === "error" ? (
        <InlineAlert variant="error" title={t("verifyFailedTitle")}>
          {verifyMessage}
        </InlineAlert>
      ) : null}

      {verifyState !== "verified" ? (
        <div className="space-y-4 border-t border-(--lg-border) pt-4">
          <h2 className="text-sm font-semibold text-(--lg-ink-primary)">
            {t("resendHeading")}
          </h2>

          {resendMessage ? <InlineAlert variant="success">{resendMessage}</InlineAlert> : null}
          {resendError ? <InlineAlert variant="warning">{resendError}</InlineAlert> : null}

          <form onSubmit={(e) => void handleResend(e)} className="space-y-4">
            <FormField label={t("emailLabel")} required>
              <Input
                type="email"
                autoComplete="email"
                required
                placeholder={t("emailPlaceholder")}
                value={resendEmail}
                onChange={(e) => setResendEmail(e.target.value)}
                disabled={resending}
              />
            </FormField>

            <Button
              type="submit"
              variant={tokenParam ? "secondary" : "primary"}
              size="lg"
              className="w-full"
              disabled={resending}
            >
              {resending ? t("resendSubmitting") : t("resendSubmit")}
            </Button>
          </form>

          <p className="text-center text-xs text-(--lg-ink-secondary)">
            <Link href={loginHref} className="font-semibold text-(--lg-pine) hover:underline">
              {t("backToSignIn")}
            </Link>
          </p>
        </div>
      ) : null}
    </SplitAuthLayout>
  );
}

export default function VerifyEmailPage() {
  return (
    <React.Suspense fallback={null}>
      <VerifyEmailInner />
    </React.Suspense>
  );
}
