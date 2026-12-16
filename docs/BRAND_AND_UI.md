# LoamGrid Brand Identity, Cartography & UI/UX Specification

**Status:** Phase 1.5 Canonical Design Specification (Governs Phases 2–20)  
**Maintainer:** Om Bhalodiya (`@ombhalodiya21`)  
**License:** Apache License, Version 2.0 (`LICENSE`, `NOTICE`)  
**Governing Sibling Docs:** [`AGENTS.md`](../AGENTS.md), [`docs/ARCHITECTURE.md`](ARCHITECTURE.md), [`docs/PROVENANCE_CONTRACT.md`](PROVENANCE_CONTRACT.md)

This document defines the brand identity, clean-room SVG asset system, daylight CSS design tokens, MapLibre cartographic rules, spatial layout discipline, agronomic microcopy, and frontend QA gates for **LoamGrid**. All frontend code implemented in Phases 2–20 MUST conform strictly to these specifications.

---

## 1. Brand Essence & Anti-AI-Slop Philosophy

### Positioning
LoamGrid is a calm, field-tested precision-agriculture workspace built for outdoor legibility and scientific candor. Its visual architecture draws inspiration from the functional product restraint of modern living-map tools—combining clear field triage and color-coded farm map clarity—engineered **100% clean-room** from first principles.

Every visual element exists to help farmers, cooperative agronomists, and researchers answer two practical questions quickly:
1. **What is happening on this parcel right now, and how was that number produced?**
2. **What should I inspect, measure, or calculate next in the field?**

### Decision-Support Boundary
Per [`AGENTS.md`](../AGENTS.md) and [`docs/PROVENANCE_CONTRACT.md`](PROVENANCE_CONTRACT.md), UI components MUST NEVER present satellite indices, global soil baselines, or threshold screening rules as physical measurements or clinical diagnoses. Every metric card pairs its value with an `epistemic_badge`, `source_name`, `observed_at` UTC timestamp, and uncertainty disclosure.

### Hard Visual & Copy Bans (Zero Tolerance)
- **LIGHT MODE ONLY:** Zero `dark:*` Tailwind classes, zero `prefers-color-scheme: dark` overrides, zero dark sidebars, zero dark charts, and zero dark marketing footers.
- **Zero Aesthetic Slop:**
  - **ZERO** purple, indigo, or cyan gradients.
  - **ZERO** glassmorphism blobs, `backdrop-blur` marketing cards, or glowing neon borders.
  - **ZERO** 3D isometric farm art or decorative stock-style SVG illustrations.
  - **ZERO** emojis inside UI chrome, buttons, badges, navigation rails, or panel headers.
  - **ZERO** fake testimonials, fabricated farm counts, or `"Trusted by X farms"` social-proof blocks.
  - **ZERO** uncalibrated KPI percentage gauge rings (e.g., arbitrary `"Field Health 87%"` dials).
  - **ZERO** marketing hype copy (`"Revolutionize"`, `"Seamless AI-powered"`, `"Unlock the future"`, `"Next-gen"`). Write concisely and factually like a field agronomist.

---

## 2. Logo System, Clear Space & Usage Rules

All brand assets reside in [`docs/brand/`](brand/) as 100% original, Apache-2.0 flat 2D geometry SVGs with zero embedded raster images, zero gradients, and zero third-party paths.

### Canonical Asset Inventory

| Asset | File | `viewBox` | Geometry & Purpose |
|---|---|---|---|
| **Primary Mark** | [`docs/brand/loamgrid-mark.svg`](brand/loamgrid-mark.svg) | `0 0 64 64` | Rounded-square clip (`x="4" y="4" width="56" height="56" rx="13"`) framing four asymmetric parcel polygons separated by crisp negative-space boundary channels: North-West parcel (`#155734`), active North-East telemetry parcel (`#1DB954`), East parcel (`#0F4227`), and Southern cultivated parcel (`#155734`) with three curved contour furrow lines (`stroke="#0F4227"`, `stroke-width="2.2"`). |
| **Favicon** | [`docs/brand/loamgrid-favicon.svg`](brand/loamgrid-favicon.svg) | `0 0 32 32` | Simplified 4-parcel grid with contour furrow strokes omitted so boundary channels remain razor-sharp down to `16x16px` browser tabs and PWA home-screen icons. |
| **Static Wordmark Lockup** | [`docs/brand/loamgrid-wordmark.svg`](brand/loamgrid-wordmark.svg) | `0 0 220 40` | Horizontal lockup pairing the `32x32` parcel mark on the left with `LoamGrid` (`#141C16`, `Plus Jakarta Sans`, `font-weight: 600`, `letter-spacing: -0.02em`) for READMEs, documentation headers, and static vector exports. |
| **Secondary L Monogram** | [`docs/brand/loamgrid-monogram-l.svg`](brand/loamgrid-monogram-l.svg) | `0 0 64 64` | Secondary display-only `L` parcel mosaic (`#155734`, `#789E7A`, `#1DB954`) for GitHub avatars, email footers, splash screens, and print (`>= 64px` only; never use as a `< 32px` favicon or rail icon). |

