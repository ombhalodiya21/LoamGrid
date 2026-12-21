// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Check, ChevronDown, Map, Plus, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import { useFarms } from "@/lib/workspace/farm-context";
import { CreateFarmDialog } from "@/components/workspace/CreateFarmDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";

export function FarmSwitcher() {
  const t = useTranslations("farms");
  const router = useRouter();
  const { farms, activeFarm, isLoading, selectFarm } = useFarms();
  const [open, setOpen] = React.useState(false);
  const [createOpen, setCreateOpen] = React.useState(false);

  function handleSelectFarm(farmId: string) {
    selectFarm(farmId);
    setOpen(false);
    router.push(`/app/farms/${farmId}`);
  }

  return (
    <>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button
            variant="secondary"
            size="sm"
            aria-label={t("switcherLabel")}
            className="max-w-[240px]"
          >
            <Map
              className="h-3.5 w-3.5 shrink-0 text-(--lg-pine)"
              strokeWidth={1.75}
              aria-hidden="true"
            />
            <span className="truncate font-medium">
              {isLoading
                ? "..."
                : activeFarm
                  ? activeFarm.name
                  : t("switcherEmpty")}
            </span>
            {activeFarm ? (
              <Badge variant="pine" className="hidden sm:inline-flex">
                {t(`roles.${activeFarm.my_role}`)}
              </Badge>
            ) : null}
            <ChevronDown
              className="h-3.5 w-3.5 shrink-0 text-(--lg-ink-muted)"
              strokeWidth={1.75}
              aria-hidden="true"
            />
          </Button>
        </PopoverTrigger>

        <PopoverContent align="start" className="w-76 p-2.5">
          <div className="space-y-2">
            <div className="flex items-center justify-between px-1.5">
              <span className="text-[11px] font-semibold tracking-[0.04em] uppercase text-(--lg-ink-muted)">
                {t("switcherLabel")}
              </span>
              <Link
                href="/app"
                onClick={() => setOpen(false)}
                className="text-[11px] font-medium text-(--lg-pine) hover:underline"
              >
                {t("switcherAllFarmsLink")}
              </Link>
            </div>

            {farms.length === 0 ? (
              <p className="rounded-[8px] border border-(--lg-border) bg-(--lg-canvas) px-3 py-2.5 text-xs text-(--lg-ink-secondary)">
                {t("switcherEmpty")}
              </p>
            ) : (
              <div className="max-h-60 space-y-1 overflow-y-auto">
                {farms.map((farm) => {
                  const isActive = farm.id === activeFarm?.id;
                  return (
                    <button
                      key={farm.id}
                      type="button"
                      onClick={() => handleSelectFarm(farm.id)}
                      className={cn(
                        "flex w-full items-center justify-between gap-2 rounded-[8px] px-2.5 py-2 text-left text-xs transition-colors duration-150",
                        isActive
                          ? "bg-(--lg-pine-soft) text-(--lg-ink-primary)"
                          : "text-(--lg-ink-primary) hover:bg-(--lg-surface-muted)",
                      )}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-semibold">{farm.name}</div>
                        <div className="tabular-data truncate text-[11px] text-(--lg-ink-muted)">
                          {farm.country_code} · {farm.timezone}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        <Badge variant={isActive ? "pine" : "neutral"}>
                          {t(`roles.${farm.my_role}`)}
                        </Badge>
                        {isActive ? (
                          <Check
                            className="h-3.5 w-3.5 text-(--lg-pine)"
                            strokeWidth={2}
                            aria-hidden="true"
                          />
                        ) : null}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            <div className="space-y-1 border-t border-(--lg-border) pt-2">
              <button
                type="button"
                onClick={() => {
                  setOpen(false);
                  setCreateOpen(true);
                }}
                className="flex w-full items-center gap-2 rounded-[8px] px-2.5 py-1.5 text-left text-xs font-semibold text-(--lg-pine) transition-colors duration-150 hover:bg-(--lg-pine-soft)"
              >
                <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                {t("switcherCreateAction")}
              </button>

              {activeFarm ? (
                <Link
                  href={`/app/settings/members?farmId=${encodeURIComponent(activeFarm.id)}`}
                  onClick={() => setOpen(false)}
                  className="flex w-full items-center gap-2 rounded-[8px] px-2.5 py-1.5 text-xs font-medium text-(--lg-ink-secondary) transition-colors duration-150 hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)"
                >
                  <Users className="h-3.5 w-3.5 text-(--lg-pine)" strokeWidth={1.75} aria-hidden="true" />
                  {t("switcherMembersLink")}
                </Link>
              ) : null}
            </div>
          </div>
        </PopoverContent>
      </Popover>

      <CreateFarmDialog open={createOpen} onOpenChange={setCreateOpen} />
    </>
  );
}
