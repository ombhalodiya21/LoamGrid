// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Plus_Jakarta_Sans } from "next/font/google";
import { NextIntlClientProvider } from "next-intl";
import { getLocale, getMessages } from "next-intl/server";
import { MethodologyProvider } from "@/components/methodology/MethodologyDrawer";
import "./globals.css";

const plusJakartaSans = Plus_Jakarta_Sans({
  subsets: ["latin"],
  weight: ["500", "600", "700"],
  variable: "--font-plus-jakarta",
  display: "swap",
});

const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-inter",
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-jetbrains-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "LoamGrid — Daylight Workspace & Diagnostics",
  description:
    "Map parcels, inspect cloud-masked Sentinel-2 indices, and track field operations with full source provenance.",
  icons: {
    icon: [{ url: "/favicon.svg", type: "image/svg+xml" }],
  },
};

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const locale = await getLocale();
  const messages = await getMessages();

  return (
    <html
      lang={locale}
      className={`${plusJakartaSans.variable} ${inter.variable} ${jetbrainsMono.variable}`}
    >
      <body className="min-h-screen bg-[var(--lg-canvas)] text-[var(--lg-ink-primary)] antialiased">
        <NextIntlClientProvider locale={locale} messages={messages}>
          <MethodologyProvider>{children}</MethodologyProvider>
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
