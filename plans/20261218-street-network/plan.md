# Plan — Street network: forks, alleys, a square, an underpass and an overpass

Status: In progress · Created 2026-12-18
Architecture: [docs/system-architecture.md](../../docs/system-architecture.md) · Parent plan: [street racing v1](../20261217-street-racing-game-v1/plan.md) (phases 04 track, 06 bots)

## Goal

Turn the Old Quarter track from one closed loop into a small street network that still races as one lap:

- **Forks (ngã rẽ):** the route splits into two ways and joins again; racers pick one.
- **Alleys (ngõ nhỏ):** narrow 3 m shortcuts, shorter but cluttered and slow.
- **A square (quảng trường):** an open plaza with a roundabout the route goes round, which you can also cut across.
- **An underpass (hầm chui):** the route dips under a busy cross street.
- **An overpass (cầu vượt):** the route climbs over itself, making a figure-8.
- **Real junctions (ngã tư):** side streets with cross traffic and working traffic lights, so the city stops feeling like a corridor.

## What stays the same

- A race is still N laps of one closed **main route**, with gates in order and positions by distance along it.
- Every branch starts and ends on the main route, so every rider is always somewhere between two known main-route distances.
- Same chunked, baked, instanced rendering; same deterministic sim.

## Layout proposal (Old Quarter, about 3.2 km a lap)

```
          ┌──────── boulevard ────────┐
 START ═══╡ fork                 join ╞═══ square (roundabout, plaza cut-through) ═══╗
          └── back street + alley ────┘                                               ║
 ╔══ underpass under a cross street with lights ═══ market ══ overpass climbs over ═══╝
 ╚══ edge-of-town run passes UNDER the overpass (figure-8) ═══════════════════ back to START
```

- **Fork:** a boulevard and a back street of about the same time; the back street has a 180 m alley shortcut inside it.
- **Square:** the main route goes round a roundabout. The plaza across the middle is a shortcut with stalls, pigeons and people.
- **Junctions:** 4 crossroads with traffic lights and 60–120 m side streets for scenery and cross traffic.
- **Underpass:** under the busiest cross street.
- **Overpass:** where the loop crosses itself.

## Phases

| # | Phase | Depends on | Est. |
|---|---|---|---|
| 01 | [Track format v2: network, branches, 3D route projection](phase-01-format-and-route-projection.md) | — | 4 d · ✅ 2026-12-18 |
| 02 | [Sim on the network: progress, resets, bots, traffic, walkers, signals](phase-02-sim-on-the-network.md) | 01 | 8 d · ✅ 2026-12-18 |
| 03 | [Generator: network builder, junctions, fork, alley, square](phase-03-generator-flat-network.md) | 01 | 8 d · ✅ 2026-12-18 |
| 04 | [Elevation: overpass and underpass](phase-04-overpass-and-underpass.md) | 02, 03 | 6 d · ✅ 2026-12-18 |
| 05 | [Client: route guidance, minimap, live traffic lights, tunnel look](phase-05-client-guidance-and-look.md) | 02, 03 | 4 d · ✅ 2026-12-18 |
| 06 | [Balance, performance and validation](phase-06-balance-performance-validation.md) | 04, 05 | 3 d |

About 6–7 weeks for one person. Phases 02 and 03 can run in parallel once 01 is done. Phase 03 first ships a **flat** network (fork, alley, square, junctions) so the whole pipeline works end to end before any ramps.

## Acceptance criteria

- [ ] One lap of the Old Quarter includes a fork, an alley shortcut, the square, 4 junctions with lights, an underpass and an overpass.
- [ ] Positions and lap counting are correct whichever branches riders take. A rider under the overpass is never measured as if on the bridge (and the reverse).
- [ ] No route choice is more than about 3% faster for a clean rider. Shortcuts trade distance for clutter.
- [ ] Bots spread over branches (by personality and traffic), finish laps without stalling at junctions, and fall no more often than today.
- [ ] Cars and scooters follow lanes through junctions, stop at red lights and give way at the roundabout; walkers use alley and plaza paths.
- [ ] Wrong-way and stuck resets put riders back on the branch they were on.
- [ ] The track holds the same frame-rate target as today and passes `check-tracks`; the asset budgets hold.
- [ ] The sim stays deterministic: the replay test passes on the new track.

## Decisions for you

1. **Shortcuts:** I propose balanced shortcuts, with a short but cluttered alley being about the same time for a clean rider. The other way is risky shortcuts that are clearly faster but easy to crash in.
2. **Red lights:** should running a red light matter? Options: just traffic (cross traffic is the danger), or it also calls the police onto you.
3. **Minimap:** a small corner minimap showing the route and branches, or only signs and arrows on the road at forks? *Built in phase 05, as the game spec's HUD lists one; the road arrows and signs are there too.*

## Risks

- **Bake time and download size grow** with more streets: limit side streets to a short depth and use proxies.
- **2D projection bugs at the figure-8:** phase 01 makes projection 3D-aware and tests it before anything else.
- **Bots at junctions** (lights, cross traffic) may stall: phase 02 gives racers right of way through lights (only traffic obeys them) unless you choose otherwise.
- **The camera in the tunnel and alleys:** the wall and ceiling probes exist, but narrow alleys need the camera to come in closer; check this early in phase 03.

## Rollback

The v1 track and format keep working: format v2 reads v1 tracks as a network with only a main route. If the network track misbehaves, the game can load the v1 export.
