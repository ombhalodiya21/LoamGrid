// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { apiClient, extractErrorMessage } from "@/lib/api/client";
import {
  broadcastAuthCleared,
  setInMemoryAccessToken,
  setSessionHintCookie,
} from "@/lib/auth/token-store";
import { SplitAuthLayout } from "@/components/auth/SplitAuthLayout";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { PasswordInput } from "@/components/ui/password-input";

function ResetPasswordInner() {
  const t = useTranslations("auth");
  const searchParams = useSearchParams();
  const tokenParam = searchParams?.get("token")?.trim() ?? "";

  const [newPassword, setNewPassword] = React.useState("");
  const [confirmPassword, setConfirmPassword] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [successMsg, setSuccessMsg] = React.useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMsg(null);

    if (!tokenParam) {
      setErrorMsg(t("resetMissingToken"));
      return;
    }
    if (newPassword.length < 10) {
      setErrorMsg(t("passwordHint"));
      return;
    }
    if (newPassword !== confirmPassword) {
      setErrorMsg(t("passwordMismatchError"));
      return;
    }

    setSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/auth/password/reset", {
        body: {
          token: tokenParam,
          new_password: newPassword,
        },
      });
      if (res.data) {
        setInMemoryAccessToken(null);
        setSessionHintCookie(false);
        broadcastAuthCleared("password_reset");
        setSuccessMsg(res.data.message);
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, t("genericRequestError")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, t("genericRequestError")));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <SplitAuthLayout title={t("resetTitle")} subtitle={t("resetSubtitle")}>
      {successMsg ? (
        <div className="space-y-4">
          <InlineAlert variant="success" title={t("resetSuccessTitle")}>
            {successMsg}
          </InlineAlert>
          <Link
            href="/login"
            className="inline-flex h-11 w-full items-center justify-center rounded-[8px] bg-[var(--lg-pine)] px-5 text-sm font-medium text-[var(--lg-ink-inverse)] transition-colors duration-150 hover:bg-[var(--lg-pine-hover)]"
          >
            {t("verifySuccessCta")}
          </Link>
        </div>
      ) : (
        <>
          {!tokenParam ? <InlineAlert variant="warning">{t("resetMissingToken")}</InlineAlert> : null}
          {errorMsg ? <InlineAlert variant="error">{errorMsg}</InlineAlert> : null}

          <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
            <FormField label={t("newPasswordLabel")} required hint={t("passwordHint")}>
              <PasswordInput
                autoComplete="new-password"
                required
                minLength={10}
                maxLength={128}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                disabled={submitting || !tokenParam}
              />
            </FormField>

            <FormField label={t("confirmPasswordLabel")} required>
              <PasswordInput
                autoComplete="new-password"
                required
                minLength={10}
                maxLength={128}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                disabled={submitting || !tokenParam}
              />
            </FormField>

            <Button
              type="submit"
              variant="primary"
              size="lg"
              className="w-full"
              disabled={submitting || !tokenParam}
            >
              {submitting ? t("resetSubmitting") : t("resetSubmit")}
            </Button>
          </form>

          <p className="text-center text-xs text-[var(--lg-ink-secondary)]">
            <Link href="/login" className="font-semibold text-[var(--lg-pine)] hover:underline">
              {t("backToSignIn")}
            </Link>
          </p>
        </>
      )}
    </SplitAuthLayout>
  );
}

export default function ResetPasswordPage() {
  return (
    <React.Suspense fallback={null}>
      <ResetPasswordInner />
    </React.Suspense>
  );
}