> **Web Production Rendering Rule:** In the Next.js application (`apps/web`), render the horizontal wordmark by placing the inline `<svg>` parcel mark (`loamgrid-mark.svg`) beside real HTML text styled with `next/font/google` (`Plus Jakarta Sans`, weight `600`, tracking `-0.02em`) rather than embedding `loamgrid-wordmark.svg` as an `<img>`. Real DOM text guarantees sharp subpixel font rasterization across Windows ClearType, macOS Retina, and mobile displays.

### Minimum Sizes & Clear Space
- **Minimum Rendered Sizes:**
  - Favicon (`loamgrid-favicon.svg`): `16px x 16px`
  - Left Navigation Rail Mark (`loamgrid-mark.svg`): `28px x 28px`
  - Top Bar / Auth Header Lockup Height: `32px` mark height
  - Secondary L Monogram (`loamgrid-monogram-l.svg`): `64px x 64px` minimum (thin parcel channels blur below `64px`)
- **Clear-Space Rule:** Maintain an unobstructed margin of at least **`0.25x` the mark height** on all four sides (e.g., `>= 8px` around a `32px` mark).
- **Permitted Backgrounds:** Place the color mark exclusively on `#FFFFFF` (Crisp White) or `#F7F8F5` (Warm Alabaster). Never place the mark directly over raw satellite imagery without a `#FFFFFF` badge container (`padding: 4px`, `border: 1px solid #E2E5DD`).
- **Prohibited Modifications:**
  - Do not add drop shadows, outer glows, bevels, or gradients.
  - Do not stretch, skew, rotate, or alter parcel channel proportions.
  - Do not recolor the `#1DB954` North-East telemetry parcel or pine parcels (`#155734` / `#0F4227`) to arbitrary accent hues.
  - Do not add border outlines around the rounded-square mark clip.

---

## 3. Strict Daylight Color System & CSS Token Table

Copy the following CSS custom properties directly into Phase 3 (`apps/web/src/styles/tokens.css`). All foreground/background pairings have been checked for WCAG 2.1 AA contrast (`>= 4.5:1` for normal text, `>= 3:1` for large text and UI boundaries).

