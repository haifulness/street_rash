# Phase 04 — Track 1 and the Living Street

Context: [architecture §8, §9.3, §13](../../docs/system-architecture.md)

## Requirements
- Track 1 "Old Quarter Run" (Vietnamese town inspiration), loop of ~2.5–3.5 km, 3 laps ≈ 3–4 min.
- Metadata from Blender extras: 8 spawn slots, checkpoints, racing line, lanes, sidewalks, crossings, cow zones, bumps.
- Ambient agents: traffic (scooters, cars, trucks), pedestrians, joggers, dogs, cows; shops and street furniture as static props.
- Collision with agents crashes the rider; agents react (dodge, flinch); no reward for hitting them.
- Simulation LOD and pooling.

## Files
- `assets/blender/tracks/vn-old-quarter.blend` (chunks + `*_col` + markers)
- `packages/track-format/src/{schema.ts, parse-extras.ts}`
- `packages/sim/src/ambient/{traffic.ts, pedestrian.ts, dog.ts, cow.ts, spawner.ts, lod.ts}`
- `apps/client/src/render/{track-loader.ts, instancing.ts, agent-view.ts}`

## Steps
1. Block out the circuit in Blender with a curve; drive it in-engine early with grey boxes to tune length and corners.
2. Author markers; `track-format` parses and zod-validates them.
3. Build collision from `*_col` meshes (trimesh for road/walls, cuboids for props); tag surface types.
4. Traffic on lane splines with simple gap-keeping; pedestrians/joggers on sidewalks with crossing events; dogs idle/chase; cows amble in cow zones.
5. LOD: full sim within ~150 m of player, pooled and frozen outside; InstancedMesh for repeated props.
6. Art pass: replace blockout with the realistic modular kit (façades, shophouses, sidewalks, kerbs, road pieces with trim sheets), decals (grime, cracks, puddles, fictional shop signs), power-line tangles, vendor stalls, plastic stools, parked scooters.
7. Bake lightmaps and AO per chunk in Cycles (late-afternoon lighting), pick a matching HDRI, set a colour-grade LUT.
8. Chunk streaming: load chunks ahead of the player, unload behind; far buildings as impostors.

## Validation
- Tests: parser rejects a track missing spawns/checkpoints; agents never spawn inside the racing line's start grid.
- Manual: full lap at speed with stable 60 fps; every agent type visible in one lap.

## Risks
- Trimesh collision on large chunks can be slow — split per chunk, keep `_col` simple.
- Track size: realistic textures and lightmaps make tracks large — KTX2 everywhere, chunk streaming, keep ≤ 150 MB per track.
- Re-baking lightmaps is slow — bake per chunk on a script so one change re-bakes one chunk.
