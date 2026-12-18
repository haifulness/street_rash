import { SIM_HZ } from '@street-rash/shared';
import {
  MAIN_ROUTE,
  MAX_RISE,
  RouteNetwork,
  type Path,
  type RoutePosition,
  type TrackMeta,
} from '@street-rash/track-format';

/** Where the race is: grid countdown, racing, or over (everyone finished or time ran out). */
export const RACE_PHASE = { COUNTDOWN: 0, RACING: 1, OVER: 2 } as const;
export type RacePhase = (typeof RACE_PHASE)[keyof typeof RACE_PHASE];

export const COUNTDOWN_SEC = 3;
/** After the first rider finishes, the others get this long before the race is called. */
export const FINISH_GRACE_SEC = 120;
/** A racing rider who gains less than STUCK_METRES along the course in STUCK_SEC is put back. */
export const STUCK_SEC = 6;
const STUCK_METRES = 4;
/** Riding against the course faster than this for WRONG_WAY_SEC flags (and then resets) the rider. */
const WRONG_WAY_SPEED = 2;
export const WRONG_WAY_SEC = 1.5;
/** Riders going the wrong way are put back after this long. */
const WRONG_WAY_RESET_SEC = 4;
/** Spots across the road a reset rider may be put, metres right of the centre line, tried in order. */
const RESET_LANES = [0, 2, -2, 3.5, -3.5];
/** A reset spot needs this much room from any other rider, metres. */
const RESET_CLEARANCE = 2.5;

/** What the race needs to know about a rider each tick. */
export interface RacerView {
  x: number;
  y: number;
  z: number;
  /** Ground velocity. */
  vx: number;
  vz: number;
  /** Off the bike (crash recovery handles getting back on). */
  crashed: boolean;
}

interface Gate {
  x: number;
  y: number;
  z: number;
  /** Unit vector along the gate (to the right of travel). */
  ax: number;
  az: number;
  halfWidth: number;
  /** Centre-line distance at the gate. */
  s: number;
}

export interface Racer {
  /** Gates crossed in order, counting the start line on the first crossing. */
  gates: number;
  /** Main-route distance of the rider's last position (on a branch, the equivalent distance). */
  s: number;
  /** Where the rider was last on the street network. */
  pos: RoutePosition | null;
  finishTick: number | null;
  /** Ticks at each crossing of the start/finish line after the start. */
  lapTicks: number[];
  /** Crashed during the current lap: a lap with no crash is a clean lap. */
  lapCrashed: boolean;
  cleanLaps: number;
  crashes: number;
  /** Riders this one knocked off with a weapon. */
  knockdowns: number;
  /** For stuck detection: progress at the start of the current window. */
  stuckFrom: number;
  stuckTicks: number;
  wrongWayTicks: number;
  prevX: number;
  prevZ: number;
}

export interface RaceResult {
  riderId: number;
  /** 1-based. */
  position: number;
  finished: boolean;
  /** Seconds from the start, or null for riders who didn't finish. */
  time: number | null;
  bestLap: number | null;
  laps: number;
  cleanLaps: number;
  knockdowns: number;
  crashes: number;
}

/** Things the race reports for the sim to pass on as events. */
export type RaceEvent =
  | { type: 'raceStart' }
  | { type: 'lap'; riderId: number; lap: number; lapTime: number }
  | { type: 'finish'; riderId: number; position: number; time: number }
  | { type: 'raceOver' }
  | { type: 'reset'; riderId: number; reason: 'stuck' | 'wrongWay' };

export interface ResetRequest {
  riderId: number;
  x: number;
  y: number;
  z: number;
  yaw: number;
  reason: 'stuck' | 'wrongWay';
}

/**
 * Race rules on a track: countdown, laps by ordered checkpoint gates, live positions, finish and
 * results, and putting stuck or wrong-way riders back on the course. Pure bookkeeping: the sim feeds
 * rider positions in and applies the resets it asks for.
 *
 * Distances are along the main route. A rider on a branch (another way round part of the route) is
 * measured at the equivalent main-route distance, so positions are fair whichever way riders go;
 * gates are only on the shared route (the track format checks it), so every way passes them all.
 */
