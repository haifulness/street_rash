# Phase 03 — Generator: network builder, junctions, fork, alley, square

## As built

- **Layout** (`generators/network.py`): every street is a `Street` (centre line, half-width, sidewalk, kind, role).
  - The Old Quarter: a 2797 m main route, plus 3 branches:
    - a back street west of the route (418 m against 392 m of route);
    - an alley (171 against 193);
    - a cut across the square (88 against about 127).
  - 7 side streets, including the south half of the ring round the square.
  - 13 junctions, found where streets cross or end on one another; 4 have traffic lights.
  - 28 lanes: two closed ones on the route, and open pieces between junctions that chain with `next`.
- **Ground** (`generators/ground.py`): every street's road, sidewalk and shoulder strips, the plaza disc and rounded junction corners go through one constrained triangulation.
  - Road beats plaza, which beats sidewalk, which beats shoulder, so crossings need no special cases.
  - Kerbs are the edges between sidewalk and the rest.
  - Façades follow the outline of the paved area, so none can stand on another street.
- **Square:** a roundabout (radius 40 m) round a fountain, with trees, benches, lamps and kiosks.
  - Landmarks frame it: a pagoda gate, a post office and a market hall (all fictional).
  - The cut over it is brick-red paving lined with knockable bollards.
- **Alley:** walls close on both sides, plus potted plants, parked scooters, tea tables, laundry, overhead signs and low cables. All the clutter is knockable.
- **Format:** `plazas` (an outline per square). A quarter of the pedestrians stroll inside plazas instead of walking the sidewalks.
- **Export:** format version 2, with branches, side streets, junctions (and light timings), plazas, and lanes with `closed` and `next`.
- **Chunks:** 140 m squares of the map (they were 200 m). Dense crossroads hold four rows of shophouses or more.
  - Balcony railings and window shutters use fewer triangles.
  - Every chunk is now within the 260k triangle budget.
- **check-tracks:** also fails on any building box standing on a road, and prints the network's size.
- **Camera:** between walls less than 6 m apart, the chase camera rides a 3.6 m boom, and eases back out on the open street.
- **Generate time:** about 2.5 min. The bake takes about 4 min.

## Context

- `assets/blender/generators/track.py` builds everything along one centre line: the road, sidewalks, façades, props, furniture, markers, collision and chunks.
- `assets/blender/export_track.py` writes `track.json`, bakes the light per chunk and writes the props.
- `assets/blender/generators/facade.py` holds the shophouse kit and the street furniture.

## Requirements

- A `Street` abstraction: a centre line, a half-width, a sidewalk width, a kind and a façade style. Everything today's builder does per side becomes per street: road strip, kerbs, sidewalks, façades, poles and cables, trees and parking, furniture, markings.
- **Junction patches:**
  - Where streets meet, cut the kerbs and sidewalks back and fill an intersection polygon.
  - Corner kerbs are rounded, with zebras on each arm and traffic lights at the stop lines.
  - No façade may overlap another street (check against every street's corridor).
- **Fork and join:** Y-shaped junctions with a smooth widening; a central island with a sign ("← CHỢ  ĐÍCH →").
- **Alley (ngõ):** 3 m wide with no sidewalk, 2–4 storey walls close on both sides.
  - Clutter: hanging laundry, low cable bundles, parked bikes, potted plants, a tea stall, steps at doors.
  - Overhead signs.
  - Knockable props so riders ride through the soft clutter.
- **Square:** a circular roundabout road round a plaza.
  - The plaza has a central monument or fountain, trees, benches, kiosks, pigeons (a new small agent, optional), lamps and a cut-through path.
  - Big buildings frame it: a market hall, a pagoda gate, a colonial post office (fictional names).
- **Side streets:** 60–120 m stubs with façades that end in a façade or a bend, plus cross-traffic lanes.
- **Markers:** export `route`, `branches`, `sideStreets`, `junctions`, open lanes with `next`, and sidewalks (phase 01 format). Plaza polygons are not in the format yet: add a `plazas` field (polygon per plaza) to the track format here, and have walkers wander inside them the way cows wander their zones.
- **Chunks:** spatial over the network, not by centre-line index. The chunk count grows, so keep the per-chunk baked size within budget.

## Files

- Modify: `generators/track.py` (split into a network layout and per-street building), `generators/facade.py` (alley clutter, plaza pieces, landmark buildings), `export_track.py` (new markers, spatial chunks).
- Possibly create: `generators/network.py` (layout: control points per street, junctions) to keep `track.py` manageable.
- Modify: `assets/scripts/check-tracks.ts` (validate the network).

## Steps

1. Layout data for the Old Quarter network (main loop, fork, alley, square, side streets), flat, with no ramps.
2. Per-street building, reusing today's code; one street must render the same as today's track (regression check by eye with renders).
3. Junction patches: polygon fill, kerb cut, rounded corners, zebras, lights at stop lines.
4. Alley kit and placement.
5. Square: roundabout road, plaza, landmarks.
6. Markers and spatial chunks; export; `check-tracks`.
7. Browser look pass; fix the camera in alleys (shorter boom limit when both sides are close).

## Tests

- `check-tracks`: branches start and end on the route; gates are on shared route only; no façade box overlaps a road corridor; junction signal ids resolve.
- Asset budgets pass; a Cycles reference render of the square and an alley for look review.

## Risks

- **Façade overlaps at junctions:** the corridor check catches them; fix in layout data, not with special cases.
- **Bake time:** maybe 2× today's 4 minutes. Allow `--chunks` for iterating on one area.