```css
/* Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0. */
/* LoamGrid Canonical Daylight Design Tokens — Light Mode Only */

:root {
  /* ------------------------------------------------------------------
   * 1. Surfaces & Borders (Warm Daylight Paper)
   * ------------------------------------------------------------------ */
  --lg-bg-canvas: #F7F8F5;          /* Warm Alabaster — workspace background */
  --lg-bg-surface: #FFFFFF;         /* Crisp White — cards, drawers, rails */
  --lg-bg-muted: #F0F2EC;           /* Muted control fills & secondary pills */
  --lg-border-hairline: #E2E5DD;    /* Default 1px structural dividers */
  --lg-border-strong: #CDD4C7;      /* Hover / input focus border */
  --lg-overlay-surface: rgba(255, 255, 255, 0.96); /* Floating map panels */
  --lg-overlay-shadow: 0 8px 24px rgba(20, 28, 22, 0.10);

  /* ------------------------------------------------------------------
   * 2. Typography Ink (WCAG AA on #FFFFFF & #F7F8F5)
   * ------------------------------------------------------------------ */
  --lg-ink-primary: #141C16;        /* ~16.9:1 on #FFFFFF */
  --lg-ink-secondary: #4A554E;      /* ~7.8:1 on #FFFFFF */
  --lg-ink-muted: #647068;          /* ~4.98:1 on #FFFFFF, ~4.67:1 on #F7F8F5 */
  --lg-ink-inverse: #FFFFFF;

  /* ------------------------------------------------------------------
   * 3. Brand Actions & Live Telemetry
   * ------------------------------------------------------------------ */
  --lg-brand-primary: #155734;      /* Deep Field Pine — primary CTA only */
  --lg-brand-primary-hover: #0F4227;
  --lg-brand-primary-soft: #E7F2EC; /* Soft active pill / selected row tint */
  --lg-live-selection: #1DB954;     /* Meadow Green — ONLY active map polygon outlines,
                                       live telemetry pulses, and progress bars */

  /* ------------------------------------------------------------------
   * 4. Epistemic Provenance Badges (Matches PROVENANCE_CONTRACT.md)
   * ------------------------------------------------------------------ */
  /* ESTIMATED: satellite_derived, global_model, forecast, reanalysis */
  --lg-badge-estimated-bg: #EEF2F8;
  --lg-badge-estimated-border: #CBD5E1;
  --lg-badge-estimated-ink: #334155;

  /* MEASURED: observed gauges & lab_measured soil assays */
  --lg-badge-measured-bg: #E7F6EE;
  --lg-badge-measured-border: #A7DFC1;
  --lg-badge-measured-ink: #14532D;

  /* SYNTHETIC: simulated telemetry streams */
  --lg-badge-synthetic-bg: #F3EFFA;
  --lg-badge-synthetic-border: #D8CCF0;
  --lg-badge-synthetic-ink: #5B3E96;

  /* PROVISIONAL: uncalibrated regional screening rules */
  --lg-badge-provisional-bg: #FEF6E6;
  --lg-badge-provisional-border: #F3D18C;
  --lg-badge-provisional-ink: #8A5300;

  /* INSUFFICIENT_INPUTS ("INSUFFICIENT INPUTS") & UNAVAILABLE ("UNAVAILABLE") */
  --lg-badge-unavailable-bg: #FDF2ED;
  --lg-badge-unavailable-border: #F0C4B4;
  --lg-badge-unavailable-ink: #9A3412;

  /* INSPECT: actionable anomaly or threshold alert badge */
  --lg-badge-inspect-bg: #FCECE9;
  --lg-badge-inspect-border: #F2B8AE;
  --lg-badge-inspect-ink: #9F2B1C;

  /* ------------------------------------------------------------------
   * 5. 12-Color Living-Map Crop & Infrastructure Palette
   * ------------------------------------------------------------------ */
  --lg-map-wheat: #D9A441;          /* 1. Wheat Ochre */
  --lg-map-corn: #4F9D54;           /* 2. Corn Leaf */
  --lg-map-soy: #789E7A;            /* 3. Soy Sage */
  --lg-map-rice: #2A8C82;           /* 4. Rice Teal */
  --lg-map-cotton: #E5EAEF;         /* 5. Cotton Mist */
  --lg-map-orchard: #8C5D8A;        /* 6. Orchard Plum */
  --lg-map-pulse: #C96D4B;          /* 7. Pulse Terracotta */
  --lg-map-fallow: #A88463;         /* 8. Fallow Clay */
  --lg-map-water: #2563EB;          /* 9. Water / Irrigation Cobalt */
  --lg-map-track: #64748B;          /* 10. Access Track Slate */
  --lg-map-structure: #334155;      /* 11. Structure Charcoal */
  --lg-map-hazard: #DC2626;         /* 12. Safety Hazard Red */

  /* ------------------------------------------------------------------
   * 6. Typography, Spacing, Radii & Motion
   * ------------------------------------------------------------------ */
  --lg-font-heading: "Plus Jakarta Sans", "Inter", system-ui, sans-serif;
  --lg-font-sans: "Inter", system-ui, sans-serif;
  --lg-font-mono: "JetBrains Mono", ui-monospace, monospace;

  --lg-space-1: 4px;
  --lg-space-2: 8px;
  --lg-space-3: 12px;
  --lg-space-4: 16px;
  --lg-space-5: 20px;
  --lg-space-6: 24px;
  --lg-space-8: 32px;
  --lg-space-10: 40px;
  --lg-space-12: 48px;

  --lg-radius-control: 8px;         /* Inputs, buttons, select menus */
  --lg-radius-surface: 12px;        /* Cards, drawer sections */
  --lg-radius-overlay: 14px;        /* Floating map toolbars & legends */
  --lg-radius-pill: 9999px;         /* Epistemic badges, status pills */

  --lg-motion-duration: 150ms;
  --lg-motion-ease: cubic-bezier(0.2, 0, 0, 1);
}
```

### Epistemic Badge & Chart Visual Encoding Matrix
To ensure colorblind and print-safe separation between modeled estimates and physical measurements, epistemic state MUST be communicated by **both** badge label and chart/series styling:

