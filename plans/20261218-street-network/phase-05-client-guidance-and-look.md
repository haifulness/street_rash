# Phase 05 — Client: route guidance, minimap, live traffic lights, tunnel look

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
