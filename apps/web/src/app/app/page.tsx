// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, Compass, Globe2, LineChart as LineChartIcon, MapPin, Plus, ShieldCheck, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import { useAuth } from "@/lib/auth/auth-context";
import { formatArea } from "@/lib/map/units";
import { useFarms } from "@/lib/workspace/farm-context";
import { CreateFarmDialog } from "@/components/workspace/CreateFarmDialog";
import { FarmActionInboxSummary } from "@/components/advisories/FarmActionInboxSummary";
import { DataPanel } from "@/components/epistemic/DataPanel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";

export default function WorkspaceHomePage() {
  const tw = useTranslations("workspace");
  const tf = useTranslations("farms");
  const ta = useTranslations("analytics");
  const { user } = useAuth();
  const { farms, activeFarmId, isLoading, error, requestId, refreshFarms, selectFarm } = useFarms();
  const [createOpen, setCreateOpen] = React.useState(false);
  const preferredUnits = user?.preferred_units === "imperial" ? "imperial" : "metric";

  const panelStatus = isLoading ? "loading" : error ? "error" : "ready";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-display text-2xl font-semibold tracking-[-0.02em] text-(--lg-ink-primary)">
              {farms.length === 0 && !isLoading ? tf("onboardingTitle") : tf("directoryTitle")}
            </h1>
            <Badge variant="pine">
              <ShieldCheck className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              {user?.email_verified_at ? tw("statusVerified") : tw("statusPending")}
            </Badge>
          </div>
          <p className="text-sm text-(--lg-ink-secondary)">
            {farms.length === 0 && !isLoading ? tf("onboardingBody") : tf("directorySubtitle")}
          </p>
        </div>

        {farms.length > 0 ? (
          <Button variant="primary" size="md" onClick={() => setCreateOpen(true)}>
            <Plus className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            {tf("createFarmButton")}
          </Button>
        ) : null}
      </div>

      <DataPanel
        status={panelStatus}
        errorMessage={error}
        requestId={requestId}
        onRetry={() => void refreshFarms()}
        loadingSkeletonCount={3}
      >
        {farms.length === 0 ? (
          <Card className="max-w-2xl">
            <CardHeader>
              <div>
                <p className="text-[11px] font-semibold tracking-[0.04em] uppercase text-(--lg-pine)">
                  {tf("onboardingEyebrow")}
                </p>
                <CardTitle className="mt-1">{tf("onboardingTitle")}</CardTitle>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm leading-relaxed text-(--lg-ink-secondary)">
                {tf("onboardingBody")}
              </p>
              <div className="flex flex-wrap items-center gap-3">
                <Button variant="primary" size="md" onClick={() => setCreateOpen(true)}>
                  <Plus className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
                  {tf("onboardingPrimaryCta")}
                </Button>
                <Link
                  href="/demo"
                  className="inline-flex h-9 items-center gap-2 rounded-[8px] border border-(--lg-border-strong) bg-(--lg-surface) px-4 text-sm font-medium text-(--lg-ink-primary) transition-colors duration-150 hover:bg-(--lg-surface-muted)"
                >
                  <Compass className="h-4 w-4 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                  {tf("onboardingSecondaryCta")}
                </Link>
              </div>
            </CardContent>
          </Card>
        ) : (
          <div className="space-y-6">
            {activeFarmId ? (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
                <div className="min-w-0 lg:col-span-2">
                  <FarmActionInboxSummary farmId={activeFarmId} />
                </div>
                <Card className="flex flex-col justify-between">
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2">
                      <LineChartIcon
                        className="h-4 w-4 text-(--lg-pine)"
                        strokeWidth={1.75}
                        aria-hidden="true"
                      />
                      <span>{ta("entryCardTitle")}</span>
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <p className="text-xs leading-relaxed text-(--lg-ink-secondary)">
                      {ta("entryCardSubtitle")}
                    </p>
                  </CardContent>
                  <CardFooter>
                    <Link
                      href="/app/analytics"
                      className="inline-flex items-center gap-1 text-xs font-semibold text-(--lg-pine) hover:underline"
                    >
                      <span>{ta("entryLinkLabel")}</span>
                      <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                    </Link>
                  </CardFooter>
                </Card>
              </div>
            ) : null}
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
              {farms.map((farm) => {
                const isOwner = farm.owner_user_id === user?.id;
                return (
                  <Card key={farm.id} className="flex flex-col justify-between">
                    <CardHeader className="items-start">
                      <div className="min-w-0 flex-1 space-y-1">
                        <CardTitle className="truncate">{farm.name}</CardTitle>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge variant="pine">{tf(`roles.${farm.my_role}`)}</Badge>
                          {isOwner ? <Badge variant="neutral">{tf("ownerBadge")}</Badge> : null}
                        </div>
                      </div>
                    </CardHeader>

                    <CardContent className="space-y-2.5 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 text-(--lg-ink-secondary)">
                          <Globe2 className="h-3.5 w-3.5 text-(--lg-ink-muted)" strokeWidth={1.75} aria-hidden="true" />
                          {tf("countryLabel")} / {tf("timezoneLabel")}
                        </span>
                        <span className="tabular-data truncate font-medium text-(--lg-ink-primary)">
                          {farm.country_code} · {farm.timezone}
                        </span>
                      </div>

                      <div className="flex items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 text-(--lg-ink-secondary)">
                          <Users className="h-3.5 w-3.5 text-(--lg-ink-muted)" strokeWidth={1.75} aria-hidden="true" />
                          {tf("memberCountLabel", { count: farm.member_count })}
                        </span>
                        <span className="tabular-data text-(--lg-ink-muted)">
                          {`${farm.quotas.max_parcels} · ${formatArea(farm.quotas.max_total_area_ha, preferredUnits)}`}
                        </span>
                      </div>

                      {farm.default_location ? (
                        <div className="flex items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-1.5 text-(--lg-ink-secondary)">
                            <MapPin className="h-3.5 w-3.5 text-(--lg-ink-muted)" strokeWidth={1.75} aria-hidden="true" />
                            {tf("locationLabel")}
                          </span>
                          <span className="tabular-data font-medium text-(--lg-ink-primary)">
                            {farm.default_location.lat.toFixed(4)}, {farm.default_location.lon.toFixed(4)}
                          </span>
                        </div>
                      ) : null}
                    </CardContent>

                    <CardFooter>
                      <Link
                        href={`/app/settings/members?farmId=${encodeURIComponent(farm.id)}`}
                        onClick={() => selectFarm(farm.id)}
                        className="text-xs font-medium text-(--lg-ink-secondary) hover:text-(--lg-ink-primary) hover:underline"
                      >
                        {tf("manageMembersLink")}
                      </Link>
                      <Link
                        href={`/app/farms/${farm.id}`}
                        onClick={() => selectFarm(farm.id)}
                        className="inline-flex items-center gap-1 text-xs font-semibold text-(--lg-pine) hover:underline"
                      >
                        {tf("openWorkspaceLink")}
                        <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                      </Link>
                    </CardFooter>
                  </Card>
                );
              })}
            </div>
          </div>
        )}
      </DataPanel>

      <CreateFarmDialog open={createOpen} onOpenChange={setCreateOpen} />
    </div>
  );
}
