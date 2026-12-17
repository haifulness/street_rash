# Phase 02 — Bike Physics, Controls, Camera

Status: ✅ 2026-12-17 (branch `feat/bike-physics`)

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

## Outcome
- Stats: `computeStats(bikeId, levels)` in `packages/shared/src/catalog` maps the 11 bikes' 1–10 ratings plus upgrade levels (max 3, enforced) to physical stats. Multiplayer uses the frozen `SPEC_STATS`.
- Bike: one rigid body per bike. Two swept-ball wheel probes (`castShape`) feed a spring-damper suspension with a bump stop. Driving is arcade-style: rear-wheel drive with a top-speed taper, brake then reverse, a lateral grip cap, yaw steering limited by grip, and a roll stabilizer. Lean is visual only.
- Nitro fires on the key press, then active → cooldown. Crashes come from an impact (horizontal speed loss above the bike's `crashSpeedLoss`) or a fall (tilt > 65°). Respawn is 2.5 s later at the last safe point.
- The damper uses the rate of compression change, not body velocity, so bumps rising under a wheel are felt: a 7.5 cm bump gives about a 5 cm hop at 40–90 km/h.
- Rapier findings:
  - Shape casts miss intermittently against very large boxes, so `buildMap` rejects half-extents above 500 m; tile big ground.
  - Hard CCD leaves stale velocity after a wall hit; soft CCD is used instead.
  - A chassis set too low snags ramp lips, so the collider sits about 35 cm above the ground.
- Client:
  - Placeholder bikes built at each model's real dimensions (wheel spin, fork steer, suspension, lean).
  - Chase camera locked to the bike: only heading and height are smoothed; FOV widens with speed and nitro.
  - HUD: speed, nitro meter, crash notice.
  - Dev-only lil-gui tuning panel; `?bike=<id>` picks the player's bike.
- Performance: one sim tick with 8 bikes takes about 0.05 ms. The client runs at 120 fps on WebGPU (M-series).
- Tests: 32 sim tests (suspension, drive, steering, nitro, crashes, jumps, determinism) and 12 client tests.

## Follow-ups
- Feel tuning with a real track (phase 04); add camera shake on bumps and landings.
- Opponents stay parked until bots arrive (phase 06).
