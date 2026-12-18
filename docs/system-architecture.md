# Street Rash — System Architecture

> Working codename. The genre (street motorbike racing with melee combat) is fine; ship under an original title, logo, characters and art — do not borrow names, art or music from existing games in the genre.

Status: Draft v1 · 2026-12-17

## 1. Product Summary

A browser-based 3D motorbike racing game. Eight riders race through ordinary town and city streets (not pro circuits) full of pedestrians, joggers, dogs, cows, shops, traffic and speed bumps. Riders swing a hand-held weapon at the nearest opponent. Players earn cash, buy bikes and upgrade components.

### Decisions (confirmed with user)

| Topic | Decision |
|---|---|
| Platform | Web browser, desktop first (keyboard) |
| Opponents | 7 others; **single-player vs bots first**, online multiplayer added later |
| Setting | **Mixed global** — each track a different real-world-inspired town |
| Art | **Realistic everywhere**: bikes, riders, people, animals, vehicles and streets, built from real photo references with PBR materials and baked lighting; modelled in Blender, exported as glTF — see §9 and [bike-design.md](bike-design.md) |
| Physics | Rapier (WASM) |
| Progression | **Race winnings + accounts**, saved server-side |
| Upgrades | Max **3 levels per component** |
| Multiplayer fairness | All bikes use one identical "spec" stat profile online |
| Controls | W accelerate · S brake/decelerate · A/D steer · Space swing · Enter nitro (cooldown) |

## 2. Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Language | TypeScript (strict) everywhere | One language for client, sim, API, future game server |
| Build | Vite + pnpm workspaces | Fast dev loop, native WASM support |
| Rendering | Three.js PBR (`MeshStandard/PhysicalMaterial`), WebGPU renderer where supported, WebGL2 fallback | Mature glTF pipeline; WebGPU gives headroom for realistic scenes |
| Lighting | Lightmaps + AO baked in Blender Cycles; HDRI sky/environment; one real-time sun with cascaded shadows for moving objects; light probes for dynamic objects | Realistic light at a cost browsers can afford |
| Post-processing | Three.js TSL post-processing (`three/webgpu` `PostProcessing` + nodes): AgX tone mapping, GTAO, bloom, SMAA/TAA, light motion blur; each toggled by quality preset. Works on both WebGPU and the WebGL2 fallback (pmndrs `postprocessing` does not support `WebGPURenderer`) | Most of the "realistic" look comes from light and post-processing |
| Texture & material sources | Own photos, Poly Haven / ambientCG (CC0) PBR materials and HDRIs, Substance-style tiling + trim sheets + decals | Licensed, consistent, reusable |
| Characters | MPFB2 (MakeHuman for Blender; CC0 output) base humans, own rig; animal models built in Blender | Realistic people without licensing traps |
| Physics | `@dimforge/rapier3d-compat` (client) → `@dimforge/rapier3d-deterministic` when multiplayer lands | Same API in browser and Node |
| UI (menus, garage, HUD) | React + Zustand, DOM overlay above the canvas | Menus are forms/lists; keep them out of WebGL |
| Audio | Web Audio API (thin wrapper) | Engine pitch follows RPM, positional SFX |
| Assets | Blender 4.x → glTF 2.0 (`.glb`) → `gltf-transform` (meshopt + KTX2) | Small downloads, GPU-compressed textures |
| API | Node 22 + Fastify | Accounts, economy, garage |
| Auth | Better Auth (email + OAuth), cookie sessions | Standard, self-hosted |
| DB | PostgreSQL + Drizzle ORM | Relational economy data, migrations |
| Tests | Vitest (sim, API), Playwright (smoke) | Sim must be headless-testable |
| Hosting | Client: static CDN (Cloudflare Pages / Vercel) · API: Fly.io/Railway · DB: Neon/managed PG | Cheap, scales later |

## 3. Repository Layout

```
street_rash/
├── apps/
│   ├── client/            # Vite app: renderer, input, audio, UI, asset loading
│   └── api/               # Fastify: auth, profile, economy, garage, race results
├── packages/
│   ├── sim/               # Pure game simulation: physics, bikes, combat, AI, race rules (no DOM, no Three.js)
│   ├── shared/            # Types, stat tables, bike/weapon/upgrade catalogs, constants, zod schemas
│   └── track-format/      # Track metadata schema + loader (checkpoints, racing line, spawns, ambient zones, street network)
├── assets/
│   ├── blender/           # .blend sources (bikes/, riders/, weapons/, props/, tracks/)
│   ├── references/        # Reference boards + SOURCES.md (photo links & licenses, not redistributed)
│   └── scripts/           # Blender Python export scripts, gltf-transform pipeline
├── docs/
└── plans/
```

**The key boundary:** `packages/sim` owns all gameplay truth and runs headless. `apps/client` only reads sim state to draw it and feeds inputs in. This lets the same sim run inside a Node game server when multiplayer arrives, without rewriting gameplay.

## 4. Runtime Architecture (single-player)

