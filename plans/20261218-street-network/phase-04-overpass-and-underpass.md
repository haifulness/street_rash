# Phase 04 — Elevation: overpass and underpass

## As built

- **Layout** (`generators/network.py`):
  - The route ends in a figure-8 so it crosses itself; it is now 3011 m.
  - `LEVELS` lists two levels:
    - the underpass, 6 m under hàng Gai street, flat for 60 m;
    - the overpass, 6.5 m over the route's earlier stretch, flat for 30 m.
  - `Line.z` holds the road height per sample, and `set_level` sets it.
    - The grade eases in over 35 m, holds at 7% and eases out again.
    - The grade changes by at most 2% per 10 m.
  - The line's points stay flat, so projection works on the ground plane. `road()` and `road_offset()` add the height.
  - Junctions are dropped where two streets cross more than 1 m apart in height.
- **Ground** (`generators/ground.py`):
  - New kinds:
    - `ramp`: the walled corridor of the overpass, left bare under the deck;
    - `cut`: the open cutting of the underpass;
    - `field`: open ground out to a 300 m margin, which replaces the old ground tiles.
  - The tunnel lid is sidewalk paving at street level, so walkers and traffic cross on top.
  - Sidewalks beside a level step out past its walls.
- **Structures** (`TrackBuilder.levels` in `generators/track.py`):
  - **Road and walls:** road strips at height between walls 1.0–1.4 m out from the road edge. The overpass has 1 m parapets; the underpass cutting has retaining walls.
  - **Tunnel:** tiled walls, a ceiling at −0.6 m, two rows of emissive light strips, portal headwalls with green exit signs, and parapets along the lid's edges.
  - **Bridge deck:** a 1.2 m thick deck with an underside and abutment faces, plus an expansion joint at each end.
  - **Piers:** two concrete piers (`facade.bridge_pier`, with bands of graffiti), placed on the lower street's sidewalks.
  - **Fittings:** lamps on the parapets and a sign gantry (`facade.sign_gantry`) over the climb.
  - **Collision:**
    - road, walls, parapets, deck and ceiling go into trimeshes, `road_col` (asphalt) and `wall_col` (concrete);
    - each pier has a box.
- **Markers:** the centre line, racing line (bots), lanes and checkpoints carry the road height. Speed bumps and zebras are kept 40 m clear of the ramps.
- **Physics fix:** at about 40 m/s, Rapier trimeshes made ghost contacts at the edges between triangles, and a bike stopped dead on flat road. `buildMap` now builds trimeshes with `TriMeshFlags.FIX_INTERNAL_EDGES`.
- **Budgets:** window shutters went from 8 slats to 6 and roof tanks from 14 sides to 12, to keep the densest chunk under 260k triangles.

### Checks

- **`packages/sim/test/levels.test.ts`:** the Apex 1000, flat out on nitro over both height profiles, rises at most 0.05 m above riding height and never leaves the ground (limits: 0.4 m and 0.3 s).
- **`assets/scripts/check-tracks.ts`:**
  - fails on any grade over 7.5% or any change over 2% per 10 m along the route;
  - fails unless a rider on the deck and a rider on the road below each project onto their own stretch of the race line.
- **Not done here:** keeping the tunnel out of the sun's shadow maps and easing exposure on entry and exit are client work for phase 05.

## Context

- Phase 03's network is flat. The route, branch and lane points already carry a height (y), which the bike's suspension rays, `groundHeight` and Rapier trimeshes all handle.
- The route projection is 3D from phase 01.

## Requirements

- **Overpass (cầu vượt):**
  - The route climbs a ramp of no more than 7% grade to a deck 6.5 m above the lower road, then crosses it.
  - The deck has concrete parapets (solid collision), expansion joints (small bumps), lamps and a sign gantry.
  - Underneath: piers, plus a lower road with shade (baked) and graffiti on the piers.
- **Underpass (hầm chui):**
  - The route dips 6 m under a cross street: retaining walls on the ramps, then a 60–80 m covered tunnel.
  - Inside: tiled walls, lights in strips, exits marked.
  - Cross traffic and walkers run on the street above.
  - The tunnel ceiling has collision, so the camera's up probe and the wall probe work inside.
- **Physics:** steep transitions must not launch bikes. Use smooth vertical curves (no more than 2% grade change per 10 m). Check jumps at speed with the nitro on.
- **Traffic and walkers:** lanes and sidewalks follow the height; no sidewalks in the tunnel (walkers use the street above).
- **Lighting:** bake light inside the tunnel (dark with light strips); the tunnel is excluded from CSM sun shadows (no sun inside); exposure eases on entry and exit (client, phase 05).

## Files

- Modify: `generators/track.py` or `network.py` (height profiles per street, ramp walls, deck, tunnel shell), `facade.py` (parapet, pier, tunnel lights, tiles), `export_track.py` (height in chunk centres, 3D chunk radius).
- Sim: nothing new expected beyond the phase 01 projection. Add tests if problems turn up.

## Steps

1. Height profiles with smooth vertical curves; road strips follow them.
2. Overpass deck, parapets and piers; the lower road passes underneath.
3. Underpass: ramps, retaining walls, tunnel shell and lights; the cross street on top.
4. Collision for parapets, walls and ceiling; recheck the camera probes.
5. Bot racing lines over the ramps (no jumps); a sim test that a bike at top speed with nitro keeps both wheels within 0.3 s of ground contact over each crest.

## Tests

- **Sim:** riders on the deck and in the road below keep correct progress (phase 01 fixtures, now on real data).
- **Physics:** no crest launch above 0.4 m at top speed with nitro.
- **Look:** Cycles reference renders of the overpass and the tunnel.

## Risks

- **Shadow and light leaks into the tunnel:** baked AO plus a ceiling thick enough; check in the browser.
- **The chase camera under the bridge deck:** the up probe stops the rise; confirm the view stays usable.
