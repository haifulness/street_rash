# Phase 08 — UI, HUD, Audio, Performance, Release

Context: [architecture §2, §9.2](../../docs/system-architecture.md)

## Requirements
- Menus (React): title, sign in, garage (bike list, 3-pip upgrade bars per component, stat preview), track select, settings (volume, key display, quality).
- HUD: speed, position x/8, lap, health bar, nitro meter with cooldown, minimap, hit/knockdown callouts.
- Audio: engine pitch by speed/RPM per bike, nitro, swing/hit/glass break, crash, ambient street loop per track (horns, vendors, dogs, cows).
- Performance: 60 fps on each preset's target hardware (architecture §9.2); presets control resolution scale, shadows, AO, bloom/motion blur, draw distance, agent density, LOD bias; auto-detect GPU tier on first run; dynamic resolution to hold frame rate; loading screen with streaming progress.
- Release: deploy client to CDN and API to host; error reporting.

## Files
- `apps/client/src/ui/{menus/*, garage/*, hud/*}`, `apps/client/src/audio/*`, `apps/client/src/perf/quality.ts`

## Steps
1. HUD wired to sim events.
2. Garage UI against API (optimistic update, rollback on error).
3. Audio system and mix.
4. Profile on target hardware; fix top 3 hotspots; set preset defaults by GPU tier.
5. Playwright smoke: load → start race → finish (bots-only spectate mode) → results.
6. Deploy; update docs.

## Validation
- v1 acceptance criteria in [plan.md](plan.md) all pass.
