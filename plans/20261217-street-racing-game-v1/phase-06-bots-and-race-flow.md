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

## Outcome
- **Files.** The planned split collapsed into fewer modules:
  - `packages/sim/src/ai/{bots,personalities}.ts`;
  - `packages/sim/src/race/race.ts` (checkpoints, positions and results in one class);
  - `packages/shared/src/catalog/economy.ts` (payout preview);
  - client `ui/{race-hud,results}.ts`.
- **Avoidance.** Bots score lane offsets against everything ahead instead of raycasting, so they can choose to pass, follow or wait.
- **Track format.** `track.json` gained `roadHalfWidth`, so bots know where the kerb is.
- **Dogs.** Chasing dogs now run beside the bike instead of cutting into its path.
- **Tests:**
  - Race rules: countdown, ordered gates, a lap and a finish, positions against a brute-force ranking, finishers first, the grace period, clean laps, stuck and wrong-way resets, crashed riders left alone.
  - Sim: the grid hold.
  - Five seeds of 8 bots × 2 laps on a test oval: all finish with ≤ 4 resets.
  - A race with traffic finishes; races are deterministic; bots swing and are credited with knockdowns.
- **Browser (Old Quarter, 1 lap, seed 7, player on autopilot):**
  - Countdown, position, lap, clock and wrong-way HUD work; the results table and payout show at the end.
  - Lap times were 3:47–4:43. Riders fell 2–15 times each, with 56 resets in all. Four bots missed the 60 s grace.
- **Sim cost.** About 0.5 ms a tick with 8 bots and 184 agents (Node, M-series); a 4.8-minute race ran headless in 8 s in the browser.

- **Thinner traffic** (user decision): Old Quarter's cars and scooters were halved (22 → 11, 48 → 24).
- **Corner cutting fixed.** Most falls were bots hitting the inside kerb, because pure pursuit cut across bends.
  - The aim point is now clamped to the road where it is.
  - The look-ahead shortens until the path to the aim point stays on the road.
  - Road-edge falls went from about 65 to about 17 a race.
- **3-lap headless races, 8 bots, seeds 1, 2, 3 and 7:**

  | Traffic | Winner | Falls per rider | Finished in grace |
  |---|---|---|---|
  | Full | 11.3–12.3 min | ≈ 19 | 2–4 of 8 |
  | Halved, with the kerb fix | 8.0–8.7 min | ≈ 11 | 1–3 of 8 |
  | None | 4.7–4.9 min | ≈ 1 | 8 of 8 |

- **Fall rules** (user decision, 2026-12-18):
  - Riders fall only from 3–5 weapon hits (hand 20, bottle 25, bat 34 damage; crashes cost no health; back on at full health), or from a big thing hit at 9–13 m/s or faster.
  - A big thing met slower stops the bike.
  - Small things (people, dogs, street tables, riders on foot) fall over instead, and the bike keeps 80% of its speed and hops.
  - Weapons no longer wear out (the bottle used to break after 3 hits).
- **3-lap races on Old Quarter, 8 bots, seeds 1, 2, 3 and 7:**
  - Winners took 8.4–9.2 min, and 2–4 of 8 finished within the 120 s window.
  - Falls per rider dropped from about 11 to about 8 a race, and people or dogs no longer cause any.
  - Most of the remaining falls are bots hitting poles, trees, vehicles, cows or each other at 65 km/h or more.

## Remaining
- **Bots lose time in traffic.** Even with thinner traffic, a bot spends about 38% of a race following vehicles and 10–20% down after falls.
  - Scoring passes higher cut the following time to 23% but raised falls, so it was not kept.
  - Falls still come from vehicles and animals, from riders touching each other, and from mid-road impacts with no agent contact logged (likely kinematic vehicles pushing).
  - Better overtaking needs a tuning pass.
- **Finish window.** The grace after the winner was 60 s, which left most of the field unfinished on Old Quarter; it is now 120 s (user decision, 2026-12-18). Over the same four seeds, 2–5 of 8 riders now finish and races last 10.0–10.7 min. The rest still trail by more than two minutes, so more even bots remain the real fix.
- **Soak scale.** The soak runs 5 seeds on a test oval in CI rather than 50 on the real track; real-track probes were run by hand.
- **Combat feel** (damage, reach, timings) with bots swinging is still to tune.
