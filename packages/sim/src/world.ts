import RAPIER from '@dimforge/rapier3d-compat';
import {
  NEUTRAL_INPUT,
  SIM_DT,
  WEAPON_IDS,
  type BikeStats,
  type InputCommand,
  type WeaponId,
} from '@street-rash/shared';
import { Bike, type BikeEvent } from './bike/controller';
import type { NitroPhase } from './bike/nitro';
import { EventQueue, type SimEvent } from './events';
import { sanitizeInput } from './input';
import type { TrackMeta } from '@street-rash/track-format';
import { Ambient, type RiderView } from './ambient/ambient';
import type { RiderState } from './bike/recovery';
import { AGENT_STRIDE, isSmall, type AgentKind } from './ambient/kinds';
import { Combat, type CombatEvent } from './combat/combat';
import { Race, type RaceEvent, type ResetRequest } from './race/race';
import { SWING } from './combat/swing';
import { buildMap, type StaticMap } from './map';
import { PROVING_GROUND } from './maps/proving-ground';
import { mapFromTrack } from './maps/track';
import { KnockableProps, type PropKnock } from './props';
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
  /** Static level; defaults to the track's collision, else the proving ground. */
  map?: StaticMap;
  /** The circuit: collision and starting grid (unless `map` is given), and its ambient agents. */
  track?: TrackMeta;
  /** Run a race on the track (countdown, laps, results). Default true; false just rides the track. */
  race?: boolean;
  /** Weapon each rider starts with (bare hand where missing). */
  weapons?: readonly WeaponId[];
}

/** Share of its speed a bike keeps riding through something small (a person, a dog, a table). */
export const SMALL_HIT_KEEP = 0.8;
/** Riding over something it knocked down, a bike hops up at this share of its speed, up to HOP_MAX m/s. */
const HOP_PER_SPEED = 0.12;
const HOP_MAX = 2.5;
/** A bike this close to a rider on foot, and at least this fast, knocks them down. */
const TRAMPLE_RADIUS = 0.8;
const TRAMPLE_SPEED = 2;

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
  /** RIDER_STATE: on the bike, or what the knocked-off rider is doing */
  RIDER_STATE: 13,
  /** 0..1 progress through that state */
  RIDER_PHASE: 14,
  /** the knocked-off rider's feet x, y, z (meaningless while riding) */
  RIDER_POS: 15,
  /** the knocked-off rider's heading, rad */
  RIDER_YAW: 18,
  /** held weapon, as its index in WEAPON_IDS */
  WEAPON: 19,
  /** SWING phase */
  SWING_PHASE: 20,
  /** -1 left, 1 right: the side of the current or last swing */
  SWING_SIDE: 21,
  /** 0..1 through the swing clip (wind-up to follow-through) */
  SWING_PROGRESS: 22,
  /** 0..100 */
  HEALTH: 23,
} as const;
export const SNAPSHOT_STRIDE = 24;

export interface SimSnapshot {
  tick: number;
  /** riderCount × SNAPSHOT_STRIDE values */
  riders: Float64Array;
  /** agentCount × AGENT_STRIDE values (see AGENT); kinds in `Sim.agentKinds` */
  agents: Float32Array;
}

/** Non-interpolated rider state for the HUD. */
export interface RiderStatus {
  forwardSpeed: number;
  grounded: boolean;
  crashed: boolean;
  /** Rough 0..1 progress back onto the bike after a crash (1 while riding). */
  recovery: number;
  /** RIDER_STATE: riding, or what the knocked-off rider is doing. */
  riderState: RiderState;
  nitro: { phase: NitroPhase; fraction: number };
  health: number;
  weapon: WeaponId;
  /** A new swing can start. */
  swingReady: boolean;
  /** On a track: place, lap and whether the rider is heading the wrong way. */
  race?: { position: number; lap: number; laps: number; finished: boolean; wrongWay: boolean };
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
  private readonly ambient?: Ambient;
  private readonly riderViews: RiderView[] = [];
  private readonly combat: Combat;
  private readonly combatEvents: CombatEvent[] = [];
  private readonly inputs: InputCommand[] = [];
  private readonly raceState?: Race;
  private readonly props?: KnockableProps;
  private readonly knocks: PropKnock[] = [];
  private readonly raceEvents: RaceEvent[] = [];
  private readonly resets: ResetRequest[] = [];
  private tickCount = 0;