export class Race {
  readonly laps: number;
  readonly network: RouteNetwork;
  readonly centerline: Path;
  private readonly gates: Gate[];
  /** Course distance from the start line to each gate, and from each gate to the next. */
  private readonly gateFrom: number[];
  private readonly gateGap: number[];
  private readonly racers: Racer[];
  private phaseValue: RacePhase = RACE_PHASE.COUNTDOWN;
  private ticks = 0;
  private startTick = Math.round(COUNTDOWN_SEC * SIM_HZ);
  private firstFinishTick: number | null = null;
  private finishedCount = 0;

  constructor(track: TrackMeta, riders: number) {
    this.laps = track.laps;
    this.network = new RouteNetwork(track);
    this.centerline = this.network.main;
    this.gates = track.checkpoints.map((c) => {
      const [x, y, z] = c.position;
      const on = this.centerline.project3(x, y, z, { maxRise: MAX_RISE });
      // Right of travel for yaw θ is (cos θ, -sin θ).
      return {
        x,
        y,
        z,
        ax: Math.cos(c.yaw),
        az: -Math.sin(c.yaw),
        halfWidth: c.halfWidth,
        s: Number.isFinite(on.distanceSq) ? on.s : this.centerline.project(x, z).s,
      };
    });
    const L = this.centerline.length;
    this.gateFrom = this.gates.map((g) => this.centerline.wrap(g.s - this.gates[0]!.s));
    this.gateGap = this.gates.map((g, k) => {
      const next = k + 1 < this.gates.length ? this.gateFrom[k + 1]! : L;
      return next - this.gateFrom[k]!;
    });
    this.racers = Array.from({ length: riders }, () => ({
      gates: 0,
      s: 0,
      pos: null,
      finishTick: null,
      lapTicks: [],
      lapCrashed: false,
      cleanLaps: 0,
      crashes: 0,
      knockdowns: 0,
      stuckFrom: 0,
      stuckTicks: 0,
      wrongWayTicks: 0,
      prevX: NaN,
      prevZ: NaN,
    }));
  }

  get phase(): RacePhase {
    return this.phaseValue;
  }

  /** Riders may ride: false on the grid during the countdown. */
  get started(): boolean {
    return this.phaseValue !== RACE_PHASE.COUNTDOWN;
  }

  /** Seconds left in the countdown (0 once racing). */
  get countdown(): number {
    return Math.max(0, (this.startTick - this.ticks) / SIM_HZ);
  }

  /** Seconds since the start (0 during the countdown). */
  get time(): number {
    return Math.max(0, (this.ticks - this.startTick) / SIM_HZ);
  }

  get gateCount(): number {
    return this.gates.length;
  }

  racer(riderId: number): Readonly<Racer> {
    return this.racers[riderId]!;
  }

  /** Current lap, 1-based (1 on the grid, laps once finished). */
  lap(riderId: number): number {
    const g = this.racers[riderId]!.gates;
    // On the grid, before the start line, a rider is on lap 1 already.
    if (g === 0) return 1;
    return Math.min(this.laps, Math.floor((g - 1) / this.gates.length) + 1);
  }

  /** Total distance along the course, metres: for ranking and for bots judging who is ahead. */
  progress(riderId: number): number {
    const r = this.racers[riderId]!;
    const L = this.centerline.length;
    // Before the start line: how far behind it (negative).
    if (r.gates === 0) return Math.min(0, this.centerline.delta(this.gates[0]!.s, r.s));
    const last = (r.gates - 1) % this.gates.length;
    const laps = Math.floor((r.gates - 1) / this.gates.length);
    // Distance past the last gate crossed, kept between it and the next one.
    const past = this.centerline.wrap(r.s - this.gates[last]!.s);
    const beyond = past > this.gateGap[last]! + L / 4 ? past - L : past;
    return laps * L + this.gateFrom[last]! + Math.min(Math.max(beyond, 0), this.gateGap[last]!);
  }

  /** Rider ids, leader first: finishers by finish time, then by gates crossed and distance to the next. */
  order(): number[] {
    const ids = this.racers.map((_, i) => i);
    return ids.sort((a, b) => this.compare(a, b));
  }

  /** 1-based position of each rider, by rider id. */
  positions(): number[] {
    const out: number[] = [];
    this.order().forEach((id, i) => (out[id] = i + 1));
    return out;
  }

  crashed(riderId: number): void {
    const r = this.racers[riderId]!;
    if (!this.started || r.finishTick !== null) return;
    r.crashes++;
    r.lapCrashed = true;
  }

  knockedDown(riderId: number): void {
    if (this.started) this.racers[riderId]!.knockdowns++;
  }

