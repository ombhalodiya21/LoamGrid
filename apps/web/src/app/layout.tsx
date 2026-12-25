// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import type { CSSProperties, ReactNode } from "react";
import type { Metadata, Viewport } from "next";
import { Inter, JetBrains_Mono, Plus_Jakarta_Sans } from "next/font/google";
import { NextIntlClientProvider } from "next-intl";
import { getLocale, getMessages } from "next-intl/server";
import { AuthProvider } from "@/lib/auth/auth-context";
import { MethodologyProvider } from "@/components/methodology/MethodologyDrawer";
import { ServiceWorkerRegistrar } from "@/components/pwa/ServiceWorkerRegistrar";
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

const HTML_FONT_STYLE = {
  "--font-display": 'var(--font-plus-jakarta), "Inter", system-ui, sans-serif',
  "--font-sans": 'var(--font-inter), system-ui, sans-serif',
  "--font-mono": "var(--font-jetbrains-mono), ui-monospace, monospace",
} as CSSProperties;

export const viewport: Viewport = {
  themeColor: "#155734",
};

export const metadata: Metadata = {
  title: "LoamGrid — Map-First Farm Intelligence with Scientific Provenance",
  description:
    "Map parcels, inspect cloud-masked Sentinel-2 indices, and track field operations with full source provenance.",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: [
      { url: "/favicon.svg", type: "image/svg+xml" },
      { url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: [{ url: "/icons/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
  appleWebApp: {
    capable: true,
    title: "LoamGrid",
    statusBarStyle: "default",
  },
};

export default async function RootLayout({
  children,
}: Readonly<{
  children: ReactNode;
}>) {
  const locale = await getLocale();
  const messages = await getMessages();

  return (
    <html
      lang={locale}
      className={`${plusJakartaSans.variable} ${inter.variable} ${jetbrainsMono.variable}`}
      style={HTML_FONT_STYLE}
    >
      <body className="min-h-screen bg-(--lg-canvas) text-(--lg-ink-primary) antialiased">
        <NextIntlClientProvider locale={locale} messages={messages}>
          <ServiceWorkerRegistrar />
          <AuthProvider>
            <MethodologyProvider>{children}</MethodologyProvider>
          </AuthProvider>
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