| `EpistemicBadge` Enum | Verbatim UI Label | `DataKind` Origins | Pill Palette (Bg / Border / Ink) | Time-Series Chart Encoding |
|---|---|---|---|---|
| `ESTIMATED` | `ESTIMATED` | `satellite_derived`, `global_model`, `forecast`, `reanalysis` | `#EEF2F8` / `#CBD5E1` / `#334155` | **Dashed line** (`4 3`) + **hollow circle markers** (`fill: #FFFFFF`) |
| `MEASURED` | `MEASURED` | `observed`, `lab_measured` | `#E7F6EE` / `#A7DFC1` / `#14532D` | **Solid line** + **filled markers** |
| `SYNTHETIC` | `SYNTHETIC` | `simulated` | `#F3EFFA` / `#D8CCF0` / `#5B3E96` | **Dotted line** (`2 2`) + **square hollow markers** |
| `PROVISIONAL` | `PROVISIONAL` | Uncalibrated screening rule / preliminary output | `#FEF6E6` / `#F3D18C` / `#8A5300` | Amber rule threshold band with verbatim `PROVISIONAL` tag |
| `INSUFFICIENT_INPUTS` | `INSUFFICIENT INPUTS` | Missing mandatory calculation inputs | `#FDF2ED` / `#F0C4B4` / `#9A3412` | No plotted curve; render explicit missing-fields callout |
| `UNAVAILABLE` | `UNAVAILABLE` | Cloud-masked scene or failed quality gate | `#FDF2ED` / `#F0C4B4` / `#9A3412` | Gap in line series with hollow break marker (never interpolate across gap) |

---

## 4. Typography, Spacing & Elevation Discipline

### Font Stack & Numeric Discipline
Load all three families via `next/font/google` in Phase 2/3 (`apps/web/src/app/layout.tsx`):
1. **Headings (`Plus Jakarta Sans`):** Page titles, drawer headers, and parcel names (`font-weight: 600–700`, `letter-spacing: -0.02em`).
2. **UI Controls & Body (`Inter`):** Navigation, labels, tooltips, methodology notes, and forms (`font-weight: 400–600`).
3. **Tabular & Scientific Data (`JetBrains Mono`):** MUST enforce `font-variant-numeric: tabular-nums` on **every**:
   - Parcel area and perimeter (`14.82 ha`, `1,640 m`)
   - WGS84 coordinates (`22.3024° N, 70.8012° E`)
   - Spectral index statistics (`NDVI 0.642`, `NDMI 0.284`, `valid_pixel_fraction 0.96`)
   - Weather, $ET_0$, $ET_c$, depletion, and GDD values (`4.8 mm/day`, `ΔT 3.2 °C`)
   - Economic metrics and lot quantities (`$412.50/ha`, `18.4 kg`)
   - UTC timestamps (`2026-07-14T05:26:51Z`) and entity IDs (`LG-P04-2026-01`)

### Iconography
- Use open-licensed **`lucide-react`** icons exclusively.
- Standardized stroke width: **`1.75px`** across all rail icons, toolbar buttons, and feature markers.
- Pair every icon-only toolbar button with an `aria-label` and a keyboard-shortcut hint tooltip.

### Spacing Grid, Radii & Nesting Depth
- **4px / 8px Spacing Grid:** All padding, gaps, and margins snap to multiples of `4px` (`4, 8, 12, 16, 20, 24, 32, 40, 48`).
- **Border Radii:**
  - `8px`: Buttons, text inputs, dropdown triggers, compact inline alerts.
  - `12px`: Inspection drawer cards, farm summary panels, modal dialogs.
  - `14px`: Floating map overlays (layer switcher, search jump pill, legend card, timeline scrubber).
  - `9999px`: Epistemic badges, status pills, zoom-aware map alert chips.
- **Max Card Nesting Depth = 2:** Never nest bordered cards three levels deep (`Page -> Card -> Sub-card` is the hard ceiling; use `1px solid #E2E5DD` hairline dividers inside a sub-card instead of another bordered box).
- **Border-First Elevation:** Standard page panels and drawers use flat `1px solid #E2E5DD` borders with `box-shadow: none`. Reserve `0 8px 24px rgba(20, 28, 22, 0.10)` strictly for floating map overlays using `rgba(255, 255, 255, 0.96)` over satellite tiles.

---

## 5. MapLibre Cartography & Spectral Ramp Specification

These rules govern MapLibre GL JS style layers in Phase 5, Phase 6 (`/demo`), and Phase 7 (`NDVI`/`NDMI`/`EVI`/`NDRE`/`NDWI` raster overlays).

