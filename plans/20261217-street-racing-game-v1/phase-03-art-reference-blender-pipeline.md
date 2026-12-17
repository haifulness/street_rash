# Phase 03 — Realistic Look-dev, References, Blender Pipeline

Context: [architecture §9](../../docs/system-architecture.md)

## Requirements
- Realistic look across the whole game: PBR materials, baked lighting, real-scale models (architecture §9.1); bikes per [bike-design.md](../../docs/bike-design.md).
- Browser render matches a Blender Cycles reference render of the same look-dev scene closely enough to sign off.
- Human pipeline (MPFB2 → shared rig) and animal pipeline (dog, cow) proven with one asset each.
- Reference boards from real photos per setting; sources and licenses logged.
- Headless, repeatable Blender → glTF → optimized runtime export.
- First asset set: 2 bikes (Sparrow 110 starter + Striker 900), 1 rider (rigged, 3 outfits), 3 weapons (hand pose, glass bottle, bat), 1 pedestrian, 1 dog, 1 cow, 1 car, 1 street façade module set.

## Files
- `assets/references/vn-old-quarter/{board.md, SOURCES.md}` (+ boards for later tracks)
- `assets/blender/{bikes,riders,weapons,props,agents,tracks}/*.blend`
- `assets/scripts/export_all.py`, `assets/scripts/optimize.mjs` (gltf-transform: dedup, meshopt, KTX2)
- `docs/art-guide.md` — material library, texel density (≈ 512 px/m for streets, 1024 px/m for bikes/riders), lighting rules, budgets, naming conventions
- `assets/materials/` — shared PBR library (asphalt, concrete, plaster, painted metal, chrome, rubber, fabric, fur/hide) from own photos and CC0 sources
- `assets/blender/lookdev/lookdev.blend` + `apps/client/src/dev/lookdev.ts` — the same scene in Blender and in browser
- `assets/references/bikes/SOURCES.md` — bike photo references (done: 11 classes)

## Steps
1. Collect references (and, where licensed or own, texture photos) for Track 1: shophouse façades, street-vendor carts, plastic stools, power-line tangles, scooters parked on sidewalks, speed bumps, street dogs, cows on edge-of-town roads. Sources: Wikimedia Commons, Mapillary, Flickr CC, own photos.
2. Look-dev: build a short street corner (façades, road, sidewalk, one bike + rider, a pedestrian, a dog) in Blender; render it in Cycles as ground truth; load the same scene in the browser with baked lightmaps, HDRI, sun shadows and post-processing; tune tone mapping, exposure and LUT until they match. Measure fps on all three preset targets.
3. Write naming conventions (`*_col`, `checkpoint_##`, `socket_*`, etc.) and budgets into `docs/art-guide.md`.
4. Model Sparrow 110 and Striker 900 from their reference photos at real scale (bike-design §3, §6): LOD0/1/2, PBR atlas, paint mask, swappable upgrade parts and sockets. Rig the rider with `upright` and `sport_tuck` pose sets plus additive `swing_L/R`, `fall`, `bail_getup`.
4b. Remaining 9 bikes follow the same workflow after the pipeline is proven (≈ 3–4 days each).
5. Weapons share one grip point and length class so one swing animation fits all.
6. `export_all.py`: open each .blend headless, apply modifiers, export .glb with extras; `optimize.mjs` → `apps/client/public/assets/`.
7. `pnpm assets:build` wires both; CI checks the tri/texture budgets.

## Validation
- Bike + rider + bat load in the client, animations play, sizes are in metres.
- Budget check script fails on any asset over budget.

## Risks
- Photo licenses: use as reference only unless license allows texture use.
- Realistic bikes are the largest modelling cost (11 hero assets) — start with 2, keep the rest after v1 if needed.
- Realistic humans can look uncanny — keep faces partly covered (helmets for riders, distance/caps for pedestrians) and prioritise animation quality over mesh detail.
- Browser performance with realistic assets — the look-dev scene sets the real budgets; adjust §9.2 from its measurements before mass production.
- Rig/animation is the biggest art cost — reuse one armature for all riders and ped NPCs where possible.
