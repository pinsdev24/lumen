# 0012. A small design system for the frontend

- Status: accepted
- Date: 2026-12-09

## Context

Each feature styled itself with ad hoc Tailwind classes: four kinds of border, raw
`red-600` / `emerald-500` / `amber-500` for status, and the same table, chip and button
markup repeated with small differences. The app worked but did not read as one product,
and every new view had to re-decide spacing, colour and motion.

## Decision

- Design tokens live in `frontend/src/app/globals.css` as CSS variables mapped into
  Tailwind's theme: one neutral ramp (`background`, `surface`, `subtle`, `foreground`,
  `muted`, `faint`), translucent `border` / `border-strong`, one `accent`, three status
  hues (`success`, `warning`, `danger`), chart colours and two elevations
  (`shadow-card`, `shadow-raised`). Light and dark switch with `prefers-color-scheme`.
- Elevation is a hairline ring plus a soft shadow rather than a solid border, so cards
  sit on the page instead of being outlined on it.
- Type is Geist Sans and Geist Mono, self-hosted through the `geist` package, so builds
  need no network. Mono is used only for numbers, ids, models and timings.
- Shared primitives sit in `frontend/src/components/ui/` (`Button`, `SegmentedControl`,
  `StatusDot`, `Disclosure`, `SectionHeader`, `SkeletonLines`, `Kbd`, icons). Features
  compose them rather than restyling.
- Motion is short and purposeful (enter fades, a gliding selection pill, bars that grow
  in, press feedback on buttons) and is switched off under `prefers-reduced-motion`.
- The graph canvas reads its ink, accent and surface colours from the same tokens.

## Consequences

- A new view should use tokens and primitives; a raw palette colour in a feature is a
  smell.
- Changing the accent or the neutrals is a one-file change.
- Adds one runtime dependency (`geist`, fonts only).
