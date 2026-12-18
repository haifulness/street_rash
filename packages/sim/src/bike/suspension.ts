import RAPIER from '@dimforge/rapier3d-compat';
import type { BikeStats } from '@street-rash/shared';
import { add, dot, rotate, scale, v3, type Quat, type V3 } from '../vec';

/** Height of the suspension mounts relative to the chassis centre. */
export const MOUNT_Y = -0.1;
/**
 * The sweep starts this far above the mount so the probe can see how far past full travel the wheel
 * is pushed; that overrun hits the bump stop. Without it a bottomed-out wheel transmits nothing.
 */
const SWEEP_HEADROOM = 0.1;
/** Bump stop stiffness as a multiple of the spring rate. */
const BUMP_STOP_FACTOR = 10;
/** Surfaces steeper than this (normal·up below it) are walls, not ground (≈ 55°). */
const MIN_GROUND_NORMAL_Y = 0.57;
const IDENTITY = { x: 0, y: 0, z: 0, w: 1 };

export interface Wheel {
  /** Local Z of the axle: negative = front. */
  readonly localZ: number;
  readonly radius: number;
  /**
   * Ball of the tyre's radius swept down from the mount. A ball rather than a thin cylinder:
   * cylinder sweeps against flat ground miss intermittently, and only the profile along the
   * direction of travel matters for bumps and kerbs.
   */
  readonly shape: RAPIER.Ball;
  grounded: boolean;
  /** 0..travel metres; 0 when fully extended or airborne. */
  compression: number;
  /** Raw compression last tick, including bump-stop overrun; drives the damper. */
  rawCompression: number;
  /** Surface normal under the wheel (world up when airborne). */
  normal: V3;
}

export function makeWheels(stats: BikeStats): [front: Wheel, rear: Wheel] {
  const half = stats.wheelbase / 2;
  const wheel = (localZ: number, radius: number): Wheel => ({
    localZ,
    radius,
    shape: new RAPIER.Ball(radius),
    grounded: false,
    compression: 0,
    rawCompression: 0,
    normal: v3(0, 1, 0),
  });
  return [wheel(-half, stats.wheelRadiusFront), wheel(half, stats.wheelRadiusRear)];
}

/** Spring rate (N/m) and damping (N·s/m) per wheel, each wheel carrying half the mass. */
export function springConstants(stats: BikeStats): { k: number; c: number } {
  const m = stats.massKg / 2;
  const omega = 2 * Math.PI * stats.suspensionFrequency;
  const k = m * omega * omega;
  return { k, c: 2 * stats.suspensionDamping * Math.sqrt(k * m) };
}

/**
 * Sweep the wheel shape down from its mount (wheel centre at full compression) by the suspension
 * travel, apply the spring-damper impulse at the mount, and update the wheel's contact state.
 * A swept wheel, unlike a ray, meets the leading edge of bumps and kerbs, so they register at speed.
 */
export function updateWheel(
  world: RAPIER.World,
  body: RAPIER.RigidBody,
  wheel: Wheel,
  stats: BikeStats,
  pos: V3,
  rot: Quat,
  up: V3,
  dt: number,
): void {
  const mount = add(pos, rotate(rot, v3(0, MOUNT_Y, wheel.localZ)));
  const travel = stats.suspensionTravel;
  const hit = world.castShape(
    add(mount, scale(up, SWEEP_HEADROOM)),
    IDENTITY,
    scale(up, -1),
    wheel.shape,
    0,
    travel + SWEEP_HEADROOM,
    // Only count surfaces the wheel moves into; a wall the tyre is already touching from the side is ignored.
    false,
    // Sensors (people, dogs, street tables) are ridden through, not over.
    RAPIER.QueryFilterFlags.EXCLUDE_SENSORS,
    undefined,
    undefined,
    body,
  );

  if (!hit || dot(hit.normal1, up) < MIN_GROUND_NORMAL_Y) {
    wheel.grounded = false;
    wheel.compression = 0;
    wheel.rawCompression = 0;
    wheel.normal = v3(0, 1, 0);
    return;
  }

  const compression = travel + SWEEP_HEADROOM - hit.time_of_impact;
  const { k, c } = springConstants(stats);
  // The damper responds to how fast the wheel moves into the body, whether the body is falling onto
  // the ground or the ground (a bump, a kerb) is rising under the wheel. On first touchdown there is
  // no previous reading, so use the body's approach speed.
  const compressionRate = wheel.grounded
    ? (compression - wheel.rawCompression) / dt
    : -dot(body.velocityAtPoint(mount), up);
  const overrun = Math.max(0, compression - travel);
  const force = Math.max(0, k * compression + c * compressionRate + k * BUMP_STOP_FACTOR * overrun);
  body.applyImpulseAtPoint(scale(up, force * dt), mount, true);

  wheel.grounded = true;
  wheel.compression = Math.min(compression, travel);
  wheel.rawCompression = compression;
  // For world-level shape casts Rapier reports normal1 as the hit surface's normal in world space,
  // verified against flat ground.
  const n = hit.normal1;
  wheel.normal = v3(n.x, n.y, n.z);
}
