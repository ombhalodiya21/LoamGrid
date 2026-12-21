// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { apiClient, extractErrorMessage } from "@/lib/api/client";
import { persistPostAuthNextPath, readPostAuthNextPath } from "@/lib/auth/redirect";
import { SplitAuthLayout } from "@/components/auth/SplitAuthLayout";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";
import { PasswordInput } from "@/components/ui/password-input";

function SignupFormInner() {
  const t = useTranslations("auth");
  const searchParams = useSearchParams();

  const queryNext = searchParams?.get("next");
  const nextPath = React.useMemo(
    () => readPostAuthNextPath(queryNext, "/app"),
    [queryNext],
  );
  React.useEffect(() => {
    if (queryNext) {
      persistPostAuthNextPath(nextPath);
    }
  }, [queryNext, nextPath]);

  const loginHref =
    nextPath !== "/app" ? `/login?next=${encodeURIComponent(nextPath)}` : "/login";
  const verifyHref =
    nextPath !== "/app"
      ? `/verify-email?next=${encodeURIComponent(nextPath)}`
      : "/verify-email";

  const [displayName, setDisplayName] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [registeredEmail, setRegisteredEmail] = React.useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMsg(null);

    if (password.length < 10) {
      setErrorMsg(t("passwordHint"));
      return;
    }

    setSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/auth/register", {
        body: {
          display_name: displayName.trim(),
          email: email.trim(),
          password,
        },
      });
      if (res.data) {
        setRegisteredEmail(res.data.email);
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
    <SplitAuthLayout title={t("signupTitle")} subtitle={t("signupSubtitle")}>
      {registeredEmail ? (
        <div className="space-y-4">
          <InlineAlert variant="success" title={t("signupSuccessTitle")}>
            <p>{t("signupSuccessBody", { email: registeredEmail })}</p>
          </InlineAlert>
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <Link
              href={verifyHref}
              className="text-xs font-medium text-(--lg-pine) hover:underline"
            >
              {t("goToVerifyLink")}
            </Link>
            <Link
              href={loginHref}
              className="inline-flex h-9 items-center rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-4 text-xs font-medium text-(--lg-ink-primary) hover:bg-(--lg-surface-muted)"
            >
              {t("signInLink")}
            </Link>
          </div>
        </div>
      ) : (
        <>
          {errorMsg ? <InlineAlert variant="error">{errorMsg}</InlineAlert> : null}

          <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
            <FormField label={t("displayNameLabel")} required>
              <Input
                type="text"
                autoComplete="name"
                required
                minLength={2}
                maxLength={120}
                placeholder={t("displayNamePlaceholder")}
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                disabled={submitting}
              />
            </FormField>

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

            <FormField label={t("passwordLabel")} required hint={t("passwordHint")}>
              <PasswordInput
                autoComplete="new-password"
                required
                minLength={10}
                maxLength={128}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={submitting}
              />
            </FormField>

            <Button
              type="submit"
              variant="primary"
              size="lg"
              className="w-full"
              disabled={submitting}
            >
              {submitting ? t("signupSubmitting") : t("signupSubmit")}
            </Button>
          </form>

          <p className="text-center text-xs text-(--lg-ink-secondary)">
            {t("alreadyHaveAccount")}{" "}
            <Link href={loginHref} className="font-semibold text-(--lg-pine) hover:underline">
              {t("signInLink")}
            </Link>
          </p>
        </>
      )}
    </SplitAuthLayout>
  );
}

export default function SignupPage() {
  return (
    <React.Suspense fallback={null}>
      <SignupFormInner />
    </React.Suspense>
  );
}