### Parcel Polygon Paint States
Every parcel renders with a crisp inner border and subtle dark outer casing so pale crops (such as Cotton Mist `#E5EAEF`) remain legible against both sunlit soil and light vector basemaps:

| State | Fill Opacity | Inner Stroke | Outer Casing / Halo | Extra Indicator |
|---|---|---|---|---|
| **Default** | `20%` crop color (`22%` when satellite imagery basemap is active) | `1.5px` `#FFFFFF` | `3px` `rgba(20, 28, 22, 0.35)` | — |
| **Hover** | `30%` crop color | `2px` `#FFFFFF` | `3.5px` `rgba(20, 28, 22, 0.45)` | Non-blocking pill tooltip (`Name · ha · Crop`) |
| **Selected** | `26%` crop color | `2.5px` `#1DB954` | `1px` `#FFFFFF` inner halo between fill and `#1DB954` stroke | Opens Right Inspection Drawer |
| **Alert (`INSPECT`)** | Default or Selected fill | `1.5px` `#FFFFFF` | `#C23B22` dashed outer ring (`line-dasharray: [3, 2]`, `2px`) | Centroid `INSPECT` badge chip (`lucide-react` `AlertTriangle`, never color-only) |

### Zoom-Aware Labeling Rules
- **Zoom `< 12`:** Render aggregated **farm cluster pins** (`#155734` pill with white parcel count in `JetBrains Mono`) instead of individual parcel labels.
- **Zoom `12–13`:** Render **parcel name only** (`11px`, `Plus Jakarta Sans` `600`, `#FFFFFF` text with `1.5px` `#141C16` halo, `text-allow-overlap: false`).
- **Zoom `>= 14`:** Render **parcel name** plus **monospace subtitle** (`14.8 ha · Wheat`, `10px` `JetBrains Mono`, `#FFFFFF` with `1.5px` `#141C16` halo).

### Spectral Color Ramps (Distinct & Colorblind-Aware)
Parcel-clipped RGBA WebP overlays generated by `apps/worker` MUST use distinct ramps so vegetation vigor and canopy water stress are never visually confused:

| Index | Formula & Role | Color Ramp Stops (Low -> High) | Mandatory Legend Disclosure |
|---|---|---|---|
| **NDVI** | `(B08 - B04) / (B08 + B04)` — Canopy vigor | `#C85A32` (low) -> `#EAB308` -> `#84CC16` -> `#15803D` (high) | `10m native` · `ESTIMATED` |
| **NDMI** | `(B08 - B11) / (B08 + B11)` — **Default canopy water index** | `#D97706` (dry) -> `#E5E7EB` (neutral) -> `#0284C7` -> `#1E3A8A` (high moisture) | `20m native SWIR` · `bilinear` · `ESTIMATED` |
| **NDRE / EVI** | Red-edge chlorophyll / enhanced vegetation | `#B45309` -> `#FACC15` -> `#65A30D` -> `#166534` | Compact **`20m native red-edge`** badge directly inside legend whenever displayed |
| **NDWI** | `(B03 - B08) / (B03 + B08)` — **Open water body detection only** | `#F0F2EC` -> `#93C5FD` -> `#2563EB` -> `#1E3A8A` | `10m native` · `Open-water only` · `ESTIMATED` |

> **NDMI vs. NDWI Terminology Lock:** Never label canopy moisture `(B08 - B11) / (B08 + B11)` as `NDWI`. Always display `NDMI` for canopy water and reserve `NDWI` strictly for open water surfaces (ponds, flooded basins, canals).

### Permanent Farm Features (`farm_features`)
- **Linear Features** (`canal`, `access_track`): `2px` semantic stroke (`#2563EB` for canals, `#64748B` for access tracks) over a `4px` `#FFFFFF` casing.
- **Point Features** (`borewell`, `pond`, `pump_house`, `weather_station`, `storage_shed`, `boundary_hazard`): `24px` `#FFFFFF` circular marker with a `1.5px` semantic category border from the 12-color palette and a centered `13px` `lucide-react` icon (`strokeWidth={1.75}`).

---

## 6. Component Anatomy, Density, Motion & Keyboard Shortcuts

### Button Restraint Rule
Display **at most one solid `#155734` primary button per visible panel or viewport** (e.g., `Draw parcel` in the empty workspace, or `Save visit` inside an active form). All secondary actions (`Export GeoJSON`, `Inspect pass`, `Cancel`) use `#F0F2EC` muted fills or `1px solid #E2E5DD` outline buttons.

