import RAPIER from '@dimforge/rapier3d-compat';
import { NEUTRAL_INPUT, SIM_DT, type BikeStats, type InputCommand } from '@street-rash/shared';
import { Bike, type BikeEvent } from './bike/controller';
import { CRASH_RECOVERY_TICKS } from './bike/crash';
import type { NitroPhase } from './bike/nitro';
import { EventQueue, type SimEvent } from './events';
import { sanitizeInput } from './input';
import { buildMap, type StaticMap } from './map';
import { PROVING_GROUND } from './maps/proving-ground';
import { Rng } from './rng';
import { v3 } from './vec';

let physicsReady: Promise<void> | undefined;

/** Load the Rapier WASM module. Safe to call many times; resolves once. */
export function initPhysics(): Promise<void> {
  physicsReady ??= RAPIER.init();
  return physicsReady;
}

export interface SimOptions {
  seed: number;
  /** One entry per rider; rider i rides bikes[i]. */
  bikes: readonly BikeStats[];
  map?: StaticMap;
}

/** Per-rider layout of `SimSnapshot.riders`. */
export const SNAPSHOT = {
  /** position x, y, z */
  POS: 0,
  /** rotation quaternion x, y, z, w */
  ROT: 3,
  /** visual lean, rad, positive = right */
  LEAN: 7,
  /** visual front-fork steer angle, rad, positive = right */
  FORK: 8,
  /** accumulated wheel rotation, rad */
  WHEEL_ANGLE: 9,
  /** suspension compression, metres */
  COMPRESSION_FRONT: 10,
  COMPRESSION_REAR: 11,
  /** signed forward speed, m/s */
  SPEED: 12,
} as const;
export const SNAPSHOT_STRIDE = 13;

export interface SimSnapshot {
  tick: number;
  /** riderCount × SNAPSHOT_STRIDE values */
  riders: Float64Array;
}

/** Non-interpolated rider state for the HUD. */
export interface RiderStatus {
  forwardSpeed: number;
  grounded: boolean;
  crashed: boolean;
  /** 0..1 of the recovery time elapsed while crashed. */
  recovery: number;
  nitro: { phase: NitroPhase; fraction: number };
}

const GRID_SPACING_X = 2.5;
const GRID_SPACING_Z = 4;

/**
 * The authoritative game simulation. Owns the Rapier world and advances only through `step(inputs)`,
 * so identical seed + inputs produce identical results.
 */
export class Sim {
  readonly world: RAPIER.World;
  readonly rng: Rng;
  readonly map: StaticMap;
  private readonly events = new EventQueue();
  private readonly bikes: Bike[] = [];
  private readonly bikeEvents: BikeEvent[] = [];
  private tickCount = 0;

  private constructor(options: SimOptions) {
    this.rng = new Rng(options.seed);
    this.world = new RAPIER.World({ x: 0, y: -9.81, z: 0 });
    this.world.timestep = SIM_DT;
    this.map = options.map ?? PROVING_GROUND;
    buildMap(this.world, this.map);
    options.bikes.forEach((stats, i) => this.spawnRider(i, stats));
  }

  /** Create a sim. Awaits the physics module on first use. */
  static async create(options: SimOptions): Promise<Sim> {
    if (options.bikes.length < 1) throw new Error('A sim needs at least one rider');
    await initPhysics();
    return new Sim(options);
  }

  get tick(): number {
    return this.tickCount;
  }

  get riderCount(): number {
    return this.bikes.length;
  }

  /** Advance one fixed step. `inputs[i]` drives rider i; missing entries mean no input. */
  step(inputs: readonly InputCommand[]): void {
    for (let i = 0; i < this.bikes.length; i++) {
      this.bikes[i]!.preStep(
        this.world,
        sanitizeInput(inputs[i] ?? NEUTRAL_INPUT),
        this.bikeEvents,
      );
      this.flushBikeEvents(i);
    }
    this.world.step();
    this.tickCount++;
    for (let i = 0; i < this.bikes.length; i++) {
      this.bikes[i]!.postStep(this.bikeEvents);
      this.flushBikeEvents(i);
    }
  }

  /** Copy rider transforms and visual state into `out` (reused when its size matches). */
  snapshot(out?: SimSnapshot): SimSnapshot {
    const size = this.bikes.length * SNAPSHOT_STRIDE;
    const snap: SimSnapshot =
      out && out.riders.length === size ? out : { tick: 0, riders: new Float64Array(size) };
    snap.tick = this.tickCount;
    for (let i = 0; i < this.bikes.length; i++) {
      const bike = this.bikes[i]!;
      const t = bike.body.translation();
      const r = bike.body.rotation();
      const [front, rear] = bike.wheels;
      snap.riders.set(
        [
          t.x,
          t.y,
          t.z,
          r.x,
          r.y,
          r.z,
          r.w,
          bike.lean,
          bike.forkAngle,
          bike.wheelAngle,
          front.compression,
          rear.compression,
          bike.forwardSpeed,
        ],
        i * SNAPSHOT_STRIDE,
      );
    }
    return snap;
  }

  riderStatus(riderId: number): RiderStatus {
    const bike = this.bike(riderId);
    return {
      forwardSpeed: bike.forwardSpeed,
      grounded: bike.grounded,
      crashed: bike.crashed,
      recovery: bike.crashed ? 1 - bike.crashTicksLeft / CRASH_RECOVERY_TICKS : 1,
      nitro: { phase: bike.nitro.phase, fraction: bike.nitro.fraction },
    };
  }

  /** Current stats of a rider's bike. */
  stats(riderId: number): BikeStats {
    return { ...this.bike(riderId).stats };
  }

  /** Replace a rider's stats (upgrades, live tuning). */
  setStats(riderId: number, stats: BikeStats): void {
    this.bike(riderId).setStats(stats);
  }

  drainEvents(): SimEvent[] {
    return this.events.drain();
  }

  /** Free the WASM memory held by the world. The sim is unusable afterwards. */
  dispose(): void {
    this.world.free();
  }

  private bike(riderId: number): Bike {
    const bike = this.bikes[riderId];
    if (!bike) throw new RangeError(`No rider ${riderId}`);
    return bike;
  }

  private spawnRider(index: number, stats: BikeStats): void {
    // Two-wide starting grid behind the origin, facing -Z.
    const x = (index % 2 === 0 ? -1 : 1) * (GRID_SPACING_X / 2);
    const z = Math.floor(index / 2) * GRID_SPACING_Z;
    this.bikes.push(new Bike(this.world, stats, v3(x, Bike.spawnHeight(stats), z), 0));
    this.events.push({ type: 'riderSpawned', tick: this.tickCount, riderId: index });
  }

  private flushBikeEvents(riderId: number): void {
    for (const e of this.bikeEvents) this.events.push({ ...e, tick: this.tickCount, riderId });
    this.bikeEvents.length = 0;
  }
}
