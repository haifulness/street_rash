import {
  computeStats,
  getBike,
  getWeapon,
  RACER_WEAPON_IDS,
  WEAPONS,
  type WeaponId,
  NEUTRAL_INPUT,
  RIDERS_PER_RACE,
  type InputCommand,
} from '@street-rash/shared';
import { Bots, FixedStepLoop, RACE_PHASE, RIDER_STATE, Sim } from '@street-rash/sim';
import { Vector3 } from 'three';
import { createTuningPanel } from './dev/tuning-panel';
import { Keyboard } from './input/keyboard';
import { mergeInputs, TouchControls, touchEnvironment, wantsTouch } from './input/touch';
import { AgentView } from './render/agent-view';
import { AssetLibrary } from './render/assets';
import { BikeView } from './render/bike-view';
import { crewOf } from './render/crews';
import { ChaseCamera } from './render/chase-camera';
import { createMapView } from './render/map-view';
import { createView } from './render/scene';
import { SignalsView } from './render/signals-view';
import { setupTrackLighting } from './render/track-lighting';
import { TrackView } from './render/track-view';
import { pickWeapon } from './ui/garage';
import { Hud } from './ui/hud';
import { ordinal, RaceHud } from './ui/race-hud';
import { Minimap, type MapDot } from './ui/minimap';
import { RouteGuide } from './ui/route-guide';
import { ResultsScreen } from './ui/results';
import { HitFx } from './render/hit-fx';
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js';

const PLAYER = 0;
const DEFAULT_PLAYER_BIKE = 'pulse-200';
/** The opponents' bikes, in grid order. */
const OPPONENT_BIKES = [
  'sparrow-110',
  'piazza-150',
  'thumper-350',
  'boulevard-500',
  'dirtstreet-690',
  'striker-900',
  'apex-1000',
];
const OPPONENT_COLORS = [0x3b82f6, 0x10b981, 0xa855f7, 0xeab308, 0xef4444, 0x14b8a6, 0xf472b6];
const PLAYER_COLOR = 0xff5a1f;
/** Rider clothing styles (riders/rider_<style>.glb), handed out to racers in turn from the player. */
const RIDER_STYLES = ['leather', 'vest', 'tracksuit', 'shirtless', 'veston', 'tee'] as const;
/** Police patrols: how many bikes, which model and its paint. */
const POLICE_BIKES = 2;
const POLICE_BIKE = 'striker-900';
const POLICE_COLOR = 0xf4f4f2;
const SUN_OFFSET = new Vector3(30, 60, 20);
/** The chase camera keeps this far off walls, metres. */
/** How long a blow freezes the riders' animation, plus 1 ms per point of damage. */
const HIT_STOP_SEC = 0.06;
const CAMERA_WALL_RADIUS = 0.35;
const DEFAULT_TRACK = 'vn-old-quarter';
const DEFAULT_PLAYER_WEAPON: WeaponId = 'bottle';
/** `?map=proving` keeps the flat proving ground for handling work. */
const PROVING = 'proving';
/** A roof (tunnel ceiling, bridge deck) this close overhead darkens the view and lights the lamps, metres. */
const ROOF_REACH = 12;
/** Each bike checks for a roof every this many frames. */
const ROOF_CHECK_EVERY = 4;

