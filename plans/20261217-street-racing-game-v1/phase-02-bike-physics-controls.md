# Phase 02 — Bike Physics, Controls, Camera

Context: [architecture §5, §10.1](../../docs/system-architecture.md)

## Requirements
- Arcade bike: one dynamic body, front/rear wheel raycasts with spring-damper suspension.
- W accelerate, S brake/decelerate (reverse at near-zero speed optional), A/D steer with speed-scaled yaw, visual lean.
- Enter = nitro: boost for `nitroDuration`, then `nitroCooldown`; ignored while cooling down.
- Upright stabiliser while riding; released on crash.
- Chase camera with speed-based FOV and smoothing.
- `BikeStats` → physics parameters mapping; `SPEC_STATS` defined for future multiplayer.

## Files
- `packages/sim/src/bike/{controller.ts, suspension.ts, nitro.ts, stabilizer.ts, crash.ts}`
- `packages/shared/src/catalog/{bikes.ts, components.ts, stats.ts}` (`computeStats(bike, levels)`)
- `apps/client/src/render/{bike-view.ts, chase-camera.ts}`

## Steps
1. Wheel raycasts + suspension forces; tune on a flat test map with ramps and bump colliders.
2. Drive/brake/drag model capped by `topSpeed`; lateral grip damping by tire grip.
3. Steering torque + lean (render-only) + stabiliser.
4. Nitro state machine (ready → active → cooldown) and events for HUD/audio.
5. Crash detection from contact force events above threshold.
6. `computeStats` with component levels clamped to 0–3.
7. Debug panel (lil-gui) to tune constants live; copy final values into catalog.

## Validation
- Tests: nitro cannot trigger during cooldown; top speed respected; level 4 rejected by `computeStats`.
- Manual: hitting a speed bump at speed gives a visible hop; bike never falls over without a crash.

## Risks
- Feel tuning takes time — timebox and keep constants data-driven.
