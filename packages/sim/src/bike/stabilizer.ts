import RAPIER from '@dimforge/rapier3d-compat';
import { add, cross, dot, scale, smoothing, WORLD_UP, type V3 } from '../vec';

const ROLL_GAIN_GROUND = 10; // rad/s of correction per rad of roll error
const ROLL_RESPONSE_GROUND = 20;
const AIR_GAIN = 2.5;
const AIR_RESPONSE = 4;

/**
 * Keep a riding bike upright. On the ground only roll is corrected (towards the surface normal);
 * pitch is left to the two springs so bumps and slopes tilt the bike naturally. In the air both
 * roll and pitch ease back towards level so landings are survivable.
 * Visual lean is handled by the renderer, not by tilting the physics body.
 */
export function stabilize(
  body: RAPIER.RigidBody,
  up: V3,
  forward: V3,
  right: V3,
  groundNormal: V3 | null,
  dt: number,
): void {
  const target = groundNormal ?? WORLD_UP;
  const error = cross(up, target); // axis × sin(angle) that rotates `up` onto `target`
  let w: V3 = body.angvel();

  const correct = (axis: V3, gain: number, response: number) => {
    const desired = gain * dot(error, axis);
    const current = dot(w, axis);
    w = add(w, scale(axis, (desired - current) * smoothing(response, dt)));
  };

  if (groundNormal) {
    correct(forward, ROLL_GAIN_GROUND, ROLL_RESPONSE_GROUND);
  } else {
    correct(forward, AIR_GAIN, AIR_RESPONSE);
    correct(right, AIR_GAIN, AIR_RESPONSE);
  }
  body.setAngvel(w, true);
}
