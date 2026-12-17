import RAPIER from '@dimforge/rapier3d-compat';
import { NEUTRAL_INPUT, SIM_DT, type InputCommand } from '@street-rash/shared';
import { EventQueue, type SimEvent } from './events';
import { sanitizeInput } from './input';
import { Rng } from './rng';

let physicsReady: Promise<void> | undefined;

/** Load the Rapier WASM module. Safe to call many times; resolves once. */
export function initPhysics(): Promise<void> {
  physicsReady ??= RAPIER.init();
  return physicsReady;
}

export interface SimOptions {
  seed: number;
  riderCount: number;
}

/** Floats per rider in a snapshot: position xyz + rotation quaternion xyzw. */
export const SNAPSHOT_STRIDE = 7;

export interface SimSnapshot {
  tick: number;
  /** riderCount × SNAPSHOT_STRIDE values */
  riders: Float64Array;
}

/** Half extents of the placeholder rider body (metres). */
export const RIDER_HALF_EXTENTS = { x: 0.35, y: 0.6, z: 1.0 } as const;

// Placeholder drive model until the bike controller exists: push along the body's forward axis, turn about Y.
const DRIVE_ACCEL = 12; // m/s²
const BRAKE_ACCEL = 20; // m/s²
const TURN_RATE = 2.2; // rad/s at full steer

const GRID_SPACING_X = 2.5;
const GRID_SPACING_Z = 4;

/**
 * The authoritative game simulation. Owns the Rapier world and advances only through `step(inputs)`,
 * so identical seed + inputs produce identical results.
 */
export class Sim {
  readonly world: RAPIER.World;
  readonly rng: Rng;
  readonly events = new EventQueue();
  private readonly riders: RAPIER.RigidBody[] = [];
  private tickCount = 0;

  private constructor(options: SimOptions) {
    this.rng = new Rng(options.seed);
    this.world = new RAPIER.World({ x: 0, y: -9.81, z: 0 });
    this.world.timestep = SIM_DT;
    this.createGround();
    for (let i = 0; i < options.riderCount; i++) this.spawnRider(i);
  }

  /** Create a sim. Awaits the physics module on first use. */
  static async create(options: SimOptions): Promise<Sim> {
    if (!Number.isInteger(options.riderCount) || options.riderCount < 1) {
      throw new Error(`riderCount must be a positive integer, got ${options.riderCount}`);
    }
    await initPhysics();
    return new Sim(options);
  }

  get tick(): number {
    return this.tickCount;
  }

  get riderCount(): number {
    return this.riders.length;
  }

  /** Advance one fixed step. `inputs[i]` drives rider i; missing entries mean no input. */
  step(inputs: readonly InputCommand[]): void {
    for (let i = 0; i < this.riders.length; i++) {
      const body = this.riders[i]!;
      this.applyDrive(body, sanitizeInput(inputs[i] ?? NEUTRAL_INPUT));
    }
    this.world.step();
    this.tickCount++;
  }

  /** Copy rider transforms into `out` (reused when its size matches) for rendering or comparison. */
  snapshot(out?: SimSnapshot): SimSnapshot {
    const size = this.riders.length * SNAPSHOT_STRIDE;
    const snap: SimSnapshot =
      out && out.riders.length === size ? out : { tick: 0, riders: new Float64Array(size) };
    snap.tick = this.tickCount;
    for (let i = 0; i < this.riders.length; i++) {
      const body = this.riders[i]!;
      const t = body.translation();
      const r = body.rotation();
      const o = i * SNAPSHOT_STRIDE;
      snap.riders.set([t.x, t.y, t.z, r.x, r.y, r.z, r.w], o);
    }
    return snap;
  }

  drainEvents(): SimEvent[] {
    return this.events.drain();
  }

  /** Free the WASM memory held by the world. The sim is unusable afterwards. */
  dispose(): void {
    this.world.free();
  }

  private createGround(): void {
    const ground = this.world.createRigidBody(
      RAPIER.RigidBodyDesc.fixed().setTranslation(0, -0.5, 0),
    );
    this.world.createCollider(RAPIER.ColliderDesc.cuboid(500, 0.5, 500).setFriction(0.9), ground);
  }

  private spawnRider(index: number): void {
    // Two-wide starting grid behind the origin, facing -Z.
    const x = (index % 2 === 0 ? -1 : 1) * (GRID_SPACING_X / 2);
    const z = Math.floor(index / 2) * GRID_SPACING_Z;
    const desc = RAPIER.RigidBodyDesc.dynamic()
      .setTranslation(x, RIDER_HALF_EXTENTS.y + 0.5, z)
      .setLinearDamping(0.3)
      .setAngularDamping(4)
      .enabledRotations(false, true, false);
    const body = this.world.createRigidBody(desc);
    const { x: hx, y: hy, z: hz } = RIDER_HALF_EXTENTS;
    this.world.createCollider(
      RAPIER.ColliderDesc.cuboid(hx, hy, hz).setDensity(150).setFriction(0.6),
      body,
    );
    this.riders.push(body);
    this.events.push({ type: 'riderSpawned', tick: this.tickCount, riderId: index });
  }

  private applyDrive(body: RAPIER.RigidBody, input: InputCommand): void {
    const mass = body.mass();
    const q = body.rotation();
    // Forward is the body's local -Z axis rotated into world space (yaw only: X/Z rotations are locked).
    const fx = -2 * (q.x * q.z + q.w * q.y);
    const fz = -(1 - 2 * (q.x * q.x + q.y * q.y));
    const v = body.linvel();
    const forwardSpeed = v.x * fx + v.z * fz;

    let accel = input.throttle * DRIVE_ACCEL;
    if (input.brake > 0 && forwardSpeed > 0) {
      // Never brake past zero in a single step.
      accel -= Math.min(input.brake * BRAKE_ACCEL, forwardSpeed / SIM_DT);
    }
    if (accel !== 0) {
      const j = accel * mass * SIM_DT;
      body.applyImpulse({ x: fx * j, y: 0, z: fz * j }, true);
    }

    // Steering right (+1) turns clockwise seen from above, i.e. negative yaw rate.
    const av = body.angvel();
    body.setAngvel({ x: av.x, y: -input.steer * TURN_RATE, z: av.z }, true);
  }
}
