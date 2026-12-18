import { SIM_HZ } from '@street-rash/shared';
import type { Path } from '@street-rash/track-format';
import type { Bike } from '../bike/controller';
import type { RacerView } from '../race/race';
import type { Rng } from '../rng';
import { v3 } from '../vec';

/** Police timing in seconds, distances in metres, speeds in m/s. */
export const POLICE = {
  /** The first patrol arrives this long after the start. */
  FIRST_SEC: 30,
  /** Pause between one cop leaving and the next arriving in the same slot. */
  GAP_MIN_SEC: 35,
  GAP_MAX_SEC: 70,
  /** How long a cop hunts before it gives up and leaves. */
  DUTY_MIN_SEC: 30,
  DUTY_MAX_SEC: 45,
  /** A cop arrives this far behind its target along the course, this much faster than it. */
  ARRIVE_BEHIND: 45,
  ARRIVE_EXTRA_SPEED: 4,
  /** A leaving cop is taken off the course once every racer is this far away, or after LEAVE_MAX_SEC. */
  GONE_DISTANCE: 70,
  LEAVE_MAX_SEC: 25,
  /** With its target down or finished, a cop goes after the nearest racer within this distance. */
  RETARGET_RANGE: 50,
  /** Spots across the road a cop may arrive at, metres right of the centre line, first choice first. */
  LANES: [-2, 2, 0, -3.5, 3.5],
} as const;

export const COP_PHASE = { OFF: 0, HUNTING: 1, LEAVING: 2 } as const;
export type CopPhase = (typeof COP_PHASE)[keyof typeof COP_PHASE];

export interface Cop {
  riderId: number;
  phase: CopPhase;
  /** The racer being hunted (meaningful while HUNTING). */
  targetId: number;
  /** OFF: ticks until the next patrol. HUNTING: ticks of duty left. LEAVING: ticks since leaving. */
  ticks: number;
}

export type PoliceEvent =
  | { type: 'policeArrived'; riderId: number; targetId: number }
  /** The cop went after a different racer (its target went down or finished). */
  | { type: 'policeTarget'; riderId: number; targetId: number }
  | { type: 'policeLeaving'; riderId: number }
  | { type: 'policeGone'; riderId: number };

/** What the police need from the sim each tick. */
export interface PoliceContext {
  /** The race is running: cops patrol only then. */
  racing: boolean;
  /** Racers only (never cops), by racer id. */
  racers: readonly RacerView[];
  /** Racer `i` is riding and still racing, so a cop may go after it. */
  huntable(i: number): boolean;
  /** Every bike by rider id, cops included. */
  bikes: readonly Bike[];
  /** A bike may appear at (x, z): no rider or traffic there. */
  clear(x: number, z: number): boolean;
  /** Cop `riderId` just came on duty (give it a baton and full health). */
  onDuty(riderId: number): void;
}

/**
 * Police patrols. Each slot is one police bike that now and then comes on duty behind a racer it
 * picks, hunts that racer (the bot AI rides it), and after a while drops back, pulls aside and is
 * taken off the course once nobody is near. Deterministic from its own generator.
 */
export class Police {
  readonly cops: Cop[];

  constructor(
    copIds: readonly number[],
    private readonly course: Path,
    private readonly roadHalf: number,
    private readonly rng: Rng,
  ) {
    // Slots start staggered so two cops rarely arrive together.
    this.cops = copIds.map((riderId, k) => ({
      riderId,
      phase: COP_PHASE.OFF,
      targetId: -1,
      ticks: Math.round((POLICE.FIRST_SEC + k * POLICE.GAP_MIN_SEC) * SIM_HZ),
    }));
  }

  cop(riderId: number): Readonly<Cop> | undefined {
    return this.cops.find((c) => c.riderId === riderId);
  }

  update(ctx: PoliceContext, events: PoliceEvent[]): void {
    for (const cop of this.cops) {
      if (cop.phase === COP_PHASE.OFF) this.patrol(cop, ctx, events);
      else if (cop.phase === COP_PHASE.HUNTING) this.hunt(cop, ctx, events);
      else this.leave(cop, ctx, events);
    }
  }

