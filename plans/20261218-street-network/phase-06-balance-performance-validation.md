# Phase 06 — Balance, performance and validation

## Requirements

- **Route balance:**
  - Time every branch with the autopilot bot at full skill, clean, 20 runs per seed.
  - Each alternative must be within 3% of the main way; adjust lengths or clutter until it is.
- **Bot behaviour:**
  - Falls per lap are no higher than today's.
  - Over 50 seeded races, every branch is used.
  - No bot is stuck more than 3 s at a junction.
- **Performance:**
  - The same frame-rate targets on both quality presets.
  - Draw calls, visible chunks and props measured at the square (the densest place) and at the figure-8 (two levels in view).
  - Proxy LODs added where needed.
- **Validation in `check-tracks`:**
  - Gates are only on shared route.
  - Branches connect at both ends, and lane `next` links resolve.
  - Every junction with a signal has lights placed.
  - Height changes stay within grade limits.
  - No road corridor overlaps a building box.
- **Docs:** update `docs/system-architecture.md`:
  - track format v2
  - route projection
  - route choice
  - signals
  - the street network in the Streets section

## Files

- `assets/scripts/check-tracks.ts`, `packages/sim/test/*` (route balance and bot coverage as slow tests behind a flag), `docs/system-architecture.md`.

## Done when

- Every acceptance criterion in [plan.md](plan.md) is checked.
