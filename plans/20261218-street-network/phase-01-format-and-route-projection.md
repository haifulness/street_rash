# Phase 01 — Track format v2: network, branches, 3D route projection

Status: ✅ Done 2026-12-18

## As built

- `schema.ts`: `FORMAT_VERSION = 2`, with `branches`, `sideStreets` and `junctions` (all default empty) and lanes with `closed` (default true) and `next`. Version 1 files parse and come back as version 2. `TrackMeta` is the parsed shape and `TrackInput` the stored one.
- `parse.ts` also checks that branch ends sit on the route at `from`/`to`, path ids are unique, and junction paths and lane `next` ids resolve.
- `path.ts`: `project3(x, y, z, { maxRise, from, to })` searches only road near the point's height, within an arc-length window. `project(x, z)` is unchanged for flat callers.
- `route.ts`: `RouteNetwork` (the paths, `mainS`, `yawAt`) with `locate(x, y, z, prev)`. The planned separate `RouteProjector` is folded into `locate`: the caller keeps the last `RoutePosition` per rider. No grid index: about 1.5 µs a rider on the road and 12 µs off it, on the real 1375-point route.
- Fixtures `forkTrack`, `junctionTrack` and `figureEightTrack` (6 m bridge) in `testing.ts`; `test/route.test.ts` has 9 tests.
- `export_track.py` still writes version 1. It gains the network markers in phase 03.

## Context

- `packages/track-format/src/schema.ts`: v1 has one closed `centerline` and `racingLine`; lanes and sidewalks are closed loops.
- `packages/track-format/src/path.ts`: `Path.project(x, z)` is 2D. At a figure-8 crossing, a point under the bridge projects onto the bridge.
- Consumers: `sim/src/race/race.ts`, `sim/src/ai/bots.ts`, `sim/src/ambient/ambient.ts`, `sim/src/bike/controller.ts` (safe point), `assets/scripts/check-tracks.ts`.

## Requirements

- **Main route:** `route` is one closed polyline: the lap, the gates and the spawns, as today's `centerline`.
- **Branches:** each branch has `id`, `kind` (`street | alley | plaza | tunnel | bridge`), `points` (open), `halfWidth`, `racingLine`, and `from`/`to` (main-route distances where it leaves and rejoins).
- **Side streets:** open polylines that don't rejoin (scenery and traffic only), with `halfWidth`.
- **Junctions:** `id`, `position`, the paths meeting there, and an optional `signal` (phase lengths, offset).
- **Paths:** lanes and sidewalks may be open; lanes carry `next` (lane ids they can continue into at their end) so traffic can turn.
- **v1 tracks** still load, as a network with only a main route (`version: 1` → upgraded in `parse.ts`).

## Route projection (the core of this phase)

- `RouteProjector` in `track-format`: for a 3D point, give the path it's on (main or branch id), the distance along that path, and the equivalent **main-route distance**. For branches, map linearly between `from` and `to`, so a lap is measured the same whichever way you go.
- Candidates are paths within the road's half-width plus a margin, preferring the one whose height at that point is within ±2.5 m. Tie-break by **continuity**: keep the last path while you're still on it (hysteresis), so riders don't flicker between paths at junctions.
- Pure and deterministic: no Rapier, same results in sim and tests.

## Files

- Modify: `packages/track-format/src/schema.ts`, `parse.ts`, `path.ts` (3D `project`), `testing.ts` (network fixtures), `index.ts`.
- Create: `packages/track-format/src/route.ts` (`RouteNetwork`, `RouteProjector`).
- Create: `packages/track-format/test/route.test.ts`.

## Steps

1. Schema v2 with the new fields; `FORMAT_VERSION = 2`; v1 → v2 upgrade in `parse`.
2. `Path.project3(x, y, z)` with a vertical tolerance; keep `project(x, z)` for flat callers.
3. `RouteNetwork`: build paths, the branch `from`/`to` mapping and the junction graph.
4. `RouteProjector.update(prev, point)` → `{ pathId, s, mainS }` with hysteresis.
5. Fixtures: a fork, an alley, a figure-8 with a 6 m height difference, and a junction with a side street.

## Tests

- **Figure-8:** points on the lower road under the bridge stay on the lower path, and the reverse.
- **Fork:** riders on either branch get main-route distances that rise steadily from `from` to `to`.
- **Hysteresis at a junction:** no flicker when sitting at the meeting point.
- **v1 tracks** parse and project exactly as before (the current tests stay green).

## Risks

- Projection speed with many paths: use a coarse grid index per path; budget under 0.05 ms per rider per tick.
