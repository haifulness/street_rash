# Phase 05 — Combat

Status: ✅ built 2026-12-17

Context: [architecture §6](../../docs/system-architecture.md)

## Requirements
- Weapons: bare hand, glass bottle (breaks after N hits → bare hand), bat. Data-driven in `catalog/weapons.ts`.
- Space swings toward the side of the **closest opponent rider** (`sign(dot(toOpponent, right))`); defaults to right if nobody is near.
- Active-frame shape cast on that side; first rider hit takes damage, lateral impulse, wobble.
- Health 0–100; knockdown at 0 or on hard crash; the rider gets back on through the crash recovery built in phase 04 (no respawn).

## Files
- `packages/shared/src/catalog/weapons.ts`
- `packages/sim/src/combat/{swing.ts, target-side.ts, hit.ts, health.ts, knockdown.ts, respawn.ts}`
- `apps/client/src/render/{rider-anim.ts, hit-fx.ts}`

## Steps
1. `target-side.ts`: pure function, unit tested (opponent left, right, behind, ahead, none).
2. Swing state machine: windup → active → recovery → cooldown; Space ignored outside ready.
3. Shape cast against rider colliders only (collision groups exclude peds/animals/traffic).
4. Damage, impulse, bottle durability, knockdown, respawn.
5. Client: play `swing_L/R`, hit sparks/glass shards, camera shake.

## Validation
- Tests: correct side in all geometric cases; bottle breaks after N hits; ambient agents are never damaged.
- Manual: swinging feels responsive (input → visible windup ≤ 50 ms).

## Decision
- Weapon acquisition: **loadout + steal**. Each rider starts with a chosen weapon (bots: random from the seed until the garage); a knockdown by a weapon hit takes the victim's weapon if it ranks higher; a broken bottle leaves a bare hand.

## Outcome
- Built as `packages/shared/src/catalog/weapons.ts`, `packages/sim/src/combat/{target-side,swing,combat}.ts` (one module holds hits, health, knockdown and the swap; the planned hit/health/knockdown/respawn split wasn't needed), client `render/hit-fx.ts`, swing and weapon in `render/rider-view.ts`, health/weapon HUD.
- No collision groups: the hit test only counts colliders that belong to riders' bikes, which excludes agents and the world just as well.
- Tests: 5 side cases, press-not-hold, cooldown, hit + shove, miss out of reach, bottle breaks after 3, knockdown + swap, no swap for a worse weapon, no hits on a downed rider, crash health and remount health, swings never hit ambient agents; a quick Space tap is latched by the keyboard.
- Browser: a bat swing beside a rider plays the right-hand swing, lands for 34 and shows the hit flash.

- **Changed later (2026-12-18, user decision):** weapons no longer break, crashes no longer cost health, riders get back on at full health, and a knockdown takes 3–5 hits. See the phase-06 outcome.

## Remaining
- Input-to-windup ≤ 50 ms is met by design (the swing starts on the next tick, ≤ 17 ms, and the clip follows the snapshot), not measured on a live frame timer.
- Damage, reach and timings need a feel pass once bots ride and swing (phase 06).