### FieldMargin-Style Parcel Rail Row (3 Tight Lines)
Inside the Parcel List / Farm Switcher rail, every parcel row obeys a compact 3-line anatomy:

```text
+--------------------------------------------------+
| North Ridge P4                         14.82 ha  |  <- Line 1: Name (Plus Jakarta Sans 600) + right-aligned tabular-nums area
| Winter Wheat · Tillering                         |  <- Line 2: Current Crop · Stage (#4A554E)
| Prev: Soybean                           [dot]    |  <- Line 3: Muted Prev: <Last Season Crop> (#647068) + single status dot
+--------------------------------------------------+
```

- Keep vertical row padding tight (`10px 12px`) with `1px solid #E2E5DD` bottom dividers and `#E7F2EC` background when selected.
- Never cram spectral sparklines, 4 badges, and multi-line descriptions into a single rail row; defer analytical details to the Right Inspection Drawer.

### 3-Zone Spatial Layout, Responsive Breakpoints & Protected Corner Lanes

#### Route Coverage (Aligned with `docs/ARCHITECTURE.md`)
- **Public & Legal:** `/`, `/demo`, `/legal/terms`, `/legal/privacy`, `/legal/data-attributions`
- **Authentication:** `/login`, `/signup`, `/verify-email`, `/forgot-password`, `/reset-password`
- **Authenticated Workspace:** `/app`, `/app/farms/[farmId]`, `/app/parcels/[parcelId]`, `/app/parcels/[parcelId]/map`, `/app/parcels/[parcelId]/scouting`, `/app/seasons/[seasonId]`, `/app/compare`, `/app/research`, `/app/settings/profile`, `/app/settings/farm`, `/app/settings/notifications`, `/app/settings/privacy`

#### Breakpoint Matrix

| Viewport Target | Layout Behavior | Map Share | Drawer / Sheet Anatomy |
|---|---|---|---|
| **Desktop Wide (`1440x900`)** | 3-zone: `56px` left rail + center map + `400px` right inspection drawer | `984px` (`68.3%` with drawer open; `96.1%` when drawer collapsed) | **Rule:** On desktop workspace default (`1440px` / `1280px`), map canvas commands `>= 70%` viewport width (`380px` max drawer at `1280px` or collapsible drawer; at `1440px`, `56px` rail + `376px` drawer leaves `1008px = 70.0%` map!) |
| **Desktop Standard (`1280x800`)** | 3-zone: `56px` left rail + center map + `328px–360px` drawer (`328px` keeps map at `896px = 70.0%`, or drawer overlays/collapses via `Esc`) | `>= 70%` (`>= 896px`) | Compact drawer padding (`12px`), single-column metric cards |
| **Tablet (`768x1024`)** | `56px` left rail + full-bleed map; drawer converts to slide-over overlay (`360px`) or bottom sheet | `92.7%` base canvas | Dismissible overlay sheet with `Esc` or backdrop tap |
| **Mobile (`390x844`)** | Full-bleed map + bottom navigation bar + snap-height bottom sheet | `100%` behind sheet | 3 snap heights: **Collapsed (`22%`)**, **Half (`50%`)**, **Expanded (`90%`)**; `>= 44px` tap targets for outdoor field use |

> **70% Map Viewport Invariant:** On desktop (`>= 1024px`), ensure `mapWidth >= 0.70 * viewportWidth`. At `1440px`, use `56px` rail + `<= 376px` drawer (`1008px = 70.0%` map). At `1280px`, either constrain the docked drawer to `328px` (`896px = 70.0%` map) or allow the `360–400px` drawer to auto-collapse on initial overview so the map commands `>= 70%` of the workspace width at all times.

#### Protected Corner Lanes & Z-Index Stack
MapLibre native controls (navigation compass/zoom, scale bar, OSM/Copernicus attribution) MUST NEVER overlap floating toolbars, parcel search pills, or the timeline scrubber:
- **Top-Left Lane (`top: 16px; left: 16px`):** Parcel jump search pill (`/`) + active layer / spectral index selector.
- **Top-Right Lane (`top: 16px; right: 16px`):** Draw parcel (`D`), add farm feature (`F`), and MapLibre navigation/compass control stacked horizontally or cleanly below (`>= 12px` gap).
- **Bottom-Left Lane (`bottom: 16px; left: 16px`):** Satellite acquisition timeline scrubber (`[` / `]`) + MapLibre scale bar (`bottom: 64px` or inline above attribution).
- **Bottom-Right Lane (`bottom: 16px; right: 16px`):** Spectral legend card (`NDVI`/`NDMI` ramp + `20m native red-edge` badge when applicable) positioned strictly above MapLibre's OSM/Copernicus attribution control (`>= 12px` vertical clearance).