```mermaid
flowchart LR
  subgraph Browser
    IN[Input: WASD / Space / Enter] --> CMD[InputCommand per tick]
    CMD --> SIM
    subgraph SIM[packages/sim · fixed 60 Hz]
      PHY[Rapier world]
      BIKE[Bike controllers x8]
      CMB[Combat system]
      AI[Bot drivers x7]
      AMB[Ambient agents: traffic, peds, dogs, cows]
      RACE[Race rules: laps, checkpoints, positions]
    end
    SIM -- snapshot --> REN[Three.js renderer + interpolation]
    SIM -- events --> AUD[Audio]
    SIM -- events --> HUD[React HUD]
    UI[React menus / garage]
  end
  UI <-- HTTPS JSON --> API[Fastify API]
  SIM -- race result --> API
  API <--> DB[(PostgreSQL)]
```

### 4.1 Game loop

- **Fixed timestep 60 Hz** for sim (accumulator pattern); render at display rate with interpolation between the last two sim states.
- Each tick: collect `InputCommand { throttle, brake, steer, swing, nitro }` for every rider (human from keyboard, bots from AI) → apply bike forces → combat → ambient agents → `world.step()` → race rules → emit events (`hit`, `knockdown`, `lapComplete`, `finish`, `crash`).
- Sim is driven only by inputs + seed, so it is replayable (debug replays now, netcode later).

### 4.2 Entity model

Plain ECS-lite: typed arrays/maps of components keyed by entity id inside `sim`, no heavy ECS library.

| Entity | Key components |
|---|---|
| Rider+Bike | rigid body, `BikeStats`, `BikeState` (speed, lean, nitro charge/cooldown), `RiderState` (health, weapon, knocked-down timer), `RaceProgress` |
| Ambient vehicle | kinematic body, lane-spline follower |
| Pedestrian / jogger / dog / cow | kinematic body (dynamic on impact), behaviour state machine |
| Static prop | fixed collider from track collision mesh |
| Speed bump | fixed collider + tagged sensor (for SFX/suspension kick) |

## 5. Bike Physics (Rapier)

Arcade-feel, not a simulator. One **dynamic rigid body** per bike (capsule/box compound for chassis + rider) plus **two wheel raycasts** (front/rear) for ground contact and suspension.

- **Suspension:** per-wheel spring-damper force from raycast hit distance — gives speed-bump kicks and airtime naturally.
- **Drive/brake:** force along the bike's forward vector at the rear contact, capped by `topSpeed`; drag + rolling resistance.
- **Steering:** yaw torque scaled by speed and `handling`; visual **lean** is computed (70% of the angle that balances the turn, capped at 30°, rolling in more slowly on heavier bikes) and applied to the render model and rider pose, not to the physics body — keeps the bike from falling over, and keeps heavy street bikes from lying over on their side.
- **Upright stabilisation:** angular constraint (lock X/Z rotation with soft spring) while riding; released on knockdown so the rider ragdolls/tumbles.
- **Grip:** lateral velocity damping scaled by tire grip; surfaces (asphalt, cobble, dirt) tagged on colliders modify grip.
- **Nitro (Enter):** while active, +thrust and +top speed for `nitroDuration`; then `nitroCooldown` starts. Values come from stats. A landed hit takes 35% of the cooldown off for the striker, and a knockdown makes the boost ready at once (`Nitro.recharge`), so fighting also helps win the race.
- **Collisions:** contact force events above a threshold against walls, vehicles, cows or pedestrians → `crash` (knockdown). Side-swipes between bikes push, not crash.

## 6. Combat

### 6.1 Weapons

All weapons share one shape class (a held, one-handed club-like object) so a single swing animation and hitbox fit all of them.

Every weapon fights the same, so the pick is style only: no weapon has an advantage, and neither does kicking. The reach is what a kick can really reach: the hit zone runs from 0.3 m to 1.24 m out from the bike's centre line, which is where the boot lands with the rider hanging off the seat, and where a weapon's tip lands with the arm at full stretch, since every weapon model ends 0.55 m from the fist (`TIP` in `assets/blender/generators/weapons.py`; the simulated chain is 0.55 m too).

| Weapon | Reach (hit zone width) | Damage | Hits to knock off | Swing time | Cooldown |
|---|---|---|---|---|---|
| No weapon: kick | 0.94 m | 25 | 4 | 0.47 s | 0.5 s |
| Rolled newspaper, glass bottle, tennis racket, metal chain, bat | 0.94 m | 25 | 4 | 0.47 s | 0.5 s |
| Police baton (police only) | 0.94 m | 25 | 4 | 0.47 s | 0.5 s |

Weapons never wear out or break.

**How a blow feels.** Swings are flat and wide: the arm goes out at shoulder height, cocked back behind with the torso coiled, sweeps round at full stretch (the wrist turned so the weapon lies level and leads) and follows through to the front. A chain is not rigid: the client simulates its links hanging from the fist (`render/chain-rope.ts`), so it trails, whips and drapes; kicks chamber the knee high and stamp out straight. A hit shoves the victim sideways (`WeaponDef.shove`, 2.2–4 m/s), rocks their bike away from the blow (a visual recoil spring in `BikeView.knock`), throws sparks, shakes the camera, and, when the player is the striker or the victim, freezes the riders' animation for about 0.06–0.1 s (hit-stop, client only).

