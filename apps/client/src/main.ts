import {
  computeStats,
  getBike,
  NEUTRAL_INPUT,
  RIDERS_PER_RACE,
  type InputCommand,
} from '@street-rash/shared';
import { FixedStepLoop, Sim } from '@street-rash/sim';
import { Vector3 } from 'three';
import { Autopilot } from './dev/autopilot';
import { createTuningPanel } from './dev/tuning-panel';
import { Keyboard } from './input/keyboard';
import { AgentView } from './render/agent-view';
import { AssetLibrary } from './render/assets';
import { BikeView } from './render/bike-view';
import { ChaseCamera } from './render/chase-camera';
import { createMapView } from './render/map-view';
import { createView } from './render/scene';
import { setupTrackLighting } from './render/track-lighting';
import { TrackView } from './render/track-view';
import { Hud } from './ui/hud';

const PLAYER = 0;
const DEFAULT_PLAYER_BIKE = 'pulse-200';
/** Parked opponents until bots can ride: one of each of these, in grid order. */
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
const SUN_OFFSET = new Vector3(30, 60, 20);
const DEFAULT_TRACK = 'vn-old-quarter';
/** `?map=proving` keeps the flat proving ground for handling work. */
const PROVING = 'proving';

async function main(): Promise<void> {
  const canvas = document.querySelector<HTMLCanvasElement>('#game');
  const debug = document.querySelector<HTMLDivElement>('#debug');
  const hudRoot = document.querySelector<HTMLDivElement>('#hud');
  if (!canvas || !debug || !hudRoot) throw new Error('Missing #game, #debug or #hud element');

  const params = new URLSearchParams(location.search);
  const requested = params.get('bike') ?? DEFAULT_PLAYER_BIKE;
  const mapId = params.get('map') ?? DEFAULT_TRACK;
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
  const sim = await Sim.create({
    seed,
    bikes: bikeIds.map((id) => computeStats(id)),
    ...(track ? { track: track.track } : {}),
  });
  let render = () => view.renderer.render(view.scene, view.camera);
  if (track) {
    view.scene.add(track.root);
    const lighting = await setupTrackLighting(view.renderer, view.scene, view.camera, track.track, track.folder);
    render = lighting.render;
  } else {
    view.scene.add(createMapView(sim.map));
  }
  const agents = await AgentView.create(assets, sim.agentKinds);
  view.scene.add(agents.root);
  // Handles for inspecting the running game from the devtools console.
  if (import.meta.env.DEV) Object.assign(window, { game: { view, sim, track, agents } });
  const reference = import.meta.env.DEV && params.has('reference') ? track?.track.render.reference : undefined;
  const autopilot = import.meta.env.DEV && track && params.has('autopilot') ? new Autopilot(track.track) : undefined;
  const rider = await assets.tryLoad('riders/rider.glb');
  const bikeModels = await Promise.all(bikeIds.map((id) => assets.tryLoad(`bikes/${id}.glb`)));
  const bikes = bikeIds.map((id, i) => {
    const bike = new BikeView(
      i,
      sim.stats(i),
      getBike(id),
      i === PLAYER ? PLAYER_COLOR : OPPONENT_COLORS[i - 1]!,
      { bike: bikeModels[i], rider, outfit: i },
    );
    view.scene.add(...bike.objects);
    return bike;
  });

  if (reference) bikes.forEach((b) => b.objects.forEach((o) => (o.visible = false)));

  const keyboard = new Keyboard();
  const loop = new FixedStepLoop();
  const chase = new ChaseCamera(view.camera);
  const hud = new Hud(hudRoot);
  if (import.meta.env.DEV) createTuningPanel(sim, PLAYER, playerModel.id);

  // Opponents have no driver yet and stay parked.
  const inputs: InputCommand[] = Array.from({ length: sim.riderCount }, () => NEUTRAL_INPUT);
  let prev = sim.snapshot();
  let curr = sim.snapshot();

  let paused = false;
  keyboard.setPauseHandler(() => {
    paused = !paused;
  });

  let lastTime = performance.now();
  let fpsFrames = 0;
  let fpsSince = lastTime;

  await view.renderer.setAnimationLoop((now) => {
    const frameSeconds = Math.min(0.25, (now - lastTime) / 1000);
    lastTime = now;

    let alpha = 1;
    if (!paused) {
      alpha = loop.advance(frameSeconds, () => {
        inputs[PLAYER] = autopilot ? autopilot.drive(curr, PLAYER) : keyboard.sample();
        sim.step(inputs);
        [prev, curr] = [curr, sim.snapshot(prev)];
      });
    }
    for (const e of sim.drainEvents()) {
      if (e.type === 'remount' && e.riderId === PLAYER) chase.snap();
    }

    for (const bike of bikes) {
      bike.update(prev, curr, alpha);
      bike.tick(paused ? 0 : frameSeconds, view.camera);
    }
    const status = sim.riderStatus(PLAYER);
    const player = bikes[PLAYER]!.root;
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
    } else {
      view.sun.position.copy(player.position).add(SUN_OFFSET);
      view.sun.target.position.copy(player.position);
    }
    agents.update(curr, view.camera.position.x, view.camera.position.z, paused ? 0 : frameSeconds);
    hud.update(status);

    render();

    fpsFrames++;
    if (now - fpsSince >= 500) {
      const fps = (fpsFrames * 1000) / (now - fpsSince);
      fpsFrames = 0;
      fpsSince = now;
      debug.textContent = [
        `${view.backend} · ${fps.toFixed(0)} fps · tick ${sim.tick}${paused ? ' · PAUSED' : ''}`,
        `${playerModel.name} · seed ${seed}` +
          (track ? ` · ${track.track.name} · ${track.loadedChunks}/${track.track.render.chunks.length} chunks` : ''),
        `W/S throttle/brake · A/D steer · Enter nitro · Esc pause`,
      ].join('\n');
    }
  });
}

main().catch((err: unknown) => {
  console.error(err);
  const debug = document.querySelector('#debug');
  if (debug)
    debug.textContent = `Failed to start: ${err instanceof Error ? err.message : String(err)}`;
});