| Layer | `z-index` | Element |
|---|---|---|
| Base Canvas | `0` | MapLibre GL JS canvas & RGBA WebP overlay layers |
| Map Controls | `10` | MapLibre native zoom/compass, scale bar, attribution |
| Floating Corner Lanes | `20` | Parcel jump `/`, Draw/Feature tools `D`/`F`, Timeline scrubber `[`/`]`, Legend card |
| Persistent Chrome | `30` | Left slim navigation rail (`56px`), Right contextual inspection drawer (`360–420px`) / Mobile snap sheet |
| Hover & Popovers | `40` | Non-blocking map hover pill tooltips, select menus, Methodology (`M`) quick popover |
| Blocking Modals | `50` | Confirmation dialogs, CSV import wizard, Export bundle modal |

### Motion & Skeleton Specification
- **Curve & Timing:** `transition-duration: 150ms; transition-timing-function: cubic-bezier(0.2, 0, 0, 1);` for drawer toggles, tab switches, hover states, and pill expansions.
- **Zero Spring / Bounce:** Never use bouncy cubic-beziers (`> 1.0` overshoot) or spring physics.
- **Skeletons:** Match exact container height of loaded metric cards and chart plots (`#F0F2EC` flat pulse `opacity: 0.6 -> 1.0`) to prevent Cumulative Layout Shift (CLS). Respect `@media (prefers-reduced-motion: reduce)`.

### Deterministic Keyboard Shortcuts

| Key | Action | Scope |
|---|---|---|
| `D` | Activate **Draw parcel** polygon mode | Map workspace (ignored when typing in `<input>`/`<textarea>`) |
| `F` | Activate **Add farm feature** placement mode | Map workspace |
| `/` | Focus **Parcel jump / quick search** input | Global workspace |
| `[` / `]` | Step backward / forward through Sentinel-2 acquisition dates | Map & Indices view |
| `M` | Toggle **Methodology & Provenance** inspector drawer | Global workspace |
| `Esc` | Close active inspection drawer, cancel draw/feature mode, or blur search | Global |

---

## 7. Brand Voice & Agronomic Microcopy Library

LoamGrid writes like an experienced field agronomist: direct, quantitative, honest about uncertainty, and free of marketing superlatives.

### Before / After Copy Discipline

| Context | Rejected AI-Slop Copy | Approved LoamGrid Copy |
|---|---|---|
| **Landing / Hero** | *"Revolutionize your farm with seamless AI-powered satellite insights!"* | *"Map parcels, inspect cloud-masked Sentinel-2 indices, and track field operations with full source provenance."* |
| **Empty Parcel State** | *"Unlock the future of precision agriculture by creating your first field!"* | *"No parcels mapped yet. Draw a parcel boundary or upload GeoJSON/KML to calculate area and start weather syncing."* |
| **Disease Screening Rule** | *"Alert: High fungal blight risk detected! Spray immediately."* | *"PROVISIONAL — Uncalibrated screening rule triggered: 48h RH >= 85% and Tavg 18–24 °C. Inspect lower canopy before scheduling treatment."* |
| **Soil Baseline Card** | *"Your soil organic carbon is 9.1 g/kg."* | *"ESTIMATED (250 m SoilGrids v2.0, 0–5 cm): 9.1 g/kg (Q0.05–Q0.95: 5.4–14.2 g/kg). Modeled baseline; not a lab assay."* |

### Canonical Action Labels
- `Draw parcel` *(Primary button `#155734`)*
- `Log visit` *(Primary scouting form submit or secondary rail trigger)*
- `Add lab test` *(Opens strictly separated `lab_measured` assay form / CSV importer)*
- `Inspect pass` *(Opens Sentinel-2 scene SCL mask & pixel coverage breakdown)*
- `Export GeoJSON` *(Triggers presigned export download)*

### 5-State Panel Copy Matrix