Weapon definitions live in `packages/shared/src/catalog/weapons.ts` (values above are the current tuning; swing time is wind-up + active + follow-through); adding a weapon is data + a Blender model.

**Getting a weapon (loadout + steal).** Each rider starts with a weapon chosen before the race: the player picks theirs in the garage screen shown while the race loads (no weapon, newspaper, bottle, racket, chain or bat; `apps/client/src/ui/garage.ts`; `?weapon=` skips it), and bots get one picked from the race seed. A rider with no weapon kicks out sideways instead of swinging (`WeaponDef.move`, the rider's `kick_L`/`kick_R` clips). When a weapon hit knocks a rider down, the attacker takes the victim's weapon if it ranks higher (no weapon < newspaper < bottle < racket < chain < baton < bat; a trophy only, since all fight the same) and the victim gets the attacker's in exchange. There are no pickups on the track.

### 6.2 Swing side rule

On **Space**, if the weapon is off cooldown:

1. Find the **closest opponent** (other riders still on their bikes), at any distance.
2. `side = sign(dot(opponent.pos − me.pos, me.right))` → swing **left** or **right**; dead ahead or behind counts as right.
3. With nobody else riding, swing right. The swing always plays and can miss.
4. A swing starts on the press of Space (holding it does not repeat). The client latches a tap until the next sim tick reads it, so a quick tap is never lost.
5. During the swing's active ticks the sim tests a box on that side (from 0.3 m out to 0.3 m + reach, 1.8 m long, at arm height) with a Rapier shape intersection. Only bike colliders count, so ambient agents and the static world are never hit. The nearest rider in the box takes damage and a sideways shove (added over 6 ticks after tyre grip, so the bike swerves and recovers). One swing hits at most one rider.

As built: `packages/sim/src/combat/{target-side,swing,combat}.ts`. The snapshot carries `SNAPSHOT.WEAPON`, `SWING_PHASE`, `SWING_SIDE`, `SWING_PROGRESS` and `HEALTH`; events are `swing`, `hit` and `weaponSwap`. The client plays `swing_L`/`swing_R` as additive clips over the seated pose, keyed to the sim's swing progress, holds the weapon model in the striking hand, and shows sparks and camera shake (`apps/client/src/render/hit-fx.ts`).

### 6.3 Health & knockdown

- Rider `health` 0–100. Only weapon hits take health, so a rider goes down after 3–5 hits (§6.1). Crashes cost none.
- **What knocks a rider off.** Small and big things are treated differently:
  - **Weapon hits** that take the last health.
  - **Big things hit fast.** Walls, poles, trees, stalls, parked scooters, cars, scooters, trucks, cows and other riding bikes all count. The rider falls only when the bike loses more than `crashSpeedLoss` in one step: 9–13 m/s (about 32–47 km/h), tougher bikes higher. Slower, the bike just stops.
  - **Tipping right over**, which is rare.
  - **Small things never throw the rider.** Pedestrians, joggers, dogs, street tables and riders on foot (getting up or walking back to their bike) go down instead. The bike rides through, keeps 80% of its speed and hops up a little (0.12 × speed, at most 2.5 m/s).
  - **They get back up.** A knocked-over walker, jogger, dog or cow is down for 3 s: it topples over, lies still, then pushes itself back up (`AGENT.KNOCKED` gives the client how far through it is) and carries on.
  - **How it's built.** Small agents and tables are sensors, which wheel and walking queries ignore. Tables are `knockable` boxes in `track.json` (`packages/sim/src/props.ts`); a knocked one lies on its side in the client for the rest of the race. Events: `propKnocked`, `riderTrampled`.
- **Knockdown** (from crash or health ≤ 0) never ends the race. The rider and the bike come apart: the bike tumbles under physics; the rider (a separate human model) is thrown clear (the bail clip, then sliding on the side with a little rocking, never rolling over), slides to a stop, lies still for a moment and gets up. Bots then walk to wherever the bike came to rest, stand it up facing the race direction and climb back on, about 4–6 s in all. The player runs back themselves (`Sim.setWalkControl`: W runs at 5.5 m/s, S steps back, A/D turn; the camera follows them on foot and a HUD arrow points to the bike with its distance), so they can dodge traffic, and press Space within 2 m of the bike to stand it up (`RiderStatus.canLift`). Everyone else keeps racing meanwhile. Only a bike that has left the course (more than 30 m from the last good riding spot, fallen through the world, or come to rest inside a building) is brought back to that spot. A riderless bike uses full CCD while it tumbles, so it does not pass through walls. As built: `packages/sim/src/bike/recovery.ts` (deterministic; the rider's state, progress, position and heading are in the snapshot as `SNAPSHOT.RIDER_*`) and `apps/client/src/render/rider-view.ts`. A weapon hit that takes the last health knocks the rider down the same way (crash cause `hit`). Riders get back on with full health.
- Weapons change hands on a knockdown only as §6.1 says; nothing is dropped on the road.

### 6.4 Ambient creatures and people

Pedestrians, joggers, dogs and cows are **obstacles, not targets**. They react (step back, jump aside, cows stay stubborn). Riding into people or dogs knocks *them* over and costs some speed; riding into a cow is a big-thing hit (§6.3). No reward for hitting them. Weapon shape casts ignore them.

## 7. Bots (AI)

- Each track exports a **racing line spline** + lane offsets.
- Bot steering: pure-pursuit on a look-ahead point on the spline at a per-bot lateral offset; PID on speed toward a target speed from upcoming curvature.
- **Obstacle avoidance:** 3 forward raycasts shift the lateral offset around traffic/cows/bumps.
- **Combat brain:** swing when an opponent is within reach on one side; per-bot aggression and accuracy.
- **Personality per bot:** skill (0–1), aggression, nitro habit. Mild rubber-banding (difficulty setting).

**As built (`packages/sim/src/ai/`):** `Bots` reads the snapshot each tick and fills one `InputCommand` per bot before `sim.step`, exactly where the player's keyboard input goes. Bots get no special physics.
- **Line and speed.** Pure pursuit on the racing line at the bot's offset, looking 6 m + 0.5 s ahead. In bends the look-ahead shortens (down to 5 m) until the straight path to the aim point stays on the road, so bots don't cut across the inside kerb. Target speed comes from the curvature ahead, using at most 45–75% of the bike's grip by skill, less when far off the line. Bots slow for speed bumps.
- **Avoidance.** Traffic, walkers, animals and riders within 2.2 s ahead are obstacles. Each candidate offset across the road (kerb margin 0.9 m, from `track.json` `roadHalfWidth`) is scored:
  - the swerve, reachable at the bike's lateral rate;
  - the speed it allows behind whatever is in that lane;
  - a cost for the oncoming lane;
  - a large penalty for a head-on.
  A vehicle alongside rules out cutting across it. A boxed-in bot creeps at 1.5 m/s rather than stopping dead.
- **Combat.** A bot swings when a rider is within reach on one side (a hit zone 2.6 m long, so a rider half a bike ahead or behind counts). Bots with aggression ≥ 0.45 close to just inside reach of a rider within 7 m ahead or behind, but only on straights and only when nothing is in the way. Nitro fires on straights by nitro habit.
- **Duels.**
  - Every half second, a racer with aggression ≥ 0.3 may pick a fight with the nearest rider within 30 m on its way. The chance is aggression × 0.4, and the player counts as half as far away.
  - Like a hunting cop, it then catches up, or waits (never below 8 m/s) for a rider behind, and holds just inside reach beside them, swinging more eagerly.
  - A duel lasts 4–8 s. It ends sooner when the bot lands a blow, the target goes down, slows below 6 m/s or finishes, or they get 45 m apart.
  - The bot then rests 5–10 s before picking another fight.
  - On the fork test track this about doubles the blows per race, from about 10 to about 20.
- **Personalities.** Seven named riders (`personalities.ts`). Difficulty scales skill and aggression. Rubber-banding moves skill by at most 3–8% with the gap to the player.

### 7.1 Race flow

**As built (`packages/sim/src/race/race.ts`):** `Sim` runs a `Race` whenever it has a track (`race: false` just rides the track).
- **Grid.** A 3 s countdown holds every rider with neutral input.
- **Laps.** Laps come from crossing the track's checkpoints in order, so a short cut doesn't count. The first crossing of gate 0 starts lap 1; each later one completes a lap.
- **Positions.** Riders are ranked by finish time, then by course progress, then by id. Progress is the distance from the start line to the last gate crossed plus the distance since that gate, capped at the next gate.
- **Finish.** Once the first rider finishes, the others have 120 s to finish, then the race is over.
- **Results.** Position, time, best lap, laps, clean laps (no fall), knockdowns given and falls.
- **Resets.** A rider is put back on the road a little behind, facing the course, in a spot clear of other riders:
  - when stuck, gaining under 4 m in 6 s;
  - when riding the wrong way faster than 2 m/s for 4 s; the HUD warns after 1.5 s.
  A rider who rode past a gate without crossing it goes back to just before that gate. Fallen riders are left to their crash recovery.
- **Events.** `raceStart`, `lap`, `finish`, `raceOver` and `reset` go out on the sim event stream.

The client shows position, lap, clock, the countdown, a wrong-way notice and a results table with the payout preview (`racePayout` in `packages/shared`). After the player finishes, a stand-in bot rides for them. In dev, `?autopilot` lets a bot ride for the player all race, and `?laps=N` changes the lap count.

### 7.2 Police

**As built (`packages/sim/src/police/police.ts`):** a race can have police bikes (`SimOptions.police`; the client runs 2 on a Striker 900 tuned 12% faster). They are extra riders after the racers, driven by the sim itself, and never appear in standings or results.
- **Off duty** a police bike is parked: its body is disabled far below the course and the snapshot marks it not `PRESENT`, so the client hides it and bots ignore it.
- **Patrols.** The first arrives 30 s after the start, then each slot comes back 35–70 s after its last cop left. A cop arrives 45 m behind a racer picked from the seed, in a clear lane, a little faster than its target, with a baton and full health.
- **Hunting** (30–45 s). The bot AI rides it in hunt mode: it ignores its target as traffic, fires nitro while more than 8 m behind, lines up just inside baton reach and swings only at its target. If the target goes down or finishes, it switches to the nearest racer within 50 m, or leaves.
- **Leaving.** It rolls at 7 m/s along the road edge and is parked again once every racer is 70 m away (or after 25 s). Riders can fight back: knocking a cop down can win its baton.
- **Events.** `policeArrived`, `policeTarget`, `policeLeaving`, `policeGone`. The HUD shows "POLICE!" when one comes for the player. Police bikes are white with a flashing red and blue light bar; their riders wear the police outfit.

## 8. Ambient World ("living street")

- **Traffic:** cars, scooters, tuk-tuks, trucks on lane splines (both directions), kinematic; pooled.
- **Pedestrians / joggers:** sidewalk splines; occasional scripted crossings at crossing zones.
- **Dogs:** idle near shops, sometimes chase passing bikes for a few metres, running beside the bike rather than into its path.
- **Cows (on some tracks):** stand or amble across road segments; heavy, immovable for bikes.
- **Speed bumps:** fixed colliders authored in Blender.
- **Simulation LOD:** full behaviour within ~150 m of the player; frozen/hidden beyond; pooled instances to keep GC and draw calls low.
- Spawn zones, densities and agent types are authored per track as metadata (§9.3).

**As built (`packages/sim/src/ambient/`):** one `Ambient` per race, created from `track.json` with its own seeded generator so agents never change other random draws. Each agent is a kinematic Rapier body moved before the physics step:
- Traffic follows its lane with an intelligent-driver model, keeping a gap to the vehicle ahead and treating riders in its lane as vehicles.
- Walkers follow sidewalks and sometimes cross at crossings. A fast rider nearby makes them flinch: they step aside or freeze.
- Dogs chase a passing rider for a few seconds within a leash of their spot, then trot home. Cows graze and amble inside their zone.

Agents more than 150 m from every rider are frozen and their colliders disabled.

After the step, a new contact between a rider and an agent emits `agentHit`. People and dogs are sensors: they fall down for a few seconds and the bike rides on (§6.3). Vehicles and cows are solid: above the bike's `crashSpeedLoss` the rider is knocked off (`crash` with cause `agent`, or `impact` when the physics step already stopped the bike that hard); slower, the bike stops. Hit vehicles and cows stop. The snapshot carries every agent's position, heading, speed, state and active flag (`SimSnapshot.agents`). The client draws the nearest active agents of each kind from a fixed pool of models (`apps/client/src/render/agent-view.ts`).

With 184 agents on Old Quarter Run, a sim tick costs ≈ 0.2 ms for one rider and ≈ 0.4 ms for eight (Apple M-series, Node). Old Quarter now runs 149: cars and scooters were halved (11 and 24) so a 3-lap race stays near 9 minutes.

## 9. Asset Pipeline (Blender)

### 9.1 Art direction

**Realistic, grounded, slightly graded for readability.** Everything, from bikes and riders to street surfaces and cows, is modelled at real scale with physically based (PBR) materials, so the game should look like a real street on a real day.

- **Bikes:** original designs from real-world classes ([bike-design.md](bike-design.md)).
- **Streets:** modular kits per track (façade modules, sidewalks, kerbs, road pieces) textured with **trim sheets** and tiling PBR materials, then made specific with **decals** (grime, cracks, puddles, oil stains, posters, shop signs in fictional names) and vertex-painted blending (dust, wetness).
- **People:** MPFB2 base humans with varied body types, clothing per region, shared skeleton; riders, pedestrians and joggers share one rig.
- **Riders:** heavy-set, muscular street racers in full-face helmets (smoked visor, centre stripe, vents, spoiler). Six street styles, one model each (`riders/rider_<style>.glb`, same skeleton and clips): leather jacket and jeans, open vest over a bare chest with a belt and chain, blazer over a shirt, track suit, shirtless with jeans, and tee with jeans. Clothing stands off the body and is smoothed, so it reads as fabric rather than paint; untucked tops and jackets hang over the seat, and the trousers' seat is filled in. Each style has a few colour palettes (`outfits` extra, tinting the `M_<slot>` materials). Police ride `rider_police.glb`: a navy race suit with hi-vis stripes and armour.
- **Crews:** each racer rides for a street crew (`apps/client/src/render/crews.ts`: Phantom 13, Black Cobras, Night Wings, Bone Yard, Steel Daggers, Hell Hounds, Thunder Kings, Iron Claws), with a club badge drawn in the browser: the crew name round a coloured ring, an emblem in the middle. It sits on the rider's back (a patch on clothes, the emblem as a tattoo on bare skin), on both sides of the helmet (`M_crew_*` decal meshes the rider generator UV-maps for the client to texture) and on both sides of the bike's tank (decals projected onto the paint), and the results table lists each rider's crew. Police wear no badge.
- **Streets:** the Old Quarter's main road and side streets are 7.2 m kerb to kerb: two 3.6 m lanes, one each way, with a dashed centre line. The shortcuts are single lane: the back street is 4.4 m with one-way traffic the race's way, the alley 3.2 m, and the cut across the square 4 m. Narrow roads keep riders close enough to fight. The grid is two abreast, 3.2 m between rows. The route has 3 m sidewalks.
- **Street furniture:** traffic lights on gantries before every crossing (lamps and countdown driven live by the sim's signals), road signs (speed limit, no entry, give way, no parking, no horn), blue street-name plates, street lamps, green wheeled bins and small roadside shrines. Built in `assets/blender/generators/facade.py`, placed by `TrackBuilder.street_furniture`; all instanced props with collision boxes.
- **Animals:** dogs and cows modelled and rigged in Blender with small hand-keyed sets (idle, walk, trot/run, flee, flinch).
- **Vehicles:** cars, trucks, tuk-tuks, buses as realistic but original models (no real brand logos).
- **Light:** each track has one time of day (e.g. Old Quarter late afternoon), baked lightmaps for static geometry, a matching HDRI, and a real-time sun for moving objects.
- **Readability:** keep gameplay readable despite realism: rider outlines/name tags, slightly brighter bikes than the background, colour-graded LUT per track.

Each track's look comes from a **reference board** built from real photos of that kind of street (Wikimedia Commons, Mapillary, Flickr CC, own photos), recorded in `assets/references/<track>/SOURCES.md`. Photos guide modelling; they become textures **only** when the license allows it (CC0 / own photos preferred).

### 9.2 Budgets

| Asset | Tris (LOD0) | Textures |
|---|---|---|
| Bike | ≤ 20k (LOD1 ≤ 8k, LOD2 ≤ 2.5k) | 1 × 2048 PBR atlas + paint mask, KTX2 |
| Rider (rigged) | ≤ 25k (LOD1 ≤ 10k, LOD2 ≤ 3k) | 2048 body + 2048 outfit PBR sets, swappable outfits |
| Weapon | ≤ 3k | 512–1024 PBR |
| Pedestrian (rigged) | ≤ 15k (LOD1 ≤ 5k, far: impostor / VAT crowd) | shared 2048 PBR outfit atlases |
| Dog / cow (rigged) | ≤ 12k (LOD1 ≤ 4k) | 2048 PBR (fur/hide) |
| Car / truck / tuk-tuk | ≤ 30k (LOD1 ≤ 10k, LOD2 ≤ 2k) | 2048 PBR atlas + paint mask |
| Track chunk | ≤ 1.5M tris per visible area (after LOD/culling) | trim sheets + tiling sets (2048), decals atlas, lightmaps (2048–4096 per chunk), KTX2 |
| Download | ≤ 40 MB to reach the garage; each track ≤ 150 MB compressed, streamed by chunk | Cache API / Service Worker for repeat visits |

Frame targets (with quality presets):

| Preset | Target hardware | Target |
|---|---|---|
| High | Mid-range discrete GPU (e.g. RTX 3060 class) or Apple M2/M3 | 60 fps at 1440p, full post FX |
| Medium | Apple M1 / recent laptop GPU | 60 fps at 1080p, reduced shadows/AO |
| Low | Integrated GPU (Intel Iris Xe class) | 60 fps at dynamic resolution ~720p, no AO, short draw distance, fewer agents |

Budgets: ≤ 800 draw calls on High (WebGPU), ≤ 400 on Low; `InstancedMesh`/`BatchedMesh` for repeated props; 3 LOD levels for every agent and vehicle; impostors for far buildings and crowds; frustum + distance culling per chunk; dynamic resolution scaling to hold frame rate.

### 9.3 Naming conventions & export

- `*_col` meshes → exported as **collision** geometry (not rendered); simplified convex/trimesh.
- Empties with custom properties export as glTF `extras` and become track metadata:
  - `checkpoint_##`, `spawn_##` (8 grid slots), `racingline` (curve), `lane_##`, `sidewalk_##`, `crossing_##`, `cowzone_##`, `bump_##`.
- Riders: one shared armature; three seat-pose sets (`upright`, `sport_tuck`, `cruiser`) chosen by bike class, each with `ride_idle`, `lean_L/R`, `nitro`; `swing_L`/`swing_R` are additive upper-body actions that layer on any pose; plus `fall`, `bail_getup`.
- Bikes: separate nodes for `wheel_F`, `wheel_R`, `fork`, `handlebar`, `swingarm`, plus `socket_rider` / `socket_weapon_L/R` empties; wheel node positions give wheelbase and wheel radius to the physics; per-component meshes so visual upgrades can swap parts (`exhaust_L0..L3`, `tyre_L0..L3`, …). Full list in [bike-design.md §5](bike-design.md).
- `assets/scripts/export_all.py` (Blender headless) → `.glb`; `pnpm assets:build` runs `gltf-transform` (dedup, meshopt, KTX2) → `apps/client/public/assets/`.
- `packages/track-format` parses `extras` into a typed `TrackMeta` validated with zod at load time.
- **Street network (format version 2).** A track has one closed **main route** (`centerline`): laps, gates, the grid and positions are measured along it. On top of it, `track.json` can list **branches** (other ways round part of the route: a fork, an alley, a cut across a square), each with its own points, half-width, racing line and the main-route distances `from`/`to` where it leaves and rejoins; **side streets** that don't rejoin (scenery and cross traffic); **junctions** (with an optional traffic-light cycle); and open **lanes** that chain into each other through junctions with `next`. Version 1 files still load, as a network with only the main route.
- **Where a rider is: `RouteNetwork.locate`** (`packages/track-format/src/route.ts`) gives the path a point is on, the distance along it, and the equivalent main-route distance: on a branch it runs evenly from `from` to `to`, so a lap measures the same whichever way you go. It is height-aware: only road within 2.5 m of the point's height counts, so a rider under a bridge is never measured as on it. And it remembers: given the rider's last position, it looks 40 m either way along the same path and keeps the rider there until they cross its kerb onto another road, go well past the kerb, or ride off a branch's end, so nobody flickers between paths at a fork. On the Old Quarter it costs about 1.5 µs a rider on the road (12 µs off it).
- **Racing on the network.**
  - **Race** (`packages/sim/src/race/race.ts`): positions and laps use each rider's main-route distance from `locate`. A gate counts only for riders within 2.5 m of its height. The track format rejects a gate on a stretch a branch skips.
  - **Resets:** a stuck or wrong-way rider on a branch is put back along that branch. A rider down a side street is never "wrong way" (it isn't part of the course); one who stays there makes no progress, and the stuck rule puts them back on the route at the junction.
  - **Bots** (`packages/sim/src/ai/route-choice.ts`): each bot follows its own closed line, the racing line with the racing line of every branch it chose spliced in. Between 90 and 25 m before a fork, while both lines still run together, a racer decides: a plain alternative street is a coin toss; bolder, sharper riders favour alleys and cut-throughs. A hunting cop goes the way its target went. Bots find themselves on their line near where they were and at their height, so a figure-8 crossing doesn't confuse them.
- **Traffic lights** (`packages/sim/src/ambient/signals.ts`): a fixed cycle from the tick (green, amber, all-red; then the other way), so races replay exactly. At each junction the first road listed is one group and every other road the other. The snapshot carries two colours per junction (`SimSnapshot.signals`) for the client to light the lamps.
  - Cars stop at a line 1.5 m short of the road they cross, on red or on an amber they can stop for.
  - Racers are never made to stop: the danger of running a red is the cross traffic.
  - The client lights them (`apps/client/src/render/signals-view.ts`). Each traffic-light prop is matched to its junction and group, and its lamps are drawn live: one lit lamp per head, plus a countdown to the next change (`Signals.remaining`).
- **Guidance in the client:**
  - `ui/route-guide.ts` shows a hint 2.5 s before each fork ("ALLEY ←") and a wrong-way notice down a side street.
  - `ui/minimap.ts` draws a corner map turned with the camera, with racers and police as dots.
  - Painted fork arrows on the route (`fork_arrow` in `generators/track.py`) mark each fork.
- **Under a roof** (tunnel ceiling or bridge deck, found by `TrackView.roofAbove`):
  - exposure eases up by as much as 1.1 stops, and falls back faster outside;
  - bikes switch on headlight beams;
  - the player's bike also lights the road with a spot light.
- **Building the network** (`assets/blender/generators/network.py`, `ground.py`, `track.py`):
  - Streets are laid out as centre lines with widths. Junctions are found where they cross or end on one another.
  - The ground of every street, the plazas and the rounded junction corners is one constrained triangulation, where road wins over plaza, sidewalk and shoulder. Kerbs are the edges where sidewalk meets the rest.
  - Shophouses follow the outline of the paved area, so none can stand on a street.
  - Render chunks are 140 m squares of the map.
  - **Plazas** (`plazas` in `track.json`, an outline each): a quarter of the pedestrians stroll about inside them.
  - `check-tracks` fails a track with a building on a road.
  - **Raised and sunk roads:**
    - A street's height follows smooth ramps: the grade eases in over 35 m, holds at 7% and eases out, changing by no more than 2% per 10 m.
    - The overpass carries the route 6.5 m over its own earlier stretch, on a deck with piers.
    - The underpass takes it 6 m under a cross street, through a tiled tunnel whose roof is that street.
    - Walls, parapets, the deck and the tunnel ceiling all have collision.
    - `check-tracks` fails a track whose race line climbs too steeply or bends too sharply in height, or where a rider on a bridge and one under it can't be told apart.
- **Road collision:** trimeshes are built with Rapier's internal-edge fix. Without it, a fast bike catches the edges between road triangles and stops dead.
- **Lanes through junctions:** an open lane hands its cars to one of its `next` lanes, at the point where that lane passes, which also covers joining a roundabout midway. A car about to join gives way to traffic on that lane less than 1.2 s plus a car's length away, and sees the car ahead on it. Walkers already turn round at the ends of open sidewalks.

## 10. Progression & Economy

### 10.1 Bikes and components

Eleven bikes across real-world classes, from a 110 cc underbone starter to a 1000 cc supersport ([roster](bike-design.md#2-roster)). Each bike has base stats; each component adds a level bonus, **max level 3**.

| Component | Affects |
|---|---|
| Engine | acceleration, top speed |
| Gearbox | acceleration curve |
| Tires | grip, handling |
| Brakes | braking |
| Suspension | bump/landing stability, handling on rough surfaces |
| Nitro kit | nitro thrust, cooldown |
| Frame/armor (optional) | max health / crash resistance |

Final stats = `base[bike] + Σ component[level]`, computed in `packages/shared` so client, API and future server agree. In **multiplayer** the sim ignores the owned bike and uses `SPEC_STATS` (cosmetics such as model/paint still apply).

### 10.2 Earning

Cash from finish position + knockdowns + clean-lap bonus. Upgrade prices rise per level. Bikes unlock by purchase.

**As built (`packages/shared/src/catalog/economy.ts`):** places 1–8 pay $1200, 800, 600, 450, 350, 250, 150, 100 to finishers. Each knockdown pays $50, and each lap without a fall pays $100. `racePayout` computes this for the results screen; the API will compute the same from the same function.

### 10.3 Trust model (single-player)

Single-player races run in the browser, so results cannot be fully trusted. Mitigations until server-authoritative multiplayer exists:

- API recomputes payout from a minimal result (`trackId, position, knockdowns, raceTimeMs, seed`), never accepts a cash amount from the client.
- Sanity limits: min plausible race time per track, max knockdowns, payout cap per race, rate limit per account.
- Optional later: submit input log + seed and re-simulate server-side (the deterministic sim makes this possible).

## 11. Backend API

Fastify, JSON, cookie session (Better Auth).

| Method | Route | Purpose |
|---|---|---|
| * | `/auth/*` | Sign up / in / out (Better Auth) |
| GET | `/me` | Profile, cash, selected bike, settings |
| GET | `/catalog` | Bikes, components, prices, weapons (versioned) |
| GET | `/garage` | Owned bikes + component levels |
| POST | `/garage/bikes/:bikeId/buy` | Buy bike (transactional) |
| POST | `/garage/bikes/:bikeId/upgrade` | `{ component }` → level+1, ≤ 3 |
| POST | `/garage/select` | Select active bike |
| POST | `/races` | Submit race result → payout |
| GET | `/races/recent` | History |

### Data model (PostgreSQL)

```
users(id, email, display_name, created_at)            -- managed by Better Auth tables
profiles(user_id PK/FK, cash, selected_bike_id, settings jsonb)
owned_bikes(id, user_id, bike_id, paint, created_at, UNIQUE(user_id, bike_id))
bike_components(owned_bike_id, component, level CHECK (level BETWEEN 0 AND 3), PK(owned_bike_id, component))
race_results(id, user_id, track_id, position, knockdowns, race_time_ms, payout, seed, created_at)
wallet_ledger(id, user_id, delta, reason, ref_id, created_at)   -- every cash change is a ledger row
```

Purchases/upgrades run in one transaction: check cash → insert ledger row → update cash/level.

## 12. Future Multiplayer (designed for, not built in v1)

- Node **game server** (Colyseus or plain `ws`) runs `packages/sim` with `rapier3d-deterministic` at 60 Hz; one room = one race of up to 8 (empty seats filled by bots).
- Clients send `InputCommand`s (tick-stamped); server broadcasts snapshots at 20–30 Hz.
- Client **predicts its own bike** and reconciles; other riders are interpolated ~100 ms behind.
- Weapon hits resolved server-side with lag compensation (rewind rider positions to the attacker's view tick).
- Sim uses `SPEC_STATS` for all bikes. Race results are authoritative → payout trusted.
- Matchmaking via API (`POST /matchmaking`) → room assignment.

What v1 must already respect so this works later: sim has no DOM/Three.js imports; all randomness from a seeded RNG; inputs are the only way to drive riders; fixed timestep.

## 13. Track Lineup (mixed global, realistic)

| # | Track | Inspiration | Signature hazards |
|---|---|---|---|
| 1 | Old Quarter Run | Vietnamese town (shophouses, street vendors) | dense scooter traffic, vendor carts, speed bumps, dogs |
| 2 | Village Highway | North Indian village road | cows, tuk-tuks, trucks, potholes |
| 3 | Maple Suburbs | US suburb | joggers, SUVs, mailboxes, speed humps, sprinklers |
| 4 | Hilltop Old Town | Mediterranean hill town | cobblestone (low grip), narrow alleys, café tables, Vespas |
| 5 | (later) Market Loop | Latin American pueblo | market stalls, buses, chickens |

v1 ships track 1; others follow once the pipeline is proven.

## 14. Open Questions

1. ~~Weapon acquisition~~ — decided: loadout chosen before the race, plus steal-on-knockdown (§6.1).
2. Can bots/players be knocked off for good (DNF)? (For now a knocked-off rider always gets back on.)
3. Mobile/touch and gamepad support — when?
4. Monetization (none / cosmetics only)?

## 15. Security & Privacy

- Server never trusts client cash/stat values; all prices/stats from server catalog.
- Rate limits on `/races` and auth routes; CSRF protection on cookie sessions.
- Secrets only in environment variables; `.env` never committed.
- Store minimal personal data (email, display name).
