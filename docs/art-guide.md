# Art Guide

How to build realistic assets for Street Rash so they export, load and perform the same way every time. Read with [architecture §9](system-architecture.md#9-asset-pipeline-blender) and [bike-design.md](bike-design.md).

## 1. Units, axes, scale
- 1 Blender unit = 1 metre; scale applied (`Ctrl+A`) before export. Real-world sizes from the references and the bike catalog (wheelbase, wheel radius).
- Blender: +Z up, vehicles and characters face **+Y**. The glTF exporter maps Blender (x, y, z) to (x, z, −y), so they come out +Y up, facing **−Z**, which matches the sim.
- Origin: vehicles at the ground point midway between the tyre contact patches; characters between the feet; props at their base.

## 2. Naming
| Pattern | Meaning |
|---|---|
| `bike_<id>`, `rider`, `weapon_<id>`, `agent_<kind>`, `prop_<name>`, `car_<name>` | Root object of an exported asset (one per `.glb`) |
| `<name>_lod0`, `_lod1`, `_lod2` | LOD meshes; the loader picks by distance |
| `<name>_col` | Collision proxy: exported for the physics, hidden in the renderer |
| `socket_<name>` | Empty marking an attachment point (e.g. `socket_seat`, `socket_hand_R`, `socket_exhaust`) |
| `wheel_F`, `wheel_R`, `fork` | Bike parts the client animates (spin, steer, suspension); wheel node positions give the physics wheelbase and radius |
| `upgrade_<component>_<level>` | Swappable upgrade part, hidden unless that level is installed |
| `checkpoint_##`, `spawn_##` | Track markers (phase 04) |
| Materials `M_<surface>` | e.g. `M_paint`, `M_chrome`, `M_rubber`; `M_paint` is tinted at runtime from the paint mask |

Custom properties on the root become glTF `extras`: `asset_type`, `lod_distances`, and for weapons `grip_offset` and `length_class`.

## 3. Budgets
The authoritative numbers live in [`assets/budgets.json`](../assets/budgets.json) and are enforced by `pnpm assets:check` (in CI). Summary:

| Asset | Tris LOD0 / LOD1 / LOD2 | Max texture |
|---|---|---|
| Bike | 20k / 8k / 2.5k | 2048 |
| Rider | 25k / 10k / 3k | 2048 |
| Weapon | 3k | 1024 |
| Pedestrian | 15k / 5k | 2048 |
| Dog, cow | 12k / 4k | 2048 |
| Car | 30k / 10k / 2k | 2048 |
| Façade module, street prop | 20k / 8k | 2048 |
| Look-dev street (one merged mesh) | 1.5M | 4096 |

Runtime textures are resized to 1024 px by `optimize.mjs` (tiling materials, so ≈ 1 texel/mm at a 1 m repeat), colour maps as KTX2 ETC1S and data maps (normal, roughness, occlusion) as KTX2 UASTC.

## 4. Texel density and materials
- Bikes and riders ≈ 1024 px/m; streets and façades ≈ 512 px/m; distant props ≈ 256 px/m.
- PBR metallic-roughness only. Base colour carries no lighting or AO; AO goes in the occlusion channel.
- Shared library in `assets/materials/` (CC0 from Poly Haven; `manifest.json`, `SOURCES.md`). Fetch with `node assets/scripts/fetch-materials.mjs`.
- Paint: bikes and cars use one `M_paint` material whose colour the game sets per rider; decals and liveries come later as a mask.
- Values to stay physically plausible: asphalt albedo 0.05–0.12, plaster 0.4–0.7, fresh snow is the only thing near 0.9; metals are metallic 1 with coloured base colour, everything else metallic 0.

## 5. Lighting
- One time of day per track. Static geometry gets a baked indirect-light lightmap from Cycles (second UV set, `TEXCOORD_1`); moving objects get the real-time sun with shadows plus the HDRI for ambient and reflections.
- The sun comes out of the HDRI. HDRIs carry the sun as a few very bright pixels: Cycles shadows them, the browser's image-based light cannot, so the two never match while the sun stays in the image. `generators/lookdev.py` (`extract_sun`) clamps every pixel above luminance 20 and turns the removed energy into the sun lamp: its direction, irradiance (W/m², the same number as three's `DirectionalLight.intensity`) and colour. Both renderers then use the clamped HDRI plus that lamp.
- The lightmap holds Cycles' indirect diffuse only. Cycles counts the world as a light, so sky light is direct and comes from the HDRI in the browser too; nothing is counted twice. It is stored sRGB-encoded after dividing by `lightmap.scale` (layout.json), which the browser uses as `lightMapIntensity`.
- Tone mapping is AgX in both Blender and the browser, with the same exposure, so the look-dev renders match (§7).

## 6. Rigs and animation
- One shared humanoid armature (MPFB2 `game_engine` rig) for riders and pedestrians; animations are retargeted, not re-keyed per character.
- Rider pose sets: `upright`, `sport_tuck`, `cruiser`; additive clips `swing_L`, `swing_R`, `fall`, `bail_getup`.
- Weapons share one grip point (`socket_grip` at the origin) and a `length_class` (`short` hand, `medium` bottle, `long` bat), so one swing animation fits all.
- Animals: small hand-keyed sets: idle, walk, trot or run, flee, flinch.

## 7. Pipeline
```
assets/blender/generators/*.py  ──(Blender, headless)──▶  assets/blender/**/*.blend
assets/blender/**/*.blend       ──export_all.py────────▶  assets/build/*.glb       (raw)
assets/build/*.glb              ──optimize.mjs─────────▶  apps/client/public/assets/*.glb  (meshopt + KTX2)
apps/client/public/assets/*.glb ──check-budgets.mjs────▶  pass / fail
```
- `pnpm assets:build` runs everything (needs Blender 5.x on PATH and KTX tools; `assets/scripts/setup-tools.sh` installs KTX locally).
- `pnpm assets:check` only checks budgets on the committed runtime files, so CI needs neither Blender nor KTX.
- Generated `.blend` files are not committed: the generator scripts are the source. When an asset is taken over by hand-modelling, its `.blend` moves to `assets/blender/hand/` and is committed (with Git LFS).
- Runtime `.glb` files in `apps/client/public/assets/` are committed so the client builds without Blender. `optimize.mjs` also writes `manifest.json` there; the client loads only the models listed, and bikes without one keep their primitive placeholder.
- The look-dev bundle (`apps/client/public/assets/lookdev/`) is dev-only and not committed: `pnpm assets:build lookdev` rebuilds it (about 20 s on an M-series GPU).

## 8. Look-dev
`generators/lookdev.py` builds a short old-quarter street from the kit, places a Sparrow with a seated rider, two parked Sparrows, a pedestrian, a dog and the sedan, bakes the lightmap and renders the Cycles reference. `pnpm dev` → `/lookdev.html` renders the same scene in the browser, with the reference revealed under the pointer.

![Cycles reference of the look-dev street](images/lookdev-cycles.jpg)

Sign-off (2026-12-17): geometry, camera, placements, sun direction and shadows match; the browser is slightly lighter in shade (no ambient occlusion yet; that comes with post-processing). WebGPU on an Apple M-series laptop: 120 fps (vsync cap), 8.3 ms per frame at 1600×900.