async function main(): Promise<void> {
  const canvas = document.querySelector<HTMLCanvasElement>('#game');
  const debug = document.querySelector<HTMLDivElement>('#debug');
  const hudRoot = document.querySelector<HTMLDivElement>('#hud');
  if (!canvas || !debug || !hudRoot) throw new Error('Missing #game, #debug or #hud element');

  const params = new URLSearchParams(location.search);
  const requested = params.get('bike') ?? DEFAULT_PLAYER_BIKE;
  const mapId = params.get('map') ?? DEFAULT_TRACK;
  // The garage picks the player's weapon, shown while the race loads behind it. `?weapon=` and dev
  // autopilot skip it.
  const weaponParam = params.get('weapon');
  // On-screen controls on phones (or with `?touch`), alongside the keyboard. Set before the garage so
  // it shows touch labels too.
  const useTouch = wantsTouch(params, touchEnvironment());
  if (useTouch) document.documentElement.classList.add('touch-mode');
  const garage =
    weaponParam !== null || (import.meta.env.DEV && params.has('autopilot'))
      ? Promise.resolve(getWeapon(weaponParam ?? DEFAULT_PLAYER_WEAPON).id)
      : pickWeapon(document.body, DEFAULT_PLAYER_WEAPON);
  const playerModel = getBike(requested);
  const bikeIds = [playerModel.id, ...OPPONENT_BIKES].slice(0, RIDERS_PER_RACE);

  const seed = Number(params.get('seed')) || crypto.getRandomValues(new Uint32Array(1))[0]!;
  const view = await createView(canvas);
  // Blender models where built (pnpm assets:build); other bikes keep their placeholder.
  const assets = await AssetLibrary.create(view.renderer);

  // The street circuit when it is built, else the proving ground.
  let track: TrackView | undefined;
  if (mapId !== PROVING) {
    try {
      track = await TrackView.load(mapId, assets);
    } catch (err) {
      console.warn(`track ${mapId} unavailable, using the proving ground`, err);
    }
  }
  const playerWeapon = await garage;
  // Opponents get a weapon picked from the seed.
  const weapons = bikeIds.map((_, i) =>
    i === PLAYER ? playerWeapon : RACER_WEAPON_IDS[(seed >>> (i * 3)) % RACER_WEAPON_IDS.length]!,
  );
  const sim = await Sim.create({
    seed,
    bikes: bikeIds.map((id) => computeStats(id)),
    weapons,
    ...(track
      ? {
          track: raceTrack(track.track, params),
          police: { count: POLICE_BIKES, bike: computeStats(POLICE_BIKE) },
        }
      : {}),
  });
  let render = () => view.renderer.render(view.scene, view.camera);
  let adaptExposure = (_roofed: boolean, _dt: number): void => {};
  if (track) {
    view.scene.add(track.root);
    const lighting = await setupTrackLighting(
      view.renderer,
      view.scene,
      view.camera,
      track.track,
      track.folder,
    );
    render = lighting.render;
    adaptExposure = lighting.adapt;
  } else {
    view.scene.add(createMapView(sim.map));
  }
  const agents = await AgentView.create(assets, sim.agentKinds);
  view.scene.add(agents.root);
  // Handles for inspecting the running game from the devtools console.
  if (import.meta.env.DEV) Object.assign(window, { game: { view, sim, track, agents } });
  const reference =
    import.meta.env.DEV && params.has('reference') ? track?.track.render.reference : undefined;
  // Bots ride every opponent. A stand-in bot rides for the player with `?autopilot` (dev, for
  // watching a whole race) and after the player finishes.
  const riders = Array.from({ length: sim.racerCount }, (_, i) => i);
  const opponents = track
    ? new Bots(sim, track.track, {
        riders: riders.filter((i) => i !== PLAYER),
        player: PLAYER,
        seed,
      })
    : undefined;
  const standIn = track
    ? new Bots(sim, track.track, { riders: [PLAYER], player: PLAYER, seed: seed ^ 0x9e37 })
    : undefined;
  const autopilot = import.meta.env.DEV && params.has('autopilot');
  if (import.meta.env.DEV) Object.assign(window, { bots: { opponents, standIn } });
  // One model per clothing style; each racer gets a style and a palette, cops the police model.
  const riderStyles = await Promise.all(RIDER_STYLES.map((s) => assets.tryLoad(`riders/rider_${s}.glb`)));
  const policeRider = await assets.tryLoad('riders/rider_police.glb');
  const weaponModels = new Map<string, GLTF>();
  await Promise.all(
    Object.values(WEAPONS).map(async (w) => {
      const gltf = w.model ? await assets.tryLoad(w.model) : undefined;
      if (gltf) weaponModels.set(w.id, gltf);
    }),
  );
  // Racers, then the police bikes the sim added after them.
  const allBikeIds = [
    ...bikeIds,
    ...Array.from({ length: sim.riderCount - bikeIds.length }, () => POLICE_BIKE),
  ];
  const bikeModels = await Promise.all(allBikeIds.map((id) => assets.tryLoad(`bikes/${id}.glb`)));
  const bikes = allBikeIds.map((id, i) => {
    const police = sim.isPolice(i);
    const bike = new BikeView(
      i,
      sim.stats(i),
      getBike(id),
      police ? POLICE_COLOR : i === PLAYER ? PLAYER_COLOR : OPPONENT_COLORS[i - 1]!,
      {
        bike: bikeModels[i],
        rider: police ? policeRider : riderStyles[i % RIDER_STYLES.length],
        outfit: police ? 0 : i,
        crew: police ? undefined : crewOf(i),
        weapons: weaponModels,
        police,
        spotlight: i === PLAYER,
      },
    );
    view.scene.add(...bike.objects);
    return bike;
  });

  if (reference) bikes.forEach((b) => b.objects.forEach((o) => (o.visible = false)));

  const keyboard = new Keyboard();
  const touch = useTouch ? new TouchControls() : undefined;
  const loop = new FixedStepLoop();
  const chase = new ChaseCamera(view.camera, (from, dir, max) =>
    sim.clearDistance(from, dir, max, CAMERA_WALL_RADIUS),
  );
  const hud = new Hud(hudRoot);
  if (touch) hud.useTouchLabels();
  const raceHud = sim.race ? new RaceHud(hudRoot) : undefined;
  const guide = track ? new RouteGuide(track.track) : undefined;
  const minimap = track ? new Minimap(hudRoot, track.track) : undefined;
  const signalsView = track ? new SignalsView(track.track, (m) => track.propModel(m)) : undefined;
  if (signalsView) view.scene.add(signalsView.root);
  if (import.meta.env.DEV) Object.assign(window, { guidance: { guide, minimap, signalsView, bikes } });
  const mapDots: MapDot[] = [];
  /** Frames since the bikes' headlights last checked for a roof overhead. */
  let roofCheck = 0;
  const lampAt = new Vector3();
  const results = new ResultsScreen(document.body, () => {
    // A fresh race on a new seed, keeping the other options.
    params.delete('seed');
    location.search = params.toString();
  });
  const riderName = (id: number): string =>
    id === PLAYER
      ? 'You'
      : sim.isPolice(id)
        ? 'Police'
        : (opponents?.personality(id)?.name ?? `Rider ${id + 1}`);
  /** Police bikes hunting the player. */
  const huntedBy = new Set<number>();
  const fx = new HitFx();
  const camForward = new Vector3();
  /** Seconds of hit-stop left. */
  let hitStop = 0;
  view.scene.add(fx.root);
  const fxAt = new Vector3();
  // The tuning panel would cover the top of a phone screen; `?tuning` brings it back.
  if (import.meta.env.DEV && (!useTouch || params.has('tuning'))) createTuningPanel(sim, PLAYER, playerModel.id);

  const inputs: InputCommand[] = Array.from({ length: sim.riderCount }, () => NEUTRAL_INPUT);
  let prev = sim.snapshot();
  let curr = sim.snapshot();

  let paused = false;
  const togglePause = (): void => {
    paused = !paused;
    touch?.setPaused(paused);
  };
  keyboard.setPauseHandler(togglePause);
  touch?.setPauseHandler(togglePause);

  let lastTime = performance.now();
  let fpsFrames = 0;
  let fpsSince = lastTime;

  await view.renderer.setAnimationLoop((now) => {
    const frameSeconds = Math.min(0.25, (now - lastTime) / 1000);
    lastTime = now;

    let alpha = 1;
    if (!paused) {
      alpha = loop.advance(frameSeconds, () => {
        opponents?.drive(inputs);
        const done = sim.race?.racer(PLAYER).finishTick != null;
        const botDriven = standIn !== undefined && (autopilot || done);
        // After a fall the player walks back to the bike themselves; a stand-in bot walks on its own.
        sim.setWalkControl(PLAYER, !botDriven);
        if (botDriven) standIn.drive(inputs);
        else inputs[PLAYER] = touch ? mergeInputs(keyboard.sample(), touch.sample()) : keyboard.sample();
        sim.step(inputs);
        [prev, curr] = [curr, sim.snapshot(prev)];
      });
    }
    for (const e of sim.drainEvents()) {
      if (e.type === 'remount' && e.riderId === PLAYER) chase.snap();
      if (e.type === 'propKnocked') track?.knock(e.x, e.z);
      if (e.type === 'riderTrampled' && e.riderId === PLAYER) hud.flash('RAN THEM DOWN');
      if (e.type === 'reset' && e.riderId === PLAYER) {
        chase.snap();
        hud.flash(e.reason === 'wrongWay' ? 'TURNED ROUND' : 'PUT BACK ON THE ROAD');
      }
      if (e.type === 'lap' && e.riderId === PLAYER && sim.race && e.lap < sim.race.laps)
        hud.flash(e.lap + 1 === sim.race.laps ? 'FINAL LAP' : `LAP ${e.lap + 1}`);
      if (e.type === 'finish' && e.riderId === PLAYER) hud.flash(`FINISHED ${ordinal(e.position)}`);
      if (e.type === 'hit') {
        fx.hit(fxAt.set(...e.position), e.damage);
        // The victim rocks away from the blow (the way the sim shoves them); the striker leans into it.
        // side 1 swings to the striker's right, so a positive roll leans that way.
        bikes[e.targetId]?.knock(e.side * (1.2 + e.damage * 0.03));
        bikes[e.riderId]?.knock(e.side * 0.5);
        if (e.targetId === PLAYER) fx.shake(0.07 + e.damage * 0.003);
        else if (e.riderId === PLAYER) fx.shake(0.05 + e.damage * 0.0015);
        // A blow the player is part of freezes the animation for a moment, so it lands with weight.
        if (e.riderId === PLAYER || e.targetId === PLAYER) hitStop = HIT_STOP_SEC + e.damage * 0.001;
        if (e.riderId === PLAYER || e.targetId === PLAYER)
          hud.flash(e.riderId === PLAYER ? `HIT −${e.damage}` : `OUCH −${e.damage}`);
      }
      if ((e.type === 'policeArrived' || e.type === 'policeTarget') && e.targetId === PLAYER) {
        huntedBy.add(e.riderId);
        hud.flash('POLICE!');
      } else if (e.type === 'policeTarget') huntedBy.delete(e.riderId);
      if (e.type === 'policeLeaving' && huntedBy.delete(e.riderId)) hud.flash('THE POLICE BACKED OFF');
      if (e.type === 'weaponSwap' && e.riderId === PLAYER)
        hud.flash(`TOOK THE ${getWeapon(e.weapon).name.toUpperCase()}`);
      if (e.type === 'weaponSwap' && e.targetId === PLAYER)
        hud.flash(`LOST YOUR ${getWeapon(e.weapon).name.toUpperCase()}`);
    }

    // During hit-stop the riders' animation all but stops while the world goes on.
    const animSeconds = paused ? 0 : hitStop > 0 ? frameSeconds * 0.05 : frameSeconds;
    hitStop = Math.max(0, hitStop - frameSeconds);
    for (const bike of bikes) {
      bike.update(prev, curr, alpha);
      bike.tick(animSeconds, view.camera);
    }
    const status = sim.riderStatus(PLAYER);
    // While walking back to the bike, the camera follows the rider on foot so they can dodge traffic.
    const onFoot = status.riderState === RIDER_STATE.WALKING ? bikes[PLAYER]!.rider?.root : undefined;
    // Off the bike, an arrow points to it from the camera's point of view (until it is in reach).
    if (onFoot && !status.canLift) {
      const bike = bikes[PLAYER]!.root.position;
      const dx = bike.x - onFoot.position.x;
      const dz = bike.z - onFoot.position.z;
      view.camera.getWorldDirection(camForward);
      // Clockwise angle from the camera's forward to the bike, seen from above (+Y up, so right is -cross).
      const bearing = Math.atan2(camForward.x * dz - camForward.z * dx, camForward.x * dx + camForward.z * dz);
      hud.pointToBike(bearing, Math.hypot(dx, dz));
    } else hud.pointToBike(null);
    const player = onFoot ?? bikes[PLAYER]!.root;
    touch?.setMode(status.crashed ? 'walking' : 'riding', status.canLift);
    chase.update(
      player,
      status.forwardSpeed,
      status.nitro.phase === 'active',
      paused ? 0 : frameSeconds,
    );
    if (reference) {
      // Dev: the Cycles reference camera, to compare with assets/renders/<track>_cycles_graded.png.
      view.camera.position.set(...reference.position);
      view.camera.lookAt(view.camera.position.clone().add(new Vector3(...reference.forward)));
      if (view.camera.fov !== reference.fovY) {
        view.camera.fov = reference.fovY;
        view.camera.updateProjectionMatrix();
      }
    }
    if (track) {
      track.update(view.camera.position);
      adaptExposure(track.roofAbove(view.camera.position, ROOF_REACH) < ROOF_REACH, frameSeconds);
      // Headlights on under a roof; a few bikes are checked each frame.
      for (let i = roofCheck % ROOF_CHECK_EVERY; i < bikes.length; i += ROOF_CHECK_EVERY) {
        const b = bikes[i]!;
        lampAt.copy(b.root.position).setY(b.root.position.y + 1);
        b.setHeadlight(b.root.visible && track.roofAbove(lampAt, ROOF_REACH) < ROOF_REACH);
      }
      roofCheck++;
    } else {
      view.sun.position.copy(player.position).add(SUN_OFFSET);
      view.sun.target.position.copy(player.position);
    }
    agents.update(curr, view.camera.position.x, view.camera.position.z, paused ? 0 : frameSeconds);
    fx.update(paused ? 0 : frameSeconds, view.camera);
    signalsView?.update(curr);
    const bikeAt = bikes[PLAYER]!.root.position;
    const guidance = guide?.update(bikeAt.x, bikeAt.y, bikeAt.z, status.forwardSpeed, paused ? 0 : frameSeconds);
    hud.update(status, guidance);
    if (minimap) {
      view.camera.getWorldDirection(camForward);
      mapDots.length = 0;
      bikes.forEach((b, i) => {
        if (i !== PLAYER && b.root.visible)
          mapDots.push({ x: b.root.position.x, z: b.root.position.z, police: sim.isPolice(i) });
      });
      minimap.update(player.position.x, player.position.z, Math.atan2(-camForward.x, -camForward.z), mapDots, frameSeconds);
    }
    if (sim.race) {
      raceHud?.update(sim.race, PLAYER, sim.racerCount);
      if (sim.race.phase === RACE_PHASE.OVER)
        results.show(sim.race.results(), PLAYER, riderName, (id) => (sim.isPolice(id) ? undefined : crewOf(id)));
      touch?.setVisible(!results.visible);
    }

    render();

    fpsFrames++;
    if (now - fpsSince >= 500) {
      const fps = (fpsFrames * 1000) / (now - fpsSince);
      fpsFrames = 0;
      fpsSince = now;
      debug.textContent = [
        `${view.backend} · ${fps.toFixed(0)} fps · tick ${sim.tick}${paused ? ' · PAUSED' : ''}`,
        `${playerModel.name} · seed ${seed}` +
          (track
            ? ` · ${track.track.name} · ${track.loadedChunks}/${track.track.render.chunks.length} chunks`
            : ''),
        touch
          ? 'Left pad steer · GAS/BRAKE · SWING · NITRO · ❚❚ pause'
          : `W/S throttle/brake · A/D steer · Space swing · Enter nitro · Esc pause`,
      ].join('\n');
    }
  });
}

/** The track as raced: dev builds take `?laps=N` for a shorter or longer race. */
function raceTrack(track: TrackView['track'], params: URLSearchParams): TrackView['track'] {
  const laps = Number(params.get('laps'));
  return import.meta.env.DEV && Number.isInteger(laps) && laps > 0 ? { ...track, laps } : track;
}

main().catch((err: unknown) => {
  console.error(err);
  const debug = document.querySelector('#debug');
  if (debug)
    debug.textContent = `Failed to start: ${err instanceof Error ? err.message : String(err)}`;
});
