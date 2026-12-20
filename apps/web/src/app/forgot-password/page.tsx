// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { apiClient, extractErrorMessage } from "@/lib/api/client";
import { SplitAuthLayout } from "@/components/auth/SplitAuthLayout";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";

export default function ForgotPasswordPage() {
  const t = useTranslations("auth");

  const [email, setEmail] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [statusMessage, setStatusMessage] = React.useState<string | null>(null);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setStatusMessage(null);
    setErrorMsg(null);
    setSubmitting(true);

    try {
      const res = await apiClient.POST("/api/v1/auth/password/forgot", {
        body: { email: email.trim() },
      });
      if (res.data) {
        setStatusMessage(res.data.message);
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
    <SplitAuthLayout title={t("forgotTitle")} subtitle={t("forgotSubtitle")}>
      {statusMessage ? <InlineAlert variant="success">{statusMessage}</InlineAlert> : null}
      {errorMsg ? <InlineAlert variant="warning">{errorMsg}</InlineAlert> : null}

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

        <Button
          type="submit"
          variant="primary"
          size="lg"
          className="w-full"
          disabled={submitting}
        >
          {submitting ? t("forgotSubmitting") : t("forgotSubmit")}
        </Button>
      </form>

      <p className="text-center text-xs text-[var(--lg-ink-secondary)]">
        <Link href="/login" className="font-semibold text-[var(--lg-pine)] hover:underline">
          {t("backToSignIn")}
        </Link>
      </p>
    </SplitAuthLayout>
  );
}
