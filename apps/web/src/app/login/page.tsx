// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { apiClient, extractErrorMessage } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-context";
import { clearPostAuthNextPath, readPostAuthNextPath, sanitizeNextPath } from "@/lib/auth/redirect";
import { SplitAuthLayout } from "@/components/auth/SplitAuthLayout";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";
import { PasswordInput } from "@/components/ui/password-input";

function LoginFormInner() {
  const t = useTranslations("auth");
  const router = useRouter();
  const searchParams = useSearchParams();
  const { login } = useAuth();

  const queryNext = searchParams?.get("next");
  const storedNext = React.useSyncExternalStore(
    () => () => {},
    () => readPostAuthNextPath(null, "/app"),
    () => "/app",
  );
  const nextPath = queryNext ? sanitizeNextPath(queryNext, "/app") : storedNext;

  const signupHref =
    nextPath !== "/app" ? `/signup?next=${encodeURIComponent(nextPath)}` : "/signup";

  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [errorVariant, setErrorVariant] = React.useState<"error" | "warning">("error");
  const [unverifiedEmail, setUnverifiedEmail] = React.useState<string | null>(null);
  const [resending, setResending] = React.useState(false);
  const [resendStatus, setResendStatus] = React.useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMsg(null);
    setUnverifiedEmail(null);
    setResendStatus(null);
    setSubmitting(true);

    const result = await login(email.trim(), password);
    setSubmitting(false);

    if (result.ok) {
      clearPostAuthNextPath();
      router.replace(nextPath);
      return;
    }

    if (result.code === "email_not_verified" || result.status === 403) {
      setErrorVariant("warning");
      setUnverifiedEmail(email.trim());
      setErrorMsg(result.message ?? t("unverifiedTitle"));
      return;
    }

    if (result.code === "rate_limited" || result.status === 429) {
      setErrorVariant("warning");
      setErrorMsg(result.message ?? t("genericRequestError"));
      return;
    }

    setErrorVariant("error");
    setErrorMsg(result.message ?? t("genericRequestError"));
  }

  async function handleResendVerification() {
    if (!unverifiedEmail) return;
    setResending(true);
    setResendStatus(null);
    try {
      const res = await apiClient.POST("/api/v1/auth/resend-verification", {
        body: { email: unverifiedEmail },
      });
      if (res.data) {
        setResendStatus(res.data.message);
      } else {
        setErrorVariant("warning");
        setErrorMsg(extractErrorMessage(res.error, t("genericRequestError")));
      }
    } catch (err) {
      setErrorVariant("warning");
      setErrorMsg(extractErrorMessage(err, t("genericRequestError")));
    } finally {
      setResending(false);
    }
  }

  return (
    <SplitAuthLayout title={t("loginTitle")} subtitle={t("loginSubtitle")}>
      {errorMsg ? (
        <InlineAlert
          variant={errorVariant}
          title={unverifiedEmail ? t("unverifiedTitle") : undefined}
        >
          <p>{errorMsg}</p>
          {unverifiedEmail ? (
            <div className="mt-2.5 flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void handleResendVerification()}
                disabled={resending}
              >
                {resending ? t("resendSubmitting") : t("resendVerificationButton")}
              </Button>
            </div>
          ) : null}
        </InlineAlert>
      ) : null}

      {resendStatus ? (
        <InlineAlert variant="success">{resendStatus}</InlineAlert>
      ) : null}

      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
        <FormField label={t("emailLabel")} required>
          <Input
            type="email"
            autoComplete="email"
            required
            placeholder={t("emailPlaceholder")}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            disabled={submitting}
          />
        </FormField>

        <FormField label={t("passwordLabel")} required>
          <PasswordInput
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            disabled={submitting}
          />
        </FormField>

        <div className="flex items-center justify-end">
          <Link
            href="/forgot-password"
            className="text-xs font-medium text-(--lg-pine) hover:underline"
          >
            {t("forgotPasswordLink")}
          </Link>
        </div>

        <Button
          type="submit"
          variant="primary"
          size="lg"
          className="w-full"
          disabled={submitting}
        >
          {submitting ? t("loginSubmitting") : t("loginSubmit")}
        </Button>
      </form>

      <p className="text-center text-xs text-(--lg-ink-secondary)">
        {t("noAccountPrompt")}{" "}
        <Link href={signupHref} className="font-semibold text-(--lg-pine) hover:underline">
          {t("createAccountLink")}
        </Link>
      </p>
    </SplitAuthLayout>
  );
}

export default function LoginPage() {
  return (
    <React.Suspense fallback={null}>
      <LoginFormInner />
    </React.Suspense>
  );
}
