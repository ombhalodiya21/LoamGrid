// Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

function parseTokens(cssText: string): Record<string, string> {
  const map: Record<string, string> = {};
  const regex = /(--lg-[a-z0-9-]+)\s*:\s*([^;]+);/gi;
  for (const match of cssText.matchAll(regex)) {
    const key = match[1];
    const value = match[2];
    if (key && value) {
      map[key] = value.trim();
    }
  }
  return map;
}

function hexToLinear(channelHex: string): number {
  const v = Number.parseInt(channelHex, 16) / 255;
  return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
}

function relativeLuminance(hex: string): number {
  const clean = hex.replace("#", "");
  if (clean.length !== 6) {
    throw new Error(`Expected 6-digit hex color, got: ${hex}`);
  }
  const r = hexToLinear(clean.slice(0, 2));
  const g = hexToLinear(clean.slice(2, 4));
  const b = hexToLinear(clean.slice(4, 6));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastRatio(fgHex: string, bgHex: string): number {
  const l1 = relativeLuminance(fgHex);
  const l2 = relativeLuminance(bgHex);
  const lighter = Math.max(l1, l2);
  const darker = Math.min(l1, l2);
  return (lighter + 0.05) / (darker + 0.05);
}

function collectSourceFiles(dir: string): string[] {
  const out: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "__tests__") continue;
      out.push(...collectSourceFiles(full));
    } else if (/\.(ts|tsx|css)$/.test(entry.name)) {
      out.push(full);
    }
  }
  return out;
}

describe("Daylight tokens WCAG 2.1 AA contrast & anti-slop scan", () => {
  const tokensPath = path.resolve(__dirname, "../styles/tokens.css");
  const tokens = parseTokens(fs.readFileSync(tokensPath, "utf8"));

  const pairs: Array<{ label: string; fg: string; bg: string }> = [
    { label: "ink-primary on canvas", fg: "--lg-ink-primary", bg: "--lg-canvas" },
    { label: "ink-primary on surface", fg: "--lg-ink-primary", bg: "--lg-surface" },
    { label: "ink-secondary on canvas", fg: "--lg-ink-secondary", bg: "--lg-canvas" },
    { label: "ink-secondary on surface", fg: "--lg-ink-secondary", bg: "--lg-surface" },
    { label: "ink-muted on canvas", fg: "--lg-ink-muted", bg: "--lg-canvas" },
    { label: "ink-muted on surface", fg: "--lg-ink-muted", bg: "--lg-surface" },
    { label: "ink-muted on surface-muted", fg: "--lg-ink-muted", bg: "--lg-surface-muted" },
    { label: "ink-inverse on pine", fg: "--lg-ink-inverse", bg: "--lg-pine" },
    { label: "ink-inverse on pine-hover", fg: "--lg-ink-inverse", bg: "--lg-pine-hover" },
    { label: "ink-inverse on destructive", fg: "--lg-ink-inverse", bg: "--lg-destructive" },
    { label: "ESTIMATED badge", fg: "--lg-badge-estimated-text", bg: "--lg-badge-estimated-bg" },
    { label: "MEASURED badge", fg: "--lg-badge-measured-text", bg: "--lg-badge-measured-bg" },
    { label: "SYNTHETIC badge", fg: "--lg-badge-synthetic-text", bg: "--lg-badge-synthetic-bg" },
    { label: "PROVISIONAL badge", fg: "--lg-badge-provisional-text", bg: "--lg-badge-provisional-bg" },
    { label: "INSUFFICIENT badge", fg: "--lg-badge-insufficient-text", bg: "--lg-badge-insufficient-bg" },
    { label: "INSPECT badge", fg: "--lg-badge-inspect-text", bg: "--lg-badge-inspect-bg" },
  ];

  it.each(pairs)("enforces >= 4.5:1 WCAG AA contrast for $label", ({ fg, bg }) => {
    const fgHex = tokens[fg];
    const bgHex = tokens[bg];
    expect(fgHex).toBeDefined();
    expect(bgHex).toBeDefined();
    const ratio = contrastRatio(fgHex!, bgHex!);
    expect(ratio).toBeGreaterThanOrEqual(4.5);
  });

  it("contains zero dark-mode rules, dark: classes, or banned hype words in apps/web/src", () => {
    const srcRoot = path.resolve(__dirname, "..");
    const files = collectSourceFiles(srcRoot);
    expect(files.length).toBeGreaterThan(0);

    for (const file of files) {
      const content = fs.readFileSync(file, "utf8");
      expect(content, `${file} contains prefers-color-scheme: dark`).not.toMatch(
        /prefers-color-scheme:\s*dark/i,
      );
      expect(content, `${file} contains dark: Tailwind class`).not.toMatch(
        /["'`\s]dark:[a-z0-9-]+/i,
      );
      expect(content, `${file} contains banned hype copy`).not.toMatch(
        /\b(revolutionize|seamless ai|unlock the future|next-gen)\b/i,
      );
    }
  });
});