| State | Canonical UI Copy |
|---|---|
| **`loading`** | *"Loading parcel records and provenance metadata..."* *(Render height-matched `#F0F2EC` skeleton)* |
| **`empty`** | *"No soil lab assays recorded for this parcel. Add a lab test or import a lab CSV to compare against the 250 m SoilGrids baseline."* |
| **`stale`** | *"Showing cached Open-Meteo forecast from `2026-07-14T06:00:00Z` (14h old). Upstream refresh pending."* |
| **`provider_unavailable`** | *"Planetary Computer STAC did not respond (`503 provider_unavailable`). Existing verified passes remain available; retry sync shortly."* |
| **`error + retry`** | *"Unable to load water balance (`request_id: req_9a81f2`). Retry request."* + `Retry` button |

### Honest Scientific & Operational State Banners
- **Cloud-Masked Sentinel-2 Scene (`UNAVAILABLE`):**
  - Badge: `UNAVAILABLE`
  - Copy: *"Scene `2026-07-19` excluded: valid unmasked pixels `11.9%` (`0.1189`), below the `60.0%` (`0.60`) SCL threshold due to cloud/shadow classes. No interpolated index calculated."*
- **FAO-56 Missing Inputs (`INSUFFICIENT_INPUTS`):**
  - Badge: `INSUFFICIENT INPUTS`
  - Copy: *"Insufficient inputs to compute crop $ET_c$ and root-zone depletion. Missing: `season.sowing_date`, `crop_preset.kc_curve`, `soil.available_water_capacity_mm_per_m`. Reference $ET_0$ remains visible above."*
- **Render Free-Tier Cold-Wake Notice (`< 512 MB` API Control Plane):**
  - Copy: *"Control plane waking from idle sleep (`~20–40s`). Cached map parcels remain readable; pending sync will resume automatically."*
- **Virtual Telemetry Simulator Banner (`SYNTHETIC`):**
  - Badge: `SYNTHETIC`
  - Copy: *"SYNTHETIC STREAM — Generated by LoamGrid deterministic simulator (`is_simulated=true`). Do not use for irrigation or operational field decisions."*

---

## 8. Visual & Anti-Slop QA Checklist (Phases 3, 6, 17)

Every developer and AI coding agent MUST verify all **10 pass/fail gates** before merging any frontend PR:

1. **Strict Light-Mode Audit:** Zero `dark:*` classes, zero `prefers-color-scheme: dark` blocks, and `#F7F8F5` / `#FFFFFF` daylight tokens applied consistently across every route and chart.
2. **Banned Aesthetics & Copy Scan:** Zero purple/indigo/cyan gradients, zero glassmorphism blobs, zero 3D illustrations, zero emojis in UI chrome, zero hype words, zero fake testimonials, and zero uncalibrated percentage dials.
3. **Typography & Tabular Numerals:** Headings use `Plus Jakarta Sans`, body uses `Inter`, and every area, coordinate, index, weather metric, cost, and UTC timestamp renders in `JetBrains Mono` with `font-variant-numeric: tabular-nums`.
4. **Provenance & Epistemic Separation:** Every scientific card displays its verbatim `epistemic_badge` (`ESTIMATED`, `MEASURED`, `SYNTHETIC`, `PROVISIONAL`, `INSUFFICIENT INPUTS`, or `UNAVAILABLE`), `source_name`, and `observed_at`; `global_model` SoilGrids rows never blend with `lab_measured` rows.
5. **Chart & Spectral Honesty:** `ESTIMATED` series use dashed lines + hollow markers vs. `MEASURED` solid lines + filled markers; `NDMI` vs. `NDWI` are strictly separated; `NDRE`/`EVI` legends display the `20m native red-edge` badge.
6. **Honest Missing / Cloud-Masked States:** Cloud-masked scenes show `UNAVAILABLE` (never `0` or interpolated means); missing FAO-56 or economics inputs show `INSUFFICIENT INPUTS` naming exact `missing_inputs`.
7. **Map Viewport & Corner Lanes:** Desktop map canvas occupies `>= 70%` viewport width; MapLibre controls, corner search/toolbars, timeline scrubber, and legends have `>= 12px` clearance with zero overlap at `1440x900` and `1280x800`.
8. **Mobile Field Ergonomics:** At `390x844`, the bottom sheet snaps cleanly (`22%` / `50%` / `90%`) and interactive field logging buttons meet `>= 44px` minimum touch target size.
9. **Button Restraint & Card Nesting:** Maximum one solid `#155734` primary button per visible panel/viewport; maximum card nesting depth `<= 2`; zero `box-shadow` on non-map page cards.
10. **Keyboard Shortcuts & Contrast:** Shortcuts `D`, `F`, `/`, `[`, `]`, `M`, and `Esc` function deterministically without firing inside text inputs; automated axe/WCAG AA audit reports zero contrast failures.
