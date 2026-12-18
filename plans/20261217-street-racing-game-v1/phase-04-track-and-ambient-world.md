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

## Outcome (2026-12-17)
Built; two checks remain (below).

- **Track:** `generators/track.py` generates Old Quarter Run (2749 m, 3 laps): 14 chunks, ~1170 buildings, 2410 instanced props, 2106 collision boxes, all markers. `export_track.py` writes `track.json`, chunk GLBs with per-vertex baked light, a shared `materials.glb`, a proxy, props, the sky and a LUT (art-guide §9). It is 85 MB after optimisation, against a budget of 150 MB. The full export with bake takes ~3 min.
- **Lighting:** per-vertex bake instead of lightmap textures (art-guide §5). In the browser the bake goes in as irradiance × π. Matte materials get no environment light. Cascaded sun shadows; AgX; the 33³ LUT after the sRGB step.
- **Sim:**
  - `mapFromTrack` builds the collision: surface trimeshes with friction per surface, boxes, bump cylinders, spawn grid.
  - `Ambient` runs 184 agents: traffic with gap keeping, walkers with crossings and flinching, dogs that chase, cows kept in their zones. 150 m activation radius; crash on contact.
  - The rider/bike split with a get-up-and-remount recovery replaces the respawn (architecture §6.3).
- **Client:** chunk streaming with lod0/lod1 and proxies; instanced tinted props; pooled agent views; the rider as a separate human model. Dev URL options: `?map=proving`, `?autopilot` (a bot rides for the player since bots were added), `?reference` (the Cycles reference camera), `?seed=`, `?laps=`.
- **Measured:**
  - 118–120 fps on WebGPU (Apple M-series) at the start of the track, with 10 of 14 chunks loaded.
  - A sim tick costs ≈ 0.2 ms with one rider and 184 agents.
  - A headless autopilot completes a lap of collision with no agents.

Remaining:
- **Look-match with the Cycles reference.** Overall level and wall colours are close after the π fix. Still open: sunlit façades read brighter, distance haze is stronger, and the sun angle on the right-hand row may differ. Compare with `?reference` against `assets/renders/vn-old-quarter_cycles_graded.png`.
- **A full lap at speed at 60 fps with every agent type seen.** Measuring needs the game in a visible window. The autopilot does not avoid traffic (bots come in phase 06), so it keeps crashing into scooters.
- The look-dev page feeds its lightmap without the × π. Its bounce light is likely about 3× too dark; fix it when the look-dev is re-signed.
