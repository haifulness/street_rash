# Phase 05 — Combat

Context: [architecture §6](../../docs/system-architecture.md)

## Requirements
- Weapons: bare hand, glass bottle (breaks after N hits → bare hand), bat. Data-driven in `catalog/weapons.ts`.
- Space swings toward the side of the **closest opponent rider** (`sign(dot(toOpponent, right))`); defaults to right if nobody is near.
- Active-frame shape cast on that side; first rider hit takes damage, lateral impulse, wobble.
- Health 0–100; knockdown at 0 or on hard crash; respawn after ~2.5 s behind the crash point on the racing line.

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

## Open
- Weapon acquisition rule (garage loadout vs pickup vs steal) — decide before step 4.