  private patrol(cop: Cop, ctx: PoliceContext, events: PoliceEvent[]): void {
    if (!ctx.racing || --cop.ticks > 0) return;
    const targets = ctx.racers.map((_, i) => i).filter((i) => ctx.huntable(i));
    if (
      targets.length === 0 ||
      !this.arrive(cop, targets[Math.floor(this.rng.next() * targets.length)]!, ctx)
    ) {
      cop.ticks = SIM_HZ; // try again in a second
      return;
    }
    cop.phase = COP_PHASE.HUNTING;
    cop.ticks = Math.round(this.rng.range(POLICE.DUTY_MIN_SEC, POLICE.DUTY_MAX_SEC) * SIM_HZ);
    ctx.onDuty(cop.riderId);
    events.push({ type: 'policeArrived', riderId: cop.riderId, targetId: cop.targetId });
  }

  /** Put the cop on the road behind `targetId`, in a clear lane. False if there is no room. */
  private arrive(cop: Cop, targetId: number, ctx: PoliceContext): boolean {
    const t = ctx.racers[targetId]!;
    const s = this.course.project(t.x, t.z).s - POLICE.ARRIVE_BEHIND;
    const p = this.course.pointAt(s);
    const yaw = this.course.yawAt(s);
    // Right of travel for yaw θ is (cos θ, -sin θ).
    const lane = POLICE.LANES.find(
      (d) =>
        Math.abs(d) <= this.roadHalf && ctx.clear(p.x + Math.cos(yaw) * d, p.z - Math.sin(yaw) * d),
    );
    if (lane === undefined) return false;
    const speed = Math.max(8, Math.hypot(t.vx, t.vz) + POLICE.ARRIVE_EXTRA_SPEED);
    ctx.bikes[cop.riderId]!.deploy(
      v3(p.x + Math.cos(yaw) * lane, p.y, p.z - Math.sin(yaw) * lane),
      yaw,
      speed,
    );
    cop.targetId = targetId;
    return true;
  }

  private hunt(cop: Cop, ctx: PoliceContext, events: PoliceEvent[]): void {
    cop.ticks--;
    if (!ctx.racing || cop.ticks <= 0) return this.startLeaving(cop, events);
    if (ctx.huntable(cop.targetId)) return;
    const next = this.nearest(cop, ctx);
    if (next === null) return this.startLeaving(cop, events);
    cop.targetId = next;
    events.push({ type: 'policeTarget', riderId: cop.riderId, targetId: next });
  }

  private nearest(cop: Cop, ctx: PoliceContext): number | null {
    const at = ctx.bikes[cop.riderId]!.body.translation();
    let best: number | null = null;
    let bestD = POLICE.RETARGET_RANGE ** 2;
    ctx.racers.forEach((r, i) => {
      const d = (r.x - at.x) ** 2 + (r.z - at.z) ** 2;
      if (ctx.huntable(i) && d < bestD) {
        bestD = d;
        best = i;
      }
    });
    return best;
  }

  private startLeaving(cop: Cop, events: PoliceEvent[]): void {
    cop.phase = COP_PHASE.LEAVING;
    cop.ticks = 0;
    events.push({ type: 'policeLeaving', riderId: cop.riderId });
  }

  private leave(cop: Cop, ctx: PoliceContext, events: PoliceEvent[]): void {
    cop.ticks++;
    const bike = ctx.bikes[cop.riderId]!;
    // A knocked-off cop gets back on before going.
    if (bike.crashed) return;
    const at = bike.body.translation();
    const alone = ctx.racers.every(
      (r) => (r.x - at.x) ** 2 + (r.z - at.z) ** 2 > POLICE.GONE_DISTANCE ** 2,
    );
    if (!alone && cop.ticks < POLICE.LEAVE_MAX_SEC * SIM_HZ) return;
    bike.park();
    cop.phase = COP_PHASE.OFF;
    cop.targetId = -1;
    cop.ticks = Math.round(this.rng.range(POLICE.GAP_MIN_SEC, POLICE.GAP_MAX_SEC) * SIM_HZ);
    events.push({ type: 'policeGone', riderId: cop.riderId });
  }
}
