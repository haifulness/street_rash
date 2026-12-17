# Bike Design — Roster & Reference Guide

Status: Draft v1 · 2026-12-17
Related: [system-architecture.md §5, §9, §10](system-architecture.md) · photo credits: [assets/references/bikes/SOURCES.md](../assets/references/bikes/SOURCES.md)

## 1. Direction

Bikes are **realistic**: real-world proportions, real mechanical layout (frame, engine, exhaust routing, forks, swingarm, wheels/tyres, cables, lights), PBR materials (painted metal, chrome, rubber, plastic, leather). Each bike represents a real **class** of motorcycle seen on the streets of the game's towns. The whole world is realistic too ([architecture §9.1](system-architecture.md)), so bikes share its lighting, material library and grading.

**Originality rule:** every in-game bike is an original design. Blend features from at least two reference bikes of the same class. No manufacturer names, logos, badges, tank emblems, or one-to-one copies of a model's silhouette, headlight or tank shape. Fictional brand names and decals only.

## 2. Roster

Ten bikes, from a cheap starter to a superbike. Stats are 1–10 base values before upgrades (each component +1 level, max 3; see architecture §10.1). Prices are placeholders for the economy pass.

| # | In-game name (working) | Class | Real-world references | Accel | Top speed | Handling | Brakes | Durability | Price |
|---|---|---|---|---|---|---|---|---|---|
| 1 | **Sparrow 110** | Underbone / step-through | Honda Super Cub, Honda Wave, Honda Dream | 4 | 3 | 8 | 4 | 4 | starter |
| 2 | **Workhorse 125** | Commuter standard | Hero Splendor, Honda CG125 | 4 | 4 | 6 | 4 | 7 | 2,000 |
| 3 | **Piazza 150** | Big-body scooter | Vespa GTS, Honda SH | 6 | 4 | 6 | 5 | 4 | 3,500 |
| 4 | **Trailhound 250** | Dual-sport | Honda CRF250L | 5 | 5 | 7 | 5 | 7 | 6,000 |
| 5 | **Pulse 200** | Sport commuter naked | Bajaj Pulsar NS / 180 | 6 | 6 | 6 | 6 | 5 | 7,500 |
| 6 | **Thumper 350** | Classic single | Royal Enfield Classic / Bullet | 5 | 5 | 4 | 5 | 9 | 9,000 |
| 7 | **Boulevard 500** | Cruiser | Honda Rebel, Harley-Davidson Sportster | 6 | 6 | 3 | 5 | 9 | 12,000 |
| 8 | **Dirtstreet 690** | Supermoto | KTM 690 SMC R, supermoto race bikes | 8 | 6 | 10 | 8 | 5 | 16,000 |
| 9 | **Rogue 800** | Scrambler / café racer | Ducati Scrambler, café racers (Rickman, Voxan, Buell) | 7 | 7 | 7 | 7 | 6 | 20,000 |
| 10 | **Striker 900** | Naked streetfighter | Yamaha MT-07, Kawasaki Z900 | 9 | 8 | 7 | 8 | 5 | 28,000 |
| 11 | **Apex 1000** | Supersport | Yamaha YZF-R1, Honda CBR600RR | 10 | 10 | 5 | 9 | 3 | 40,000 |

Design intent: no bike is best everywhere. Small, light bikes slip through tight Old Quarter alleys and traffic; heavy bikes win collisions and shrug off hits; the supersport is fastest on straights but fragile and twitchy over speed bumps and cobblestones. Durability sets max health and how hard a crash must be to knock the rider off.

**Multiplayer:** every bike uses the same `SPEC_STATS`; the bike you pick only changes looks and seating pose.

## 3. Modelling Specs (approximate real class dimensions)

Model in metres at real scale. These are typical figures for the class, not copies of any single model.