  private constructor(options: SimOptions) {
    this.rng = new Rng(options.seed);
    this.world = new RAPIER.World({ x: 0, y: -9.81, z: 0 });
    this.world.timestep = SIM_DT;
    this.map = options.map ?? (options.track ? mapFromTrack(options.track) : PROVING_GROUND);
    buildMap(this.world, this.map);
    options.bikes.forEach((stats, i) => this.spawnRider(i, stats));
    this.combat = new Combat(
      this.world,
      this.bikes,
      options.weapons ?? [],
      (riderId, attackerId) => {
        this.bikes[riderId]!.knockOff('hit', this.bikeEvents);
        this.flushBikeEvents(riderId);
        this.raceState?.knockedDown(attackerId);
      },
    );
    if (options.track && options.race !== false)
      this.raceState = new Race(options.track, this.bikes.length);
    if (options.track) {
      this.props = new KnockableProps(
        this.world,
        options.track.collision.boxes.filter((b) => b.knockable),
      );
      // Its own generator, so adding agents never changes other random draws.
      this.ambient = new Ambient(
        this.world,
        options.track,
        new Rng((options.seed ^ 0x9e3779b9) >>> 0),
      );
    }
    this.riderViews = this.bikes.map(() => ({ x: 0, y: 0, z: 0, vx: 0, vz: 0, crashed: false }));
  }

  /** Kind of each ambient agent, by agent index. */
  get agentKinds(): readonly AgentKind[] {
    return this.ambient?.kinds ?? [];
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
    const hold = this.raceState !== undefined && !this.raceState.started;
    for (let i = 0; i < this.bikes.length; i++) {
      this.inputs[i] = hold ? NEUTRAL_INPUT : sanitizeInput(inputs[i] ?? NEUTRAL_INPUT);
    }
    // Swings first, so a hit's shove goes into this tick's bike update.
    this.combat.update(this.inputs, this.combatEvents);
    for (const e of this.combatEvents) this.events.push({ ...e, tick: this.tickCount });
    this.combatEvents.length = 0;
    for (let i = 0; i < this.bikes.length; i++) {
      this.bikes[i]!.preStep(this.world, this.inputs[i]!, this.bikeEvents);
      this.flushBikeEvents(i);
    }
    if (this.ambient) {
      this.viewRiders();
      this.ambient.update(this.riderViews);
    }
    this.world.step();
    this.tickCount++;
    for (let i = 0; i < this.bikes.length; i++) {
      this.bikes[i]!.postStep(this.bikeEvents);
      this.flushBikeEvents(i);
    }
    if (this.ambient) {
      this.viewRiders();
      const colliders = this.bikes.map((b) => b.collider);
      for (const hit of this.ambient.contacts(colliders, this.riderViews)) {
        this.events.push({ type: 'agentHit', tick: this.tickCount, ...hit });
        const bike = this.bikes[hit.riderId]!;
        if (isSmall(hit.kind)) {
          this.rideOver(bike);
        } else if (hit.relativeSpeed > bike.stats.crashSpeedLoss) {
          bike.knockOff('agent', this.bikeEvents);
          this.flushBikeEvents(hit.riderId);
        } else {
          bike.slow(0);
        }
      }
    }
    if (this.props) {
      this.props.update(this.bikes, this.knocks);
      for (const k of this.knocks) {
        this.events.push({ type: 'propKnocked', tick: this.tickCount, ...k });
        this.rideOver(this.bikes[k.riderId]!);
      }
      this.knocks.length = 0;
    }
    this.trample();
    if (this.raceState) this.updateRace(this.raceState);
  }

  /** The race on a track (none on a plain map): phase, clock, standings. */
  get race(): Race | undefined {
    return this.raceState;
  }

  private updateRace(race: Race): void {
    this.viewRiders();
    race.update(this.riderViews, this.raceEvents, this.resets);
    for (const e of this.raceEvents) this.events.push({ ...e, tick: this.tickCount });
    this.raceEvents.length = 0;
    for (const r of this.resets) this.bikes[r.riderId]!.placeAt(v3(r.x, r.y, r.z), r.yaw);
    this.resets.length = 0;
  }

