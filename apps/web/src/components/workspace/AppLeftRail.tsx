// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BookOpen,
  ClipboardList,
  FlaskConical,
  LayoutGrid,
  Map,
  Settings,
  Users,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useFarms } from "@/lib/workspace/farm-context";
import { useMethodology } from "@/components/methodology/MethodologyDrawer";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

interface NavSlot {
  id: string;
  label: string;
  mobileLabel?: string;
  href: string;
  active: boolean;
  icon: React.ComponentType<{ className?: string; strokeWidth?: number; "aria-hidden"?: boolean }>;
}

export function AppLeftRail() {
  const t = useTranslations("workspace");
  const pathname = usePathname();
  const { activeFarmId } = useFarms();
  const { openMethodology, isOpen: methodologyOpen } = useMethodology();

  const isFarmRoute = /^\/app\/farms\/[^/]+(?:\/|$)/i.test(pathname ?? "");
  const isOperationsRoute = /^\/app\/operations(?:\/|$)/i.test(pathname ?? "");
  const isResearchRoute = /^\/app\/research(?:\/|$)/i.test(pathname ?? "");
  const isSettingsRoute = /^\/app\/settings(?:\/|$)/i.test(pathname ?? "");
  const mapHref = activeFarmId ? `/app/farms/${activeFarmId}` : "/app";

  const desktopSlots: NavSlot[] = [
    {
      id: "overview",
      label: t("railOverview"),
      href: "/app",
      active: pathname === "/app",
      icon: LayoutGrid,
    },
    {
      id: "map",
      label: t("railMapParcels"),
      href: mapHref,
      active: isFarmRoute,
      icon: Map,
    },
    {
      id: "operations",
      label: t("railOperations"),
      href: "/app/operations",
      active: isOperationsRoute,
      icon: ClipboardList,
    },
    {
      id: "research",
      label: t("railResearch"),
      href: "/app/research",
      active: isResearchRoute,
      icon: FlaskConical,
    },
    {
      id: "members",
      label: t("railMembersQuotas"),
      href: "/app/settings/members",
      active: pathname === "/app/settings/members",
      icon: Users,
    },
    {
      id: "profile",
      label: t("railProfileUnits"),
      href: "/app/settings/profile",
      active: pathname === "/app/settings/profile",
      icon: Settings,
    },
  ];

  // Mobile keeps strictly 5 touch-safe bottom tabs (>= 44px height, zero clipping)
  const mobileSlots: NavSlot[] = [
    {
      id: "overview",
      label: t("railOverview"),
      mobileLabel: t("railMobileOverview"),
      href: "/app",
      active: pathname === "/app",
      icon: LayoutGrid,
    },
    {
      id: "map",
      label: t("railMapParcels"),
      mobileLabel: t("railMobileMap"),
      href: mapHref,
      active: isFarmRoute,
      icon: Map,
    },
    {
      id: "operations",
      label: t("railOperations"),
      mobileLabel: t("railMobileOperations"),
      href: "/app/operations",
      active: isOperationsRoute,
      icon: ClipboardList,
    },
    {
      id: "research",
      label: t("railResearch"),
      mobileLabel: t("railMobileResearch"),
      href: "/app/research",
      active: isResearchRoute,
      icon: FlaskConical,
    },
    {
      id: "settings",
      label: t("railProfileUnits"),
      mobileLabel: t("railMobileSettings"),
      href: "/app/settings/profile",
      active: isSettingsRoute,
      icon: Settings,
    },
  ];

  return (
    <TooltipProvider delayDuration={150}>
      {/* Desktop 64px vertical icon rail (>= 1024px) */}
      <aside
        aria-label={t("leftRailAriaLabel")}
        className="hidden lg:sticky lg:top-14 lg:flex lg:h-[calc(100dvh-56px)] lg:w-16 lg:shrink-0 lg:flex-col lg:items-center lg:justify-between lg:border-r lg:border-(--lg-border) lg:bg-(--lg-surface) lg:py-3"
      >
        <nav aria-label={t("leftRailAriaLabel")} className="flex flex-col items-center gap-2">
          {desktopSlots.map((slot) => {
            const Icon = slot.icon;
            return (
              <Tooltip key={slot.id}>
                <TooltipTrigger asChild>
                  <Link
                    href={slot.href}
                    aria-label={slot.label}
                    aria-current={slot.active ? "page" : undefined}
                    className={cn(
                      "relative flex h-10 w-10 items-center justify-center rounded-[10px] transition-colors duration-150",
                      "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)",
                      slot.active
                        ? "bg-(--lg-pine-soft) text-(--lg-pine)"
                        : "text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)",
                    )}
                  >
                    {slot.active ? (
                      <span
                        aria-hidden="true"
                        className="absolute -left-3 h-5 w-1 rounded-r-full bg-(--lg-pine)"
                      />
                    ) : null}
                    <Icon className="h-5 w-5" strokeWidth={1.75} aria-hidden />
                  </Link>
                </TooltipTrigger>
                <TooltipContent side="right">{slot.label}</TooltipContent>
              </Tooltip>
            );
          })}
        </nav>

        <Tooltip>
          <TooltipTrigger asChild>
            <button
              type="button"
              onClick={() => openMethodology()}
              aria-label={t("railMethodology")}
              aria-pressed={methodologyOpen}
              className={cn(
                "flex h-10 w-10 items-center justify-center rounded-[10px] transition-colors duration-150",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)",
                methodologyOpen
                  ? "bg-(--lg-pine-soft) text-(--lg-pine)"
                  : "text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)",
              )}
            >
              <BookOpen className="h-5 w-5" strokeWidth={1.75} aria-hidden />
            </button>
          </TooltipTrigger>
          <TooltipContent side="right">{t("railMethodology")}</TooltipContent>
        </Tooltip>
      </aside>

      {/* Mobile compact thumb-friendly 5-item bottom navigation bar (< 1024px) */}
      <nav
        aria-label={t("leftRailAriaLabel")}
        data-testid="mobile-bottom-nav"
        className="fixed inset-x-0 bottom-0 z-(--lg-z-sticky) flex h-16 items-center justify-around border-t border-(--lg-border) bg-(--lg-surface) px-1 lg:hidden"
      >
        {mobileSlots.map((slot) => {
          const Icon = slot.icon;
          return (
            <Link
              key={slot.id}
              href={slot.href}
              aria-label={slot.label}
              aria-current={slot.active ? "page" : undefined}
              className={cn(
                "flex min-h-11 min-w-0 flex-1 flex-col items-center justify-center gap-1 rounded-[8px] px-1 py-1.5 text-[11px] font-medium transition-colors duration-150",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--lg-pine)",
                slot.active
                  ? "bg-(--lg-pine-soft) text-(--lg-pine)"
                  : "text-(--lg-ink-secondary) hover:bg-(--lg-surface-muted) hover:text-(--lg-ink-primary)",
              )}
            >
              <Icon className="h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden />
              <span className="max-w-full truncate">{slot.mobileLabel}</span>
            </Link>
          );
        })}
      </nav>
    </TooltipProvider>
  );
}
