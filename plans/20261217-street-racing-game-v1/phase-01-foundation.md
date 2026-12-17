# Phase 01 — Foundation

Status: ✅ Done 2026-12-17

Context: [architecture §2–4](../../docs/system-architecture.md)

## Requirements
- pnpm monorepo with `apps/client`, `apps/api`, `packages/sim`, `packages/shared`, `packages/track-format`.
- Client boots a Three.js scene with Rapier initialised (WASM) and a fixed 60 Hz sim loop with render interpolation.
- Keyboard input mapped to an `InputCommand` per tick.

## Files to create
- `package.json`, `pnpm-workspace.yaml`, `tsconfig.base.json`, ESLint/Prettier config
- `packages/sim/src/{world.ts, loop.ts, rng.ts, input.ts, events.ts}`
- `packages/shared/src/{types.ts, catalog/index.ts}`
- `apps/client/src/{main.ts, render/scene.ts, render/interpolate.ts, input/keyboard.ts}`
- `apps/api/src/server.ts` (health route only)

## Steps
1. Scaffold workspace, strict TS, Vitest in every package.
2. `sim`: create Rapier world, seeded RNG, `step(inputs[])` at fixed dt, event queue.
3. Enforce boundary: lint rule forbidding `three`/DOM imports in `packages/sim`.
4. `client`: Vite app, accumulator loop, interpolate body transforms into Three.js meshes (boxes for now).
5. Keyboard: W/S/A/D/Space/Enter → `InputCommand { throttle, brake, steer, swing, nitro }`; Esc pause.
6. CI (GitHub Actions): typecheck, lint, test.

## Validation
- Vitest: same seed + input log → identical body transforms after 1,000 ticks.
- Box falls and rests on a plane in the browser at 60 fps.

## Risks
- Rapier WASM init in Vite: use `rapier3d-compat` (base64 WASM) to avoid loader config.

## Outcome
- Workspace: pnpm 10, TypeScript 6 (typescript-eslint does not support TS 7 yet), Vite 8, Vitest 5, Three.js r187 (`WebGPURenderer`, auto WebGL2 fallback), Rapier `rapier3d-compat` 0.21, Fastify.
- `packages/track-format` is deferred to phase 04, where it gets its first real content.
- Sim: `Sim.create({ seed, riderCount })`, `step(inputs)`, `snapshot()`, events; placeholder box riders driven by inputs until the bike controller lands.
- Boundary enforced two ways: sim tsconfig has no DOM lib, and ESLint forbids `three`, browser globals, `Math.random` and `Date.now` in `packages/sim` and `packages/shared`.
- Verified: 21 tests pass (1000-tick determinism replay, rest-on-ground, drive/brake/steer, loop, keyboard, interpolation, API health); typecheck, lint, build pass; runs in the browser on WebGPU at ~73 fps with keyboard control.

## Follow-ups
- Client bundle is ~5.2 MB (1.9 MB gzip), mostly Rapier's inlined WASM and `three/webgpu`; split into lazy chunks before release (phase 08).
