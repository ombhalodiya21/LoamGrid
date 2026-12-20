// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { DesignSystemGallery } from "@/components/design-system/DesignSystemGallery";

export const metadata: Metadata = {
  robots: {
    index: false,
    follow: false,
  },
};

export const dynamic = "force-dynamic";

export default function DesignSystemPage() {
  if (
    process.env.NODE_ENV === "production" &&
    process.env.ENABLE_DESIGN_SYSTEM !== "true"
  ) {
    notFound();
  }

  return <DesignSystemGallery />;
}
