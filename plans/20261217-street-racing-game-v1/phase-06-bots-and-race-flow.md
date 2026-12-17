# Phase 06 — Bots and Race Flow

Context: [architecture §7, §4.1](../../docs/system-architecture.md)

## Requirements
- 7 bots produce `InputCommand`s like the player (no special physics).
- Pure-pursuit steering on the racing line with per-bot lateral offset; curvature-based target speed; raycast avoidance of traffic, cows, bumps.
- Combat brain: swing when an opponent is in reach; per-bot aggression/accuracy; nitro on straights.
- Personalities (name, skill, aggression) and difficulty with mild rubber-banding.
- Race flow: grid → countdown → laps via ordered checkpoints → live positions → finish → results (position, time, knockdowns, payout preview).
- Wrong-way and stuck detection with auto-reset.

## Files
- `packages/sim/src/ai/{bot-driver.ts, avoidance.ts, bot-combat.ts, personalities.ts}`
- `packages/sim/src/race/{race-state.ts, checkpoints.ts, positions.ts, results.ts}`

## Steps
1. Bot driving on empty track → tune to complete laps without crashes at skill 1.0.
2. Add avoidance with ambient agents on.
3. Add combat and nitro behaviour.
4. Race state machine, position ranking (lap, checkpoint, distance to next), results object.

## Validation
- Headless soak test: 50 seeded races, 8 bots, all finish within a time limit; no rider stuck > 10 s.
- Positions match a brute-force ranking in tests.