| Bike | Wheelbase | Wheels F / R | Seat height | Wet weight | Seating pose |
|---|---|---|---|---|---|
| Sparrow 110 | 1.23 m | 17" / 17" spoked or alloy, thin tyres | 0.76 m | ~100 kg | Upright |
| Workhorse 125 | 1.25 m | 18" / 18" spoked | 0.79 m | ~115 kg | Upright |
| Piazza 150 | 1.38 m | 12" / 12" (SH-style: 16") | 0.79 m | ~150 kg | Upright, feet on floorboard |
| Trailhound 250 | 1.44 m | 21" / 18" knobby | 0.88 m | ~145 kg | Upright, wide bars |
| Pulse 200 | 1.36 m | 17" / 17" alloy | 0.80 m | ~155 kg | Slight lean |
| Thumper 350 | 1.39 m | 19" / 18" spoked | 0.80 m | ~195 kg | Upright |
| Boulevard 500 | 1.49 m | 16" / 16" fat | 0.69 m | ~190 kg | Cruiser (feet forward) |
| Dirtstreet 690 | 1.48 m | 17" / 17" | 0.89 m | ~150 kg | Upright, wide bars |
| Rogue 800 | 1.45 m | 18" / 17" | 0.80 m | ~185 kg | Slight lean (café: tucked) |
| Striker 900 | 1.40 m | 17" / 17" | 0.82 m | ~190 kg | Slight lean |
| Apex 1000 | 1.40 m | 17" / 17" wide | 0.85 m | ~200 kg | Sport tuck |

Wheel radius and wheelbase are read from the `wheel_F` / `wheel_R` node positions in the `.glb`, so physics (suspension raycasts, contact points) matches each model.

## 4. Class Visual Briefs

- **Underbone (Sparrow):** step-through frame, plastic leg shield, front fender over a leading-link or telescopic fork, small fuel tank under the seat, rear rack. Mirrors and a rear basket are optional accessories. The most common bike in Vietnamese and Thai streets.
- **Commuter (Workhorse):** round headlight, small tank with knee pads, long flat seat, side covers, upswept chrome exhaust, rear carrier, chain guard.
- **Scooter (Piazza):** monocoque steel/plastic body, floorboard, small wheels, side-mounted engine bulge, under-seat storage, chrome trim; SH-style variant with bigger wheels and flat floor.
- **Dual-sport (Trailhound):** tall, narrow, long-travel forks, 21" front, high front fender, short plastic tank shrouds, skid plate, knobby tyres.
- **Sport commuter (Pulse):** angular tank shrouds, split seat, belly pan, underslung exhaust, alloy wheels, LED-style headlamp.
- **Classic single (Thumper):** teardrop tank with knee grips, round headlamp with nacelle, sprung or single seat, long peashooter exhaust, chrome and black paint, spoked wheels.
- **Cruiser (Boulevard):** low slung, fat tyres, forward foot controls, teardrop tank, large V-twin or parallel-twin with visible cylinders, chrome pipes stacked on one side.
- **Supermoto (Dirtstreet):** dirt-bike chassis on 17" road wheels, upside-down fork, big front disc, flat long seat, high exhaust, minimal plastics.
- **Scrambler / café (Rogue):** round headlamp, flat bench seat (or humped café seat + clip-ons), high or twin exhaust, trellis frame, dual-purpose tyres.
- **Naked streetfighter (Striker):** aggressive headlight cluster, muscular tank, exposed frame and engine, short tail, stubby exhaust, upside-down fork.
- **Supersport (Apex):** full fairing, twin headlights, windscreen, clip-on bars, rear-sets, high tail, under-tail or side exhaust.

## 5. Asset Requirements (bikes only)

| Item | Requirement |
|---|---|
| Triangles | LOD0 ≤ 20k (garage/close-up), LOD1 ≤ 8k (racing near), LOD2 ≤ 2.5k (far/bots) |
| Materials | PBR metal/roughness: paint (tintable via mask), chrome, black metal, rubber, plastic, seat, glass/light. One 2048 atlas + 1 detail normal per bike; KTX2 |
| Paint | Body paint uses a mask channel so players can pick colours/decals without new textures |
| Nodes | `wheel_F`, `wheel_R` (rotate), `fork` (steer pivot), `handlebar`, `swingarm`, `socket_rider`, `socket_weapon_L/R`, `socket_exhaust`, `light_head`, `light_tail` |
| Upgrade parts | Swappable meshes per component level: `exhaust_L0..L3`, `brake_disc_L0..L3`, `tyre_L0..L3`, `shock_L0..L3`, `nitro_bottle_L1..L3` (none at L0), `engine_cover_L0..L3` |
| Rider poses | Three seat-pose sets: `upright`, `sport_tuck`, `cruiser`; weapon swings are additive upper-body animations layered on top, so one swing set works for every bike |
| Damage | Scratched-paint/dent decal layer for knockdowns; broken mirror variants (optional) |

## 6. Reference Workflow

1. Open the reference photos in [SOURCES.md](../assets/references/bikes/SOURCES.md) for the class; collect side, 3/4 front and rear views.
2. Set up Blender scene: side-view image as a background camera reference, scaled to the class wheelbase from §3.
3. Block out wheels, frame triangle, tank, seat and engine volumes; check proportions against **two** references, then push the design away from both (originality rule §1).
4. Detail pass → bake to LOD0 → decimate LOD1/LOD2 → export via `assets/scripts/export_all.py`.
5. Review in the in-game garage viewer next to the rider at real scale.

Photos are used as **reference only**, not as textures. They are not redistributed inside the game.
