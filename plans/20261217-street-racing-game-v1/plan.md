# Plan — Street Racing Game v1 (single-player + accounts)

Status: In progress · Created 2026-12-17
Architecture: [docs/system-architecture.md](../../docs/system-architecture.md)

## Goal

A playable browser game: you plus 7 bots race on one street track (Vietnamese town), with WASD + Space swing + Enter nitro, combat, living streets (traffic, pedestrians, dogs, cows, bumps), and a garage where race winnings buy bikes and upgrades (≤ 3 levels per component), saved to an account. The code is built so online multiplayer can be added later without rewriting gameplay.

## Phases

| # | Phase | Depends on | Est. | Status |
|---|---|---|---|---|
| 01 | [Foundation: monorepo, renderer, Rapier, fixed-step sim](phase-01-foundation.md) | — | 1 wk | ✅ 2026-12-17 |
| 02 | [Bike physics, controls, camera](phase-02-bike-physics-controls.md) | 01 | 2 wk | ✅ 2026-12-17 |
| 03 | [Realistic look-dev, references, Blender pipeline](phase-03-art-reference-blender-pipeline.md) — bike references done ([bike-design.md](../../docs/bike-design.md)) | — (parallel with 01–02) | 5 wk | ◐ pipeline, look-dev and first asset set done 2026-12-17; 9 bikes remain |
| 04 | [Track 1 + living street](phase-04-track-and-ambient-world.md) | 02, 03 | 5 wk | ◐ built 2026-12-17; browser look-match and a 60 fps lap check remain |
| 05 | [Combat: weapons, swing side, knockdown](phase-05-combat.md) | 02 | 1.5 wk | ✅ 2026-12-17; feel tuning with bots in phase 06 |
| 06 | [Bots + race flow (8 riders)](phase-06-bots-and-race-flow.md) | 04, 05 | 2 wk | ◐ built 2026-12-17; traffic halved 2026-12-18; bots still fall ≈ 4 times a lap and lose time behind traffic |
| 07 | [Backend: accounts, economy, garage](phase-07-backend-economy-garage.md) | 01 (API), 06 (results) | 2 wk | ☐ |
| 08 | [UI, HUD, audio, performance, release](phase-08-ui-audio-polish-release.md) | 06, 07 | 2 wk | ☐ |
| 09 | [More global tracks](phase-09-more-tracks.md) | 08 | 4–5 wk / track | ☐ |
| 10 | [Online multiplayer](phase-10-multiplayer.md) | 08 | 4–6 wk | ☐ (future) |

Critical path: 01 → 02 → 04 → 06 → 08. Phase 03 (art) and 07 (backend) run in parallel with gameplay work.

Realistic art is the largest cost and risk in the project: realistic people, animals and streets need roughly 2× the art time of the earlier low-poly plan. v1 is now about **20–22 weeks** for one person doing code and art (about 14 weeks if art runs fully in parallel with code); more art help (or bought CC0/licensed asset packs for generic props) shortens it.

## v1 Acceptance Criteria

- [ ] Runs in current Chrome, Firefox, Safari, Edge on desktop; Track 1 holds 60 fps on each quality preset's target hardware (architecture §9.2): High on a mid-range discrete GPU / Apple M2, Low on an integrated GPU.
- [ ] Track 1 looks like a real street: PBR materials, baked lighting, realistic people, animals and vehicles; garage reachable after ≤ 40 MB download.
- [ ] WASD steers/accelerates/brakes; Space swings toward the side of the closest opponent; Enter fires nitro and shows its cooldown.
- [ ] 8 riders start a 3-lap race; positions, laps, finish and results screen work.
- [ ] Weapon hits damage riders; knockdowns and crashes put the rider back on the bike.
- [ ] Track has traffic, pedestrians, joggers, dogs, cows, shops and speed bumps; hitting them crashes the rider.
- [ ] Account sign-up/in; race payout is computed server-side; buying bikes and upgrading components (max 3) persists.
- [ ] `packages/sim` has no DOM/Three.js imports, runs headless in Vitest, and replays identically from seed + inputs.
- [ ] All Blender sources and the export pipeline are in the repo; `pnpm assets:build` regenerates every runtime asset.

## Cross-cutting Rules

- Gameplay numbers (stats, weapons, prices) live in `packages/shared/catalog`; never hard-code them in client or API.
- Every new mechanic gets a headless sim test.
- Real photos are references only; record source + license in `assets/references/*/SOURCES.md`.
- Original title, characters and art — nothing borrowed from existing games in the genre.

## Open Questions (do not block phases 01–04)

1. Weapon acquisition: garage loadout, on-track pickup, or steal on knockdown? (affects phase 05)
2. Always respawn, or DNF after N knockdowns? (phase 06)
3. Gamepad / touch support timing? (phase 08)
4. Monetization: none or cosmetics only? (phase 07)
