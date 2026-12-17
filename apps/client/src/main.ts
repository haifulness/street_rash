import { NEUTRAL_INPUT, RIDERS_PER_RACE, type InputCommand } from '@street-rash/shared';
import { FixedStepLoop, Sim } from '@street-rash/sim';
import { Vector3 } from 'three';
import { Keyboard } from './input/keyboard';
import { applyInterpolated } from './render/interpolate';
import { createView } from './render/scene';

const PLAYER = 0;
const CAMERA_OFFSET = new Vector3(0, 4, 9);
const SUN_OFFSET = new Vector3(30, 60, 20);

async function main(): Promise<void> {
  const canvas = document.querySelector<HTMLCanvasElement>('#game');
  const debug = document.querySelector<HTMLDivElement>('#debug');
  if (!canvas || !debug) throw new Error('Missing #game canvas or #debug element');

  const seed = crypto.getRandomValues(new Uint32Array(1))[0]!;
  const sim = await Sim.create({ seed, riderCount: RIDERS_PER_RACE });
  const view = await createView(canvas, sim.riderCount);
  const keyboard = new Keyboard();
  const loop = new FixedStepLoop();

  // Opponents have no driver yet and stay neutral.
  const inputs: InputCommand[] = Array.from({ length: sim.riderCount }, () => NEUTRAL_INPUT);
  let prev = sim.snapshot();
  let curr = sim.snapshot();

  let paused = false;
  keyboard.setPauseHandler(() => {
    paused = !paused;
  });

  let lastTime = performance.now();
  let fps = 0;
  let fpsFrames = 0;
  let fpsSince = lastTime;
  const lookTarget = new Vector3();
  const offset = new Vector3();

  await view.renderer.setAnimationLoop((now) => {
    const frameSeconds = (now - lastTime) / 1000;
    lastTime = now;

    let alpha = 1;
    if (!paused) {
      alpha = loop.advance(frameSeconds, () => {
        inputs[PLAYER] = keyboard.sample();
        sim.step(inputs);
        [prev, curr] = [curr, sim.snapshot(prev)];
      });
    }
    applyInterpolated(prev, curr, alpha, view.riders);
    sim.drainEvents();

    const player = view.riders[PLAYER]!;
    offset.copy(CAMERA_OFFSET).applyQuaternion(player.quaternion);
    view.camera.position.copy(player.position).add(offset);
    lookTarget.copy(player.position).setY(player.position.y + 1);
    view.camera.lookAt(lookTarget);
    view.sun.position.copy(player.position).add(SUN_OFFSET);
    view.sun.target.position.copy(player.position);

    view.renderer.render(view.scene, view.camera);

    fpsFrames++;
    if (now - fpsSince >= 500) {
      fps = (fpsFrames * 1000) / (now - fpsSince);
      fpsFrames = 0;
      fpsSince = now;
      const input = inputs[PLAYER]!;
      debug.textContent = [
        `${view.backend} · ${fps.toFixed(0)} fps · tick ${sim.tick}${paused ? ' · PAUSED' : ''}`,
        `seed ${seed}`,
        `W/S throttle/brake · A/D steer · Space swing · Enter nitro · Esc pause`,
        `input t=${input.throttle} b=${input.brake} s=${input.steer} swing=${input.swing} nitro=${input.nitro}`,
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
