import {
  computeStats,
  getBike,
  NEUTRAL_INPUT,
  RIDERS_PER_RACE,
  type InputCommand,
} from '@street-rash/shared';
import { FixedStepLoop, Sim } from '@street-rash/sim';
import { Vector3 } from 'three';
import { createTuningPanel } from './dev/tuning-panel';
import { Keyboard } from './input/keyboard';
import { AssetLibrary } from './render/assets';
import { BikeView } from './render/bike-view';
import { ChaseCamera } from './render/chase-camera';
import { createMapView } from './render/map-view';
import { createView } from './render/scene';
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

async function main(): Promise<void> {
  const canvas = document.querySelector<HTMLCanvasElement>('#game');
  const debug = document.querySelector<HTMLDivElement>('#debug');
  const hudRoot = document.querySelector<HTMLDivElement>('#hud');
  if (!canvas || !debug || !hudRoot) throw new Error('Missing #game, #debug or #hud element');

  const requested = new URLSearchParams(location.search).get('bike') ?? DEFAULT_PLAYER_BIKE;
  const playerModel = getBike(requested);
  const bikeIds = [playerModel.id, ...OPPONENT_BIKES].slice(0, RIDERS_PER_RACE);

  const seed = crypto.getRandomValues(new Uint32Array(1))[0]!;
  const sim = await Sim.create({ seed, bikes: bikeIds.map((id) => computeStats(id)) });
  const view = await createView(canvas);
  view.scene.add(createMapView(sim.map));

  // Blender models where built (pnpm assets:build); other bikes keep their placeholder.
  const assets = await AssetLibrary.create(view.renderer);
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
    view.scene.add(bike.root);
    return bike;
  });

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
        inputs[PLAYER] = keyboard.sample();
        sim.step(inputs);
        [prev, curr] = [curr, sim.snapshot(prev)];
      });
    }
    for (const e of sim.drainEvents()) {
      if (e.type === 'respawn' && e.riderId === PLAYER) chase.snap();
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
    view.sun.position.copy(player.position).add(SUN_OFFSET);
    view.sun.target.position.copy(player.position);
    hud.update(status);

    view.renderer.render(view.scene, view.camera);

    fpsFrames++;
    if (now - fpsSince >= 500) {
      const fps = (fpsFrames * 1000) / (now - fpsSince);
      fpsFrames = 0;
      fpsSince = now;
      debug.textContent = [
        `${view.backend} · ${fps.toFixed(0)} fps · tick ${sim.tick}${paused ? ' · PAUSED' : ''}`,
        `${playerModel.name} · seed ${seed}`,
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
