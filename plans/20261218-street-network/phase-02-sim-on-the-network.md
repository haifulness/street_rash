# Phase 02 — Sim on the network: progress, resets, bots, traffic, walkers, signals

Status: ✅ Done 2026-12-18 · Defaults used for the open decisions: running a red is dangerous only through cross traffic (no police); shortcut balance is left to phase 06.

## As built

- **Race:** progress from `RouteNetwork.locate` per rider. Gates are height-checked, and the format rejects a gate inside a branch's span.
  - Resets go back along the rider's branch.
  - Side streets have no wrong way; the stuck rule returns riders to the route at the junction.
- **Recovery:** no change needed. The safe point is already a real position on whatever road the rider was on.
- **Bots:** `ai/route-choice.ts`.
  - `BotLines` builds one closed line per set of branches taken, by splicing branch racing lines into the main one, built lazily and cached.
  - Bots decide between 90 and 25 m before a fork. Racers go by personality; a hunting cop follows its target.
  - Bot self-location is windowed and height-aware.
- **Signals:** `ambient/signals.ts`, with `SimSnapshot.signals` (two per junction).
  - Traffic stops at the stop line on red, or on an amber it can stop for.
- **Lanes:** open lanes hand over to `next` at the point where the next lane passes. Joining cars give way on a 1.2 s gap and see the leader on the lane they join.
  - Riders block a lane only at its height.
- **Walkers:** open sidewalks already worked. Plaza wandering needs plaza polygons in the format, which moves to phase 03 with the square.
- **Tests:** fork ranking, laps through a branch, figure-8 lap count, reset on a branch, side street (`race.test.ts`); an 8-bot race on `ovalForkTrack` over 5 seeds with both ways used; a replay on the fork track; the light cycle, stop lines and turning traffic, and roundabout joining (`signals.test.ts`).
- **Not yet:** bots don't weigh traffic ahead when picking a way, and police that aren't hunting stay on the route.

## Context

- `sim/src/race/race.ts`: progress, gates, wrong-way and stuck all come from `centerline.project`.
- `sim/src/ai/bots.ts`: one racing line, one `roadHalf`.
- `sim/src/ambient/ambient.ts`: lanes and sidewalks loop on closed paths; crossings are fixed.
- `sim/src/bike/controller.ts` and `recovery.ts`: the safe point and the lost-bike return.

## Requirements

- **Race:**
  - Progress uses `RouteProjector.mainS`, each rider keeping its own projector state.
  - Gates sit only on the shared main route (validated in phase 06), so every branch passes them.
  - Wrong-way checks against the heading of the path the rider is on; a reset puts the rider back on that path.
- **Bots:**
  - Before each fork, a bot picks a branch with a seeded weight from its personality (skill and aggression favour shortcuts) and the traffic ahead.
  - It then follows that branch's racing line and half-width, and plans to the join.
  - Avoidance and combat are unchanged.
- **Traffic:**
  - Lanes chain through junctions via `next`.
  - Cars stop at a red light and pull away on green, and give way to traffic already on the roundabout.
  - Cross traffic runs on the side streets.
- **Signals:** a deterministic cycle from the race tick (`Signals` system). Each junction exposes its state in the snapshot so the client can light the lamps.
- **Racers and lights:** racers are not forced to stop. Running a red is dangerous only because of cross traffic (or brings the police, if you pick that in the plan's decisions).
- **Walkers:** sidewalks along branches, alleys and the plaza; plaza walkers wander inside a polygon, as cows do in their zones.
- **Recovery:** the safe point remembers the path; the lost-bike return uses it.

## Files

- Modify: `race/race.ts`, `ai/bots.ts`, `ambient/ambient.ts`, `ambient/kinds.ts`, `bike/controller.ts`, `bike/recovery.ts`, `world.ts` (snapshot: signal states), `maps/track.ts`.
- Create: `sim/src/ambient/signals.ts`, `sim/src/ai/route-choice.ts`.
- Tests: `sim/test/race.test.ts`, `bots.test.ts`, `ambient.test.ts` (network fixtures from phase 01), a new `signals.test.ts`.

## Steps

1. Race progress, gates and resets on the projector; ranking test on a fork.
2. The safe point keeps its path id; reset and lost-bike return go to the right path.
3. Bot route choice and per-branch racing lines; a race on the fork fixture finishes with bots on both branches.
4. `Signals` cycle plus snapshot field; traffic stops on red at the stop line; cross traffic on side streets.
5. Lane chaining through junctions and roundabout yielding.
6. Walkers on open paths and in the plaza.
7. Replay test on a network fixture (determinism).

## Tests

- **Positions:** two riders, one on each branch, ranked correctly at every tick.
- **Figure-8 lap counting:** exactly N laps counted.
- **Bots:** the 8-bot race on the network fixture finishes; each branch is used at least once across seeds.
- **Traffic:** no car passes its stop line on red; no deadlock at the roundabout within 5 minutes of sim time.

## Risks

- **Bots stalling behind stopped traffic at reds:** the existing traffic-overtaking logic must see stopped cars as obstacles. Test it.
- **Snapshot size:** signals add a few floats per junction, which is negligible.