  /**
   * Advance one tick with the riders' positions after the physics step. Returns resets for the sim
   * to apply; events go into `events`.
   */
  update(riders: readonly RacerView[], events: RaceEvent[], resets: ResetRequest[]): void {
    this.ticks++;
    if (this.phaseValue === RACE_PHASE.COUNTDOWN && this.ticks >= this.startTick) {
      this.phaseValue = RACE_PHASE.RACING;
      events.push({ type: 'raceStart' });
    }
    riders.forEach((v, i) => this.track(i, v, riders, events, resets));
    if (this.phaseValue !== RACE_PHASE.RACING) return;
    const allDone = this.finishedCount === this.racers.length;
    const graceOver =
      this.firstFinishTick !== null &&
      this.ticks - this.firstFinishTick >= FINISH_GRACE_SEC * SIM_HZ;
    if (allDone || graceOver) {
      this.phaseValue = RACE_PHASE.OVER;
      events.push({ type: 'raceOver' });
    }
  }

  /** Standings, leader first. Riders still racing are listed by where they are. */
  results(): RaceResult[] {
    return this.order().map((riderId, i) => {
      const r = this.racers[riderId]!;
      const lapTimes = r.lapTicks.map(
        (t, k) => (t - (k === 0 ? this.startTick : r.lapTicks[k - 1]!)) / SIM_HZ,
      );
      return {
        riderId,
        position: i + 1,
        finished: r.finishTick !== null,
        time: r.finishTick === null ? null : (r.finishTick - this.startTick) / SIM_HZ,
        bestLap: lapTimes.length ? Math.min(...lapTimes) : null,
        laps: r.lapTicks.length,
        cleanLaps: r.cleanLaps,
        knockdowns: r.knockdowns,
        crashes: r.crashes,
      };
    });
  }

  /** The rider has been riding against the course long enough for the HUD to say so. */
  wrongWay(riderId: number): boolean {
    return this.racers[riderId]!.wrongWayTicks >= WRONG_WAY_SEC * SIM_HZ;
  }

  private compare(a: number, b: number): number {
    const ra = this.racers[a]!;
    const rb = this.racers[b]!;
    if (ra.finishTick !== null || rb.finishTick !== null) {
      if (ra.finishTick === null) return 1;
      if (rb.finishTick === null) return -1;
      return ra.finishTick - rb.finishTick || a - b;
    }
    return this.progress(b) - this.progress(a) || a - b;
  }

  private track(
    i: number,
    v: RacerView,
    riders: readonly RacerView[],
    events: RaceEvent[],
    resets: ResetRequest[],
  ): void {
    const r = this.racers[i]!;
    const pos = this.network.locate(v.x, v.y, v.z, r.pos);
    r.pos = pos;
    r.s = pos.mainS;
    const px = Number.isNaN(r.prevX) ? v.x : r.prevX;
    const pz = Number.isNaN(r.prevZ) ? v.z : r.prevZ;
    r.prevX = v.x;
    r.prevZ = v.z;
    if (this.phaseValue !== RACE_PHASE.RACING || r.finishTick !== null) return;

    const g = r.gates % this.gates.length;
    const gate = this.gates[g]!;
    // A gate on a road with a bridge over it (or under it) counts only for riders at its height.
    if (Math.abs(v.y - gate.y) <= MAX_RISE && crosses(gate, px, pz, v.x, v.z))
      this.passGate(i, r, g, events);

    this.watch(i, r, v, pos, riders, resets, events);
  }

  private passGate(i: number, r: Racer, gate: number, events: RaceEvent[]): void {
    r.gates++;
    if (gate !== 0 || r.gates === 1) return;
    // Crossed the start/finish line: a lap is done.
    r.lapTicks.push(this.ticks);
    const lap = r.lapTicks.length;
    const prev = lap === 1 ? this.startTick : r.lapTicks[lap - 2]!;
    if (!r.lapCrashed) r.cleanLaps++;
    r.lapCrashed = false;
    events.push({ type: 'lap', riderId: i, lap, lapTime: (this.ticks - prev) / SIM_HZ });
    if (lap < this.laps) return;
    r.finishTick = this.ticks;
    this.finishedCount++;
    this.firstFinishTick ??= this.ticks;
    events.push({
      type: 'finish',
      riderId: i,
      position: this.finishedCount,
      time: (this.ticks - this.startTick) / SIM_HZ,
    });
  }

