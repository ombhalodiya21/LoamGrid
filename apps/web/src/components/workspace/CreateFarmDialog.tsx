// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { useRouter } from "next/navigation";
import { MapPin, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { apiClient, extractErrorMessage } from "@/lib/api/client";
import { useFarms } from "@/lib/workspace/farm-context";
import {
  COUNTRY_OPTIONS,
  detectBrowserTimezone,
  getSupportedTimezones,
} from "@/lib/workspace/constants";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { InlineAlert } from "@/components/ui/inline-alert";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export interface CreateFarmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function CreateFarmDialog({ open, onOpenChange }: CreateFarmDialogProps) {
  const t = useTranslations("farms.createDialog");
  const tc = useTranslations("common");
  const router = useRouter();
  const { refreshFarms, selectFarm } = useFarms();

  const allTimezones = React.useMemo(() => getSupportedTimezones(), []);

  const [name, setName] = React.useState("");
  const [countryChoice, setCountryChoice] = React.useState("US");
  const [customCountry, setCustomCountry] = React.useState("");
  const [tzFilter, setTzFilter] = React.useState("");
  const [timezone, setTimezone] = React.useState(() => detectBrowserTimezone());
  const [latInput, setLatInput] = React.useState("");
  const [lonInput, setLonInput] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  const filteredTimezones = React.useMemo(() => {
    const q = tzFilter.trim().toLowerCase();
    if (!q) return allTimezones;
    const matches = allTimezones.filter((tz) => tz.toLowerCase().includes(q));
    if (!matches.includes(timezone)) {
      return [timezone, ...matches];
    }
    return matches;
  }, [allTimezones, tzFilter, timezone]);

  function resetForm() {
    setName("");
    setCountryChoice("US");
    setCustomCountry("");
    setTzFilter("");
    setTimezone(detectBrowserTimezone());
    setLatInput("");
    setLonInput("");
    setErrorMsg(null);
  }

  function handleOpenChange(nextOpen: boolean) {
    if (submitting && !nextOpen) return;
    if (!nextOpen) {
      resetForm();
    }
    onOpenChange(nextOpen);
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMsg(null);

    const countryCode = (
      countryChoice === "CUSTOM" ? customCountry : countryChoice
    )
      .trim()
      .toUpperCase();

    const latRaw = latInput.trim();
    const lonRaw = lonInput.trim();
    let defaultLocation: { lat: number; lon: number } | null = null;

    if ((latRaw && !lonRaw) || (!latRaw && lonRaw)) {
      setErrorMsg(t("coordinatePairError"));
      return;
    }

    if (latRaw && lonRaw) {
      const lat = Number(latRaw);
      const lon = Number(lonRaw);
      if (
        !Number.isFinite(lat) ||
        !Number.isFinite(lon) ||
        lat < -90 ||
        lat > 90 ||
        lon < -180 ||
        lon > 180
      ) {
        setErrorMsg(t("coordinateRangeError"));
        return;
      }
      defaultLocation = { lat, lon };
    }

    setSubmitting(true);
    try {
      const res = await apiClient.POST("/api/v1/farms", {
        body: {
          name: name.trim(),
          country_code: countryCode,
          timezone,
          default_location: defaultLocation,
        },
      });
      if (res.data) {
        const created = res.data;
        await refreshFarms();
        selectFarm(created.id);
        resetForm();
        onOpenChange(false);
        router.push(`/app/farms/${created.id}`);
        return;
      }
      setErrorMsg(extractErrorMessage(res.error, t("errorFallback")));
    } catch (err) {
      setErrorMsg(extractErrorMessage(err, t("errorFallback")));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <DialogPrimitive.Root open={open} onOpenChange={handleOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-(--lg-z-popover) bg-[rgba(20,28,22,0.24)] transition-opacity duration-150 ease-[cubic-bezier(0.2,0,0,1)]" />
        <DialogPrimitive.Content
          onEscapeKeyDown={(event) => {
            if (submitting) event.preventDefault();
          }}
          onPointerDownOutside={(event) => {
            if (submitting) event.preventDefault();
          }}
          className={cn(
            "fixed top-1/2 left-1/2 z-(--lg-z-popover) max-h-[calc(100vh-2rem)] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto",
            "rounded-[12px] border border-(--lg-border) bg-(--lg-surface) p-6 shadow-(--lg-overlay-shadow)",
            "font-sans text-(--lg-ink-primary) outline-none",
          )}
        >
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <DialogPrimitive.Title className="font-display text-base font-semibold tracking-[-0.015em] text-(--lg-ink-primary)">
                {t("title")}
              </DialogPrimitive.Title>
              <DialogPrimitive.Description className="mt-1 text-xs leading-relaxed text-(--lg-ink-secondary)">
                {t("description")}
              </DialogPrimitive.Description>
            </div>
            <DialogPrimitive.Close
              disabled={submitting}
              aria-label={tc("close")}
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-[8px] border border-(--lg-border) bg-(--lg-surface) text-(--lg-ink-secondary) transition-colors duration-150 hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine) disabled:pointer-events-none disabled:opacity-50"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} />
            </DialogPrimitive.Close>
          </div>

          {errorMsg ? (
            <InlineAlert variant="error" className="mt-4">
              {errorMsg}
            </InlineAlert>
          ) : null}

          <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-4">
            <FormField label={t("nameLabel")} required>
              <Input
                type="text"
                required
                minLength={2}
                maxLength={140}
                placeholder={t("namePlaceholder")}
                value={name}
                onChange={(e) => setName(e.target.value)}
                disabled={submitting}
              />
            </FormField>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <FormField label={t("countryLabel")} required>
                <select
                  aria-label={t("countryLabel")}
                  value={countryChoice}
                  onChange={(e) => setCountryChoice(e.target.value)}
                  disabled={submitting}
                  className="h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-sm text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine)"
                >
                  {COUNTRY_OPTIONS.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.name} ({c.code})
                    </option>
                  ))}
                  <option value="CUSTOM">{t("countryCustomOption")}</option>
                </select>
              </FormField>

              {countryChoice === "CUSTOM" ? (
                <FormField label={t("countryCustomLabel")} required>
                  <Input
                    type="text"
                    required
                    minLength={2}
                    maxLength={2}
                    pattern="[A-Za-z]{2}"
                    placeholder={t("countryCustomPlaceholder")}
                    value={customCountry}
                    onChange={(e) => setCustomCountry(e.target.value.toUpperCase())}
                    disabled={submitting}
                    className="tabular-data uppercase"
                  />
                </FormField>
              ) : null}
            </div>

            <div className="space-y-2 rounded-[12px] border border-(--lg-border) bg-(--lg-canvas) p-3.5">
              <FormField label={t("timezoneSearchLabel")}>
                <Input
                  type="search"
                  placeholder={t("timezoneSearchPlaceholder")}
                  value={tzFilter}
                  onChange={(e) => setTzFilter(e.target.value)}
                  disabled={submitting}
                />
              </FormField>
              <FormField label={t("timezoneLabel")} required>
                <select
                  aria-label={t("timezoneLabel")}
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                  disabled={submitting}
                  className="tabular-data h-9 w-full rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-3 text-xs text-(--lg-ink-primary) focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-(--lg-pine)"
                >
                  {filteredTimezones.map((tz) => (
                    <option key={tz} value={tz}>
                      {tz}
                    </option>
                  ))}
                </select>
              </FormField>
            </div>

            <div className="space-y-2 rounded-[12px] border border-(--lg-border) bg-(--lg-canvas) p-3.5">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-(--lg-ink-primary)">
                <MapPin className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                <span>{t("locationSectionTitle")}</span>
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <FormField label={t("latitudeLabel")}>
                  <Input
                    type="number"
                    step="any"
                    min={-90}
                    max={90}
                    placeholder="22.3048"
                    value={latInput}
                    onChange={(e) => setLatInput(e.target.value)}
                    disabled={submitting}
                    className="tabular-data"
                  />
                </FormField>
                <FormField label={t("longitudeLabel")}>
                  <Input
                    type="number"
                    step="any"
                    min={-180}
                    max={180}
                    placeholder="70.8024"
                    value={lonInput}
                    onChange={(e) => setLonInput(e.target.value)}
                    disabled={submitting}
                    className="tabular-data"
                  />
                </FormField>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => handleOpenChange(false)}
                disabled={submitting}
              >
                {tc("cancel")}
              </Button>
              <Button type="submit" variant="primary" size="sm" disabled={submitting}>
                {submitting ? t("submittingButton") : t("submitButton")}
              </Button>
            </div>
          </form>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
