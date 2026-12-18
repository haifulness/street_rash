# Phase 05 — Client: route guidance, minimap, live traffic lights, tunnel look

## As built

- **Minimap:** built. The game spec lists a minimap in the HUD, so the open plan question is settled that way.
- **Live traffic lights** (`render/signals-view.ts`):
  - Each traffic-light prop is matched to the nearest signalled junction. Its group comes from the road it faces: the sim's rule, via `RouteNetwork.locate`, 6 m out along the lens direction.
  - `TrackView` draws the props without their lamps and countdown (`LIVE_SIGNAL_PART`). `SignalsView` redraws the lamps as instanced meshes with a per-instance colour (one lit lamp per head) and replaces the baked "27" with a canvas screen.
  - The countdown comes from the new `Signals.remaining` (seconds until the colour changes), in the lit lamp's colour.
- **Route guidance** (`ui/route-guide.ts`):
  - `RouteGuide` keeps its own `RouteNetwork` position for the player and lists the forks off the route, with the side each turns off to.
  - On the route, a fork is announced once, for 2 s, when it is 2.5 s ahead (25–110 m): "ALLEY ←", "ACROSS THE SQUARE ←" or "SHORTCUT →".
  - Riding faster than 3 m/s down a side street for 1 s shows "WRONG WAY · BACK TO THE ROUTE". The sim's wrong-way rule doesn't cover side streets.
  - Painted fork arrows (`fork_arrow` in `generators/track.py`) sit on the route 40 m and 22 m before each fork, in the two race-direction lanes: a straight arrow with an arm angled toward the branch.
- **Minimap** (`ui/minimap.ts`): a 184 px round canvas, bottom left. It shows 240 m around the player, turned with the camera heading. It draws the route, branches and side streets as pre-built `Path2D`s, with racers as white dots and police as red and blue blinking dots.
- **Tunnel look:**
  - `TrackView.roofAbove` casts a ray up against the loaded chunks' tunnel-ceiling and retaining-wall meshes (only a few triangles).
  - With a roof within 12 m of the camera, exposure eases up to +1.1 stops (`ExposureAdapter`). It adapts at 1.2/s in the dark and 2.6/s back to daylight, so exits glare only briefly.
  - Each bike checks for a roof every 4 frames and fades on a headlight (`render/headlight.ts`). The headlight is an additive beam cone at the model's `socket_headlight`. The player's bike also has a real spot light, always in the scene at intensity 0 when off, so switching it never rebuilds shaders.
  - No separate sun-shadow exclusion is needed: the tunnel lid and ceiling cast CSM shadows, so no sun gets in.
  - Echoing sound waits for audio.
- **Camera in alleys:** the narrow-lane boom also lifts the camera 0.45 m, for a steeper look down the lane.

## Checks

- **Client unit tests:**
  - lamp per colour, countdown text, and each light's junction and group;
  - fork side and the hint shown once for 2 s, plus the off-route notice;
  - minimap projection;
  - the alley camera rise.
- **Sim:** `Signals.remaining` counts down to each colour change.
- **Browser:**
  - the light facing the player shows green with a green countdown in step with the sim's state;
  - "ALLEY ←" shows for 1.9 s before the alley, matching the minimap's branch;
  - the tunnel's roofed stretch is detected along its whole length, headlights come on, and exposure rises only a little on a 2 s pass at 80 km/h;
  - 40–55 fps in the pane, as before.

## Context

- `apps/client/src/ui/hud.ts` (notices, bike arrow), `render/track-view.ts` (chunks, props), `render/chase-camera.ts`, `render/track-lighting.ts` (exposure, LUT).
- The traffic-light props have a fixed red lens today.

## Requirements

- **Route guidance at forks:**
  - Signs in the world (phase 03) show which way each branch goes.
  - Painted chevrons and arrows on the road surface show the direction of the race.
  - A HUD hint appears for 2 s before a fork ("SHORTCUT ←").
  - A "WRONG WAY" notice appears if you go down a side street.
- **Minimap** (if chosen in the plan's decisions): a corner map drawn from the route, branches and side streets in `track.json`, with dots for racers and police and the player's heading; it rotates with the player.
- **Live traffic lights:** the client reads each junction's signal state from the snapshot and lights the red, amber or green lens, plus the countdown digits. That means the light props need three lens materials per instance: per-instance colour or emissive attribute, not separate models.
- **Tunnel look:** exposure eases on entry and exit; headlights on for every bike in the tunnel (cheap spot or emissive cone); sounds echo (later, with audio).
- **Camera in alleys:** a shorter boom limit and a slightly higher pitch when both sides are within 2 m.

## Files

- Modify: `ui/hud.ts`, `ui/hud.css`, `render/track-view.ts` (signal lenses), `render/track-lighting.ts` (exposure zones), `render/chase-camera.ts`, `main.ts`.
- Create: `ui/minimap.ts` (if chosen), `render/signals-view.ts`.

## Steps

1. Signal lenses driven by the snapshot.
2. The fork hint and the wrong-way notice on side streets (from the projector's path kind).
3. The minimap, if chosen.
4. Tunnel exposure and headlights.
5. Alley camera tuning.

## Tests

- **Client unit tests:** signal state to lens mapping; minimap projection.
- **Browser:**
  - Lights change in step with traffic stopping.
  - A tunnel pass looks right, with no blown-out exits.
  - The camera stays usable in the narrowest alley.