  /** Copy rider transforms and visual state into `out` (reused when its size matches). */
  snapshot(out?: SimSnapshot): SimSnapshot {
    const size = this.bikes.length * SNAPSHOT_STRIDE;
    const agentSize = (this.ambient?.count ?? 0) * AGENT_STRIDE;
    const snap: SimSnapshot =
      out && out.riders.length === size && out.agents.length === agentSize
        ? out
        : { tick: 0, riders: new Float64Array(size), agents: new Float32Array(agentSize) };
    snap.tick = this.tickCount;
    this.ambient?.snapshot(snap.agents);
    for (let i = 0; i < this.bikes.length; i++) {
      const bike = this.bikes[i]!;
      const fighter = this.combat.fighter(i);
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
          bike.recovery.state,
          bike.recovery.phase,
          bike.recovery.position.x,
          bike.recovery.position.y,
          bike.recovery.position.z,
          bike.recovery.yaw,
          WEAPON_IDS.indexOf(fighter.weapon.id),
          fighter.swing.phase,
          fighter.swing.side,
          fighter.swing.progress(fighter.weapon),
          fighter.health,
        ],
        i * SNAPSHOT_STRIDE,
      );
    }
    return snap;
  }

  riderStatus(riderId: number): RiderStatus {
    const bike = this.bike(riderId);
    const fighter = this.combat.fighter(riderId);
    return {
      forwardSpeed: bike.forwardSpeed,
      grounded: bike.grounded,
      crashed: bike.crashed,
      recovery: bike.recovery.progress,
      riderState: bike.recovery.state,
      nitro: { phase: bike.nitro.phase, fraction: bike.nitro.fraction },
      health: fighter.health,
      weapon: fighter.weapon.id,
      swingReady: fighter.swing.phase === SWING.READY && !bike.crashed,
      ...(this.raceState && { race: this.raceStatus(this.raceState, riderId) }),
    };
  }

  private raceStatus(race: Race, riderId: number): NonNullable<RiderStatus['race']> {
    return {
      position: race.positions()[riderId]!,
      lap: race.lap(riderId),
      laps: race.laps,
      finished: race.racer(riderId).finishTick !== null,
      wrongWay: race.wrongWay(riderId),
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
    const slot = this.map.spawns?.[index];
    if (slot) {
      const [x, y, z] = slot.position;
      this.bikes.push(new Bike(this.world, stats, v3(x, y + Bike.spawnHeight(stats), z), slot.yaw));
    } else {
      // Two-wide starting grid behind the origin, facing -Z.
      const x = (index % 2 === 0 ? -1 : 1) * (GRID_SPACING_X / 2);
      const z = Math.floor(index / 2) * GRID_SPACING_Z;
      this.bikes.push(new Bike(this.world, stats, v3(x, Bike.spawnHeight(stats), z), 0));
    }
    this.events.push({ type: 'riderSpawned', tick: this.tickCount, riderId: index });
  }

  /** A bike knocked something small over: it loses a little speed and hops as it rides over it. */
  private rideOver(bike: Bike): void {
    const v = bike.body.linvel();
    bike.hop(Math.min(HOP_MAX, Math.hypot(v.x, v.z) * HOP_PER_SPEED));
    bike.slow(SMALL_HIT_KEEP);
  }

  /** Riding bikes knock down riders who are on foot in their way. */
  private trample(): void {
    for (let i = 0; i < this.bikes.length; i++) {
      const bike = this.bikes[i]!;
      if (bike.crashed) continue;
      const t = bike.body.translation();
      const v = bike.body.linvel();
      if (Math.hypot(v.x, v.z) < TRAMPLE_SPEED) continue;
      for (let j = 0; j < this.bikes.length; j++) {
        const walker = this.bikes[j]!.recovery;
        if (j === i || !walker.active) continue;
        const d = Math.hypot(walker.position.x - t.x, walker.position.z - t.z);
        if (d > TRAMPLE_RADIUS || !walker.knock(v)) continue;
        this.events.push({ type: 'riderTrampled', tick: this.tickCount, riderId: i, targetId: j });
        this.rideOver(bike);
      }
    }
  }

  private viewRiders(): void {
    this.bikes.forEach((bike, i) => {
      const t = bike.body.translation();
      const v = bike.body.linvel();
      const view = this.riderViews[i]!;
      view.x = t.x;
      view.y = t.y;
      view.z = t.z;
      view.vx = v.x;
      view.vz = v.z;
      view.crashed = bike.crashed;
    });
  }

  private flushBikeEvents(riderId: number): void {
    for (const e of this.bikeEvents) {
      this.events.push({ ...e, tick: this.tickCount, riderId });
      if (e.type === 'crash') {
        this.combat.crashed(riderId);
        this.raceState?.crashed(riderId);
      }
      if (e.type === 'remount') this.combat.remounted(riderId);
    }
    this.bikeEvents.length = 0;
  }
}