  /** Stuck and wrong-way checks; a rider off the bike is left to crash recovery. */
  private watch(
    i: number,
    r: Racer,
    v: RacerView,
    pos: RoutePosition,
    riders: readonly RacerView[],
    resets: ResetRequest[],
    events: RaceEvent[],
  ): void {
    if (v.crashed) {
      r.stuckTicks = 0;
      r.wrongWayTicks = 0;
      r.stuckFrom = this.progress(i);
      return;
    }
    // Down a side street there is no wrong way: it isn't part of the course. A rider who stays
    // there makes no progress and is put back on the route by the stuck rule.
    const onPath = this.network.path(pos.path);
    if (onPath.role === 'side') {
      r.wrongWayTicks = 0;
    } else {
      const courseYaw = onPath.path.yawAt(pos.s);
      // Course direction for yaw θ is (-sin θ, -cos θ).
      const along = -Math.sin(courseYaw) * v.vx - Math.cos(courseYaw) * v.vz;
      r.wrongWayTicks = along < -WRONG_WAY_SPEED ? r.wrongWayTicks + 1 : 0;
    }

    const progress = this.progress(i);
    if (progress - r.stuckFrom >= STUCK_METRES) {
      r.stuckFrom = progress;
      r.stuckTicks = 0;
    } else {
      r.stuckTicks++;
    }

    // A rider heading the wrong way is handled by the wrong-way rule, with the right reason.
    const stuck = r.stuckTicks >= STUCK_SEC * SIM_HZ && r.wrongWayTicks === 0;
    const wrongWay = r.wrongWayTicks >= WRONG_WAY_RESET_SEC * SIM_HZ;
    if (!stuck && !wrongWay) return;
    const reason = wrongWay ? 'wrongWay' : 'stuck';
    // Back on the road a little behind where the rider is, facing the course, in a spot clear of
    // other riders and of riders already being put back this tick.
    // On a branch, back along the branch; otherwise (on the route, or down a side street) on the
    // route. A rider who rode past a gate without crossing it goes back before that gate, or it
    // would never count and the rider would be put back again and again.
    const onBranch = onPath.role === 'branch';
    const way = onBranch ? onPath : this.network.path(MAIN_ROUTE);
    const s = onBranch ? pos.s : pos.mainS;
    const next = this.gates[r.gates % this.gates.length]!;
    const pastNext = !onBranch && this.centerline.delta(next.s, s) > -1;
    const back = way.path.wrap(pastNext ? next.s - 6 : s - 3);
    const p = way.path.pointAt(back);
    const yaw = way.path.yawAt(back);
    const roadHalf = way.halfWidth - 0.5;
    const rx = Math.cos(yaw);
    const rz = -Math.sin(yaw);
    const taken = (x: number, z: number): boolean =>
      riders.some((o, j) => j !== i && (o.x - x) ** 2 + (o.z - z) ** 2 < RESET_CLEARANCE ** 2) ||
      resets.some((o) => (o.x - x) ** 2 + (o.z - z) ** 2 < RESET_CLEARANCE ** 2);
    const lateral =
      RESET_LANES.find((d) => Math.abs(d) <= roadHalf && !taken(p.x + rx * d, p.z + rz * d)) ?? 0;
    resets.push({ riderId: i, x: p.x + rx * lateral, y: p.y, z: p.z + rz * lateral, yaw, reason });
    events.push({ type: 'reset', riderId: i, reason });
    r.stuckTicks = 0;
    r.wrongWayTicks = 0;
    r.stuckFrom = progress;
    r.prevX = NaN;
    r.prevZ = NaN;
    r.pos = null;
  }
}

/** Did the move from (x0, z0) to (x1, z1) cross the gate forwards? */
function crosses(g: Gate, x0: number, z0: number, x1: number, z1: number): boolean {
  // The axis is right of travel, (cos θ, -sin θ); travel is (-sin θ, -cos θ) = (az, -ax).
  const fx = g.az;
  const fz = -g.ax;
  const d0 = (x0 - g.x) * fx + (z0 - g.z) * fz;
  const d1 = (x1 - g.x) * fx + (z1 - g.z) * fz;
  // From behind (or on) the line to in front of it.
  if (!(d0 <= 0 && d1 > 0)) return false;
  const t = d0 / (d0 - d1);
  const cx = x0 + (x1 - x0) * t - g.x;
  const cz = z0 + (z1 - z0) * t - g.z;
  return Math.abs(cx * g.ax + cz * g.az) <= g.halfWidth;
}
