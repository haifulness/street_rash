import RAPIER from '@dimforge/rapier3d-compat';
import { SIM_DT } from '@street-rash/shared';
import { MAX_RISE, Path, RouteNetwork, type TrackMeta, type Vec3 } from '@street-rash/track-format';
import type { Rng } from '../rng';
import { yawQuat } from '../vec';
import {
  ACTIVE_RADIUS,
  AGENT,
  AGENT_STATE,
  AGENT_STRIDE,
  KIND,
  isSmall,
  isTraffic,
  isWalker,
  type AgentKind,
} from './kinds';
import { SIGNAL, Signals } from './signals';

/** What the agents need to know about a rider each tick. */
export interface RiderView {
  x: number;
  y: number;
  z: number;
  vx: number;
  vz: number;
  crashed: boolean;
}

/** A rider touching an agent this tick. */
export interface AgentContact {
  riderId: number;
  agentId: number;
  kind: AgentKind;
  /** Rider speed relative to the agent, m/s. */
  relativeSpeed: number;
}

// Traffic: intelligent-driver model.
const IDM_ACCEL = 2.0;
const IDM_BRAKE = 3.5;
const IDM_HEADWAY = 1.2;
const IDM_MIN_GAP = 2.5;
/** A rider this close to a lane's line (either side) is an obstacle in it. */
const LANE_HALF_WIDTH = 2.0;

// People.
const CROSS_CHANCE = 0.35;
const CROSS_SPEED = 1.4;
const IDLE_CHANCE_PER_SEC = 0.02;
const FLINCH_RANGE = 7;
const FLINCH_CLOSING_SPEED = 4;
const FLINCH_TICKS = 48;
const SIDESTEP_SPEED = 1.6;
const SIDEWALK_HALF_WIDTH = 1.1;
/** Down for 3 s in all: knocked over, lying still, then getting back up (drawn by the client). */
const KNOCKED_TICKS = 180;
const KERB_HEIGHT = 0.15;

// Dogs.
const DOG_NOTICE = 14;
const DOG_CHASE_SPEED = 6.5;
/** How far to the side of a rider a chasing dog runs, metres. */
const DOG_BESIDE = 1.1;
const DOG_LEASH = 30;
const DOG_GIVE_UP = 25;
const DOG_RETURN_SPEED = 3;
const DOG_COOLDOWN_TICKS = 360;
const DOG_WANDER = 2.5;

// Cows.
const COW_GRAZE_MIN_TICKS = 240;
const COW_GRAZE_MAX_TICKS = 720;
// Pedestrians strolling round the plazas rather than along sidewalks.
const PLAZA_SHARE = 0.25;
const PLAZA_PAUSE_MIN_TICKS = 60;
const PLAZA_PAUSE_MAX_TICKS = 420;

/** Agents never start nearer than this to a starting-grid slot (traffic: along the road too). */
const GRID_CLEARANCE = 8;
const GRID_CLEARANCE_TRAFFIC = 30;
/** A lane passing this close to a signalled junction's centre stops at its lights, metres. */
const JUNCTION_REACH = 15;
/** A stop line sits this far before the edge of the road crossed, metres. */
const STOP_LINE_SETBACK = 1.5;
/** Traffic looks this far ahead for a red light, metres. */
const SIGNAL_LOOK = 60;
/** A vehicle about to join another lane gives way to traffic on it this many seconds away (the same
 * headway traffic keeps)... */
const GIVE_WAY_SEC = 1.2;
/** ...plus this much room, metres. */
const GIVE_WAY_ROOM = 1;
/** ...when it is within this far of the end of its own lane, metres. */
const GIVE_WAY_NEAR = 12;

/** Where a lane meets a signalled junction: traffic waits at `s` while its group shows red. */
interface StopLine {
  junction: number;
  group: 0 | 1;
  s: number;
}

/** A traffic lane: its path, and where it stops for lights and what it leads into. */
interface Lane {
  path: Path;
  speed: number;
  stops: StopLine[];
  /** Lanes a vehicle can carry on into at this lane's end (open lanes only), and where it joins each. */
  next: { lane: number; entry: number }[];
}

type Mode = 'path' | 'cross' | 'free' | 'plaza';

interface Agent {
  id: number;
  kind: AgentKind;
  body: RAPIER.RigidBody;
  collider: RAPIER.Collider;
  x: number;
  y: number;
  z: number;
  yaw: number;
  speed: number;
  state: number;
  /** Ticks left in the current timed state (flinch, knocked, idle, graze, cooldown). */
  timer: number;
  active: boolean;
  /** Speed factor drawn at spawn. */
  pace: number;
  // Path following (traffic, walkers).
  mode: Mode;
  path: number;
  s: number;
  dir: 1 | -1;
  lateral: number;
  // Crossing (walkers).
  crossing: number;
  crossT: number;
  crossDir: 1 | -1;
  // Dogs and cows.
  home: number;
  tx: number;
  tz: number;
  chasing: number;
  cooldown: number;
  /** Bit r set while rider r touches this agent, so a long contact reports once. */
  touching: number;
  /** Traffic on an open lane: the lane it carries on into at the end (-1: none). */
  next: number;
}

interface Crossing {
  ax: number;
  ay: number;
  az: number;
  bx: number;
  by: number;
  bz: number;
  length: number;
  /** For each sidewalk: [s of a, s of b] (NaN when that end is far from the sidewalk). */
  sOn: [number, number][];
}

/**
 * Traffic, pedestrians, joggers, dogs and cows. Each is a kinematic body moved along the track's
 * paths before every physics step, so riders collide with them; a rider touching one is knocked off.
 * Only agents within ACTIVE_RADIUS of a rider move, collide and are drawn. Deterministic: the agents
 * draw from their own seeded generator and update in index order.
 */
export class Ambient {
  readonly kinds: readonly AgentKind[];
  private readonly agents: Agent[] = [];
  private readonly lanes: Lane[];
  readonly signals: Signals;
  private ticks = 0;
  private readonly sidewalks: Path[];
  private readonly crossings: Crossing[];
  private readonly dogHomes: { x: number; y: number; z: number; yaw: number }[];
  /** Plaza outlines as [x, z] pairs, and each plaza's ground height and bounding box. */
  private readonly plazas: { xz: number[]; y: number; min: [number, number]; max: [number, number] }[];
  private readonly cowZones: TrackMeta['cowZones'];
  /** Per lane: each rider's [s, |lateral|] this tick (NaN when off the lane). */
  private riderOnLane: Float64Array[] = [];
  private readonly scratch = { x: 0, y: 0, z: 0 };

  constructor(
    private readonly world: RAPIER.World,
    track: TrackMeta,
    private readonly rng: Rng,
  ) {
    this.signals = new Signals(track.junctions);
    this.lanes = this.makeLanes(track);
    this.sidewalks = track.sidewalks.map((w) => new Path(w.points, w.closed));
    this.crossings = track.crossings.map((c) => this.makeCrossing(c.a, c.b));
    this.plazas = track.plazas.map((pl) => {
      const xs = pl.points.map((p) => p[0]);
      const zs = pl.points.map((p) => p[2]);
      return {
        xz: pl.points.flatMap((p) => [p[0], p[2]]),
        y: pl.points.reduce((sum, p) => sum + p[1], 0) / pl.points.length,
        min: [Math.min(...xs), Math.min(...zs)],
        max: [Math.max(...xs), Math.max(...zs)],
      };
    });
    this.dogHomes = track.dogSpots.map((d) => ({
      x: d.position[0],
      y: d.position[1],
      z: d.position[2],
      yaw: d.yaw,
    }));
    this.cowZones = track.cowZones;
    const grid = track.spawns.map((s) => s.position);
    const counts = track.agents;
    const traffic: AgentKind[] = [
      ...Array<AgentKind>(counts.cars).fill('car'),
      ...Array<AgentKind>(counts.scooters).fill('scooter'),
      ...Array<AgentKind>(counts.trucks).fill('truck'),
    ];
    this.spawnTraffic(this.shuffle(traffic), grid);
    const strollers = this.plazas.length ? Math.round(counts.pedestrians * PLAZA_SHARE) : 0;
    for (let i = 0; i < strollers; i++) this.spawnStroller(i % this.plazas.length);
    if (this.sidewalks.length) {
      for (let i = strollers; i < counts.pedestrians; i++) this.spawnWalker('pedestrian', grid);
      for (let i = 0; i < counts.joggers; i++) this.spawnWalker('jogger', grid);
    }
    for (let i = 0; i < Math.min(counts.dogs, this.dogHomes.length); i++) this.spawnDog(i);
    if (this.cowZones.length) {
      for (let i = 0; i < counts.cows; i++) this.spawnCow(i % this.cowZones.length, grid);
    }
    this.kinds = this.agents.map((a) => a.kind);
  }

  get count(): number {
    return this.agents.length;
  }

  /** Some active agent's centre is within `radius` of (x, z), plus half its length. */
  someNear(x: number, z: number, radius: number): boolean {
    return this.agents.some((a) => {
      if (!a.active) return false;
      const r = radius + KIND[a.kind].half[2];
      return (a.x - x) ** 2 + (a.z - z) ** 2 < r * r;
    });
  }

  /** Whether `collider` belongs to an agent. */
  owns(collider: RAPIER.Collider): boolean {
    return this.agents.some((a) => a.collider.handle === collider.handle);
  }

  /** Move every active agent; call before the physics step. */
  update(riders: readonly RiderView[]): void {
    this.ticks++;
    this.projectRiders(riders);
    for (const a of this.agents) {
      const active = this.nearAnyRider(a, riders);
      if (active !== a.active) {
        a.active = active;
        a.collider.setEnabled(active && a.state !== AGENT_STATE.KNOCKED);
      }
      if (!active) continue;
      if (a.state === AGENT_STATE.KNOCKED) {
        if (--a.timer <= 0) {
          a.state = AGENT_STATE.MOVE;
          a.collider.setEnabled(true);
        }
        a.speed = 0;
      } else if (isTraffic(a.kind)) this.drive(a);
      else if (isWalker(a.kind)) this.walk(a, riders);
      else if (a.kind === 'dog') this.dog(a, riders);
      else this.cow(a);
      a.body.setNextKinematicTranslation({ x: a.x, y: a.y + KIND[a.kind].half[1], z: a.z });
      a.body.setNextKinematicRotation(yawQuat(a.yaw));
    }
  }

  /** Riders that started touching an active agent this step. Hit agents react. */
  contacts(
    riderColliders: readonly RAPIER.Collider[],
    riders: readonly RiderView[],
  ): AgentContact[] {
    const out: AgentContact[] = [];
    for (const a of this.agents) {
      if (!a.active || a.state === AGENT_STATE.KNOCKED) {
        a.touching = 0;
        continue;
      }
      for (let r = 0; r < riders.length; r++) {
        const rider = riders[r]!;
        const bit = 1 << r;
        const reach = KIND[a.kind].half[2] + 3;
        let touching = false;
        if (!rider.crashed && (rider.x - a.x) ** 2 + (rider.z - a.z) ** 2 <= reach * reach) {
          if (isSmall(a.kind)) {
            touching = this.world.intersectionPair(a.collider, riderColliders[r]!);
          } else {
            this.world.contactPair(a.collider, riderColliders[r]!, (manifold) => {
              if (manifold.numContacts() > 0) touching = true;
            });
          }
        }
        const started = touching && !(a.touching & bit);
        a.touching = touching ? a.touching | bit : a.touching & ~bit;
        if (!started) continue;
        const fx = -Math.sin(a.yaw);
        const fz = -Math.cos(a.yaw);
        const rel = Math.hypot(rider.vx - fx * a.speed, rider.vz - fz * a.speed);
        out.push({ riderId: r, agentId: a.id, kind: a.kind, relativeSpeed: rel });
        this.hit(a);
      }
    }
    return out;
  }

  /** Write agent state into `out` (AGENT_STRIDE values per agent). */
  /** The traffic lights as traffic sees them now: two per junction (see `Signals.snapshot`). */
  signalStates(out: Uint8Array): void {
    this.signals.snapshot(out, this.ticks);
  }

  snapshot(out: Float32Array): void {
    for (const a of this.agents) {
      const o = a.id * AGENT_STRIDE;
      out[o + AGENT.POS] = a.x;
      out[o + AGENT.POS + 1] = a.y;
      out[o + AGENT.POS + 2] = a.z;
      out[o + AGENT.YAW] = a.yaw;
      out[o + AGENT.SPEED] = a.speed;
      out[o + AGENT.STATE] = a.state;
      out[o + AGENT.ACTIVE] = a.active ? 1 : 0;
      out[o + AGENT.KNOCKED] = a.state === AGENT_STATE.KNOCKED ? 1 - a.timer / KNOCKED_TICKS : 0;
    }
  }

  // ---- spawning

  private create(kind: AgentKind, x: number, y: number, z: number, yaw: number): Agent {
    const [hx, hy, hz] = KIND[kind].half;
    const body = this.world.createRigidBody(
      RAPIER.RigidBodyDesc.kinematicPositionBased()
        .setTranslation(x, y + hy, z)
        .setRotation(yawQuat(yaw)),
    );
    // Small agents are sensors: a bike passes through and knocks them over.
    const collider = this.world.createCollider(
      RAPIER.ColliderDesc.cuboid(hx, hy, hz).setFriction(0.5).setSensor(isSmall(kind)),
      body,
    );
    collider.setEnabled(false);
    const agent: Agent = {
      id: this.agents.length,
      kind,
      body,
      collider,
      x,
      y,
      z,
      yaw,
      speed: 0,
      state: AGENT_STATE.MOVE,
      timer: 0,
      active: false,
      pace: 1,
      mode: 'free',
      path: 0,
      s: 0,
      dir: 1,
      lateral: KIND[kind].lateral,
      crossing: -1,
      crossT: 0,
      crossDir: 1,
      home: -1,
      tx: x,
      tz: z,
      chasing: -1,
      cooldown: 0,
      touching: 0,
      next: -1,
    };
    this.agents.push(agent);
    return agent;
  }

  private spawnTraffic(kinds: AgentKind[], grid: readonly Vec3[]): void {
    if (!this.lanes.length) return;
    const perLane: AgentKind[][] = this.lanes.map(() => []);
    kinds.forEach((k, i) => perLane[i % this.lanes.length]!.push(k));
    perLane.forEach((list, lane) => {
      const path = this.lanes[lane]!.path;
      const spacing = path.length / Math.max(list.length, 1);
      list.forEach((kind, i) => {
        let s = (i + this.rng.range(0, 0.5)) * spacing;
        // Slide forward past the starting grid.
        for (
          let tries = 0;
          tries < 50 && this.nearGrid(path.pointAt(s), grid, GRID_CLEARANCE_TRAFFIC);
          tries++
        ) {
          s += 5;
        }
        const p = path.pointAt(s);
        const a = this.create(kind, p.x, p.y, p.z, path.yawAt(s));
        a.mode = 'path';
        a.path = lane;
        a.s = path.wrap(s);
        a.pace = KIND[kind].speed * this.rng.range(0.92, 1.08);
        a.speed = this.lanes[lane]!.speed * a.pace * 0.5;
        a.next = this.pickNext(lane);
        this.placeOnPath(a, path);
      });
    });
  }

  private spawnWalker(kind: AgentKind, grid: readonly Vec3[]): void {
    const w = Math.floor(this.rng.next() * this.sidewalks.length);
    const path = this.sidewalks[w]!;
    let s = this.rng.range(0, path.length);
    for (let tries = 0; tries < 50 && this.nearGrid(path.pointAt(s), grid, GRID_CLEARANCE); tries++)
      s += 3;
    const p = path.pointAt(s);
    const a = this.create(kind, p.x, p.y, p.z, 0);
    a.mode = 'path';
    a.path = w;
    a.s = path.wrap(s);
    a.dir = this.rng.next() < 0.5 ? 1 : -1;
    a.lateral = this.rng.range(-SIDEWALK_HALF_WIDTH, SIDEWALK_HALF_WIDTH) * 0.8;
    a.pace = KIND[kind].speed * this.rng.range(0.85, 1.15);
    this.placeOnPath(a, path);
  }

  private spawnStroller(plaza: number): void {
    const p = this.pointInPlaza(plaza);
    const a = this.create('pedestrian', p.x, p.y, p.z, this.rng.range(-Math.PI, Math.PI));
    a.mode = 'plaza';
    a.home = plaza;
    a.tx = p.x;
    a.tz = p.z;
    a.pace = KIND.pedestrian.speed * this.rng.range(0.7, 1.1);
    a.state = AGENT_STATE.IDLE;
    a.timer = Math.floor(this.rng.range(0, PLAZA_PAUSE_MAX_TICKS));
  }

  private spawnDog(home: number): void {
    const h = this.dogHomes[home]!;
    const a = this.create('dog', h.x, h.y, h.z, h.yaw);
    a.home = home;
    a.state = AGENT_STATE.IDLE;
    a.timer = Math.floor(this.rng.range(30, 240));
  }

  private spawnCow(zone: number, grid: readonly Vec3[]): void {
    let p = this.pointInZone(zone);
    for (let tries = 0; tries < 20 && this.nearGrid(p, grid, GRID_CLEARANCE * 2); tries++) {
      p = this.pointInZone(zone);
    }
    const a = this.create('cow', p.x, p.y, p.z, this.rng.range(-Math.PI, Math.PI));
    a.home = zone;
    a.state = AGENT_STATE.IDLE;
    a.timer = Math.floor(this.rng.range(0, COW_GRAZE_MAX_TICKS));
  }

  private makeCrossing(a: Vec3, b: Vec3): Crossing {
    const sOn = this.sidewalks.map((w): [number, number] => {
      const pa = w.project(a[0], a[2]);
      const pb = w.project(b[0], b[2]);
      return [pa.distanceSq < 4 ? pa.s : NaN, pb.distanceSq < 4 ? pb.s : NaN];
    });
    return {
      ax: a[0],
      ay: a[1],
      az: a[2],
      bx: b[0],
      by: b[1],
      bz: b[2],
      length: Math.hypot(b[0] - a[0], b[2] - a[2]),
      sOn,
    };
  }

  // ---- behaviours

  private drive(a: Agent): void {
    const info = this.lanes[a.path]!;
    const lane = info.path;
    const v0 = info.speed * a.pace;
    let [gap, leaderSpeed] = this.gapAhead(a, lane);
    // A red light, or a lane to join with traffic coming, is a stopped car at the line.
    const wait = this.waitGap(a, info);
    if (wait < gap) {
      gap = wait;
      leaderSpeed = 0;
    }
    const dv = a.speed - leaderSpeed;
    const want =
      IDM_MIN_GAP + a.speed * IDM_HEADWAY + (a.speed * dv) / (2 * Math.sqrt(IDM_ACCEL * IDM_BRAKE));
    const accel =
      IDM_ACCEL * (1 - (a.speed / v0) ** 4 - (Math.max(want, 0) / Math.max(gap, 0.1)) ** 2);
    a.speed = Math.max(0, a.speed + Math.max(accel, -3 * IDM_BRAKE) * SIM_DT);
    if (a.timer > 0) {
      // Stopped after a collision.
      a.timer--;
      a.speed = 0;
    }
    const s = a.s + a.speed * SIM_DT;
    if (!lane.closed && s >= lane.length) this.carryOn(a, s - lane.length);
    else a.s = lane.wrap(s);
    a.state = a.speed > 0.3 ? AGENT_STATE.MOVE : AGENT_STATE.IDLE;
    this.placeOnPath(a, this.lanes[a.path]!.path);
  }

  /**
   * Free road before the vehicle must stop, metres, bumper to line: at a stop line showing red (or
   * amber, if it can still stop comfortably), or at the end of its lane while traffic on the lane it
   * joins is coming. Infinity when nothing holds it up.
   */
  private waitGap(a: Agent, info: Lane): number {
    const lane = info.path;
    const half = KIND[a.kind].half[2];
    let best = Infinity;
    for (const stop of info.stops) {
      const d = lane.closed ? lane.delta(a.s, stop.s) : stop.s - a.s;
      // Already over the line (nose past it): keep going through the junction.
      if (d < half - 0.5 || d > SIGNAL_LOOK) continue;
      const light = this.signals.state(stop.junction, stop.group, this.ticks);
      if (light === SIGNAL.GREEN) continue;
      const gap = d - half;
      if (light === SIGNAL.AMBER && gap < (a.speed * a.speed) / (2 * IDM_BRAKE)) continue;
      best = Math.min(best, gap);
    }
    if (!lane.closed && a.next >= 0) {
      const toEnd = lane.length - a.s;
      if (toEnd < GIVE_WAY_NEAR + half && this.joinBlocked(a, a.next, this.entryOf(info, a.next)))
        best = Math.min(best, toEnd - half);
    }
    return best;
  }

  /** Where a vehicle from the end of `from` joins lane `into`, metres along `into`. */
  private entryOf(from: Lane, into: number): number {
    return from.next.find((n) => n.lane === into)?.entry ?? 0;
  }

  /** Traffic on lane `into` is near `entry`, where a vehicle would join it, or coming toward it. */
  private joinBlocked(a: Agent, into: number, entry: number): boolean {
    const target = this.lanes[into]!.path;
    for (const b of this.agents) {
      if (b === a || b.mode !== 'path' || b.path !== into || !isTraffic(b.kind)) continue;
      const d = target.closed ? target.delta(b.s, entry) : entry - b.s;
      const room = KIND[a.kind].half[2] + KIND[b.kind].half[2] + 1;
      // Still across the entry, or coming to it within GIVE_WAY_SEC.
      if (d > -room && d < room + GIVE_WAY_ROOM + GIVE_WAY_SEC * b.speed) return true;
    }
    return false;
  }

  /** At the end of an open lane: into the lane it chose, where that lane passes, or back to the start. */
  private carryOn(a: Agent, over: number): void {
    if (a.next < 0) {
      // A dead end (the track should give every open lane somewhere to go): start the lane again.
      a.s = 0;
      return;
    }
    const into = a.next;
    const entry = this.entryOf(this.lanes[a.path]!, into);
    a.path = into;
    a.s = this.lanes[into]!.path.wrap(entry + over);
    a.next = this.pickNext(into);
  }

  /** A lane to carry on into from the end of `lane`, at random; -1 for a closed lane or a dead end. */
  private pickNext(lane: number): number {
    const next = this.lanes[lane]!.next;
    if (!next.length) return -1;
    return next[Math.min(next.length - 1, Math.floor(this.rng.next() * next.length))]!.lane;
  }

  /** Lanes with their stop lines at signalled junctions and the lanes they lead into. */
  private makeLanes(track: TrackMeta): Lane[] {
    const ids = new Map(track.lanes.map((l, i) => [l.id, i]));
    const network = track.junctions.some((j) => j.signal) ? new RouteNetwork(track) : null;
    const paths = track.lanes.map((l) => new Path(l.points, l.closed));
    return track.lanes.map((l, li) => {
      const path = paths[li]!;
      const stops: StopLine[] = [];
      track.junctions.forEach((j, k) => {
        if (!j.signal || !network) return;
        const [x, y, z] = j.position;
        const at = path.project3(x, y, z, { maxRise: MAX_RISE });
        if (at.distanceSq > JUNCTION_REACH ** 2) return;
        // Which road the lane comes in on, from a point before the junction, decides its group.
        const before = path.pointAt(at.s - JUNCTION_REACH);
        const road = network.locate(before.x, before.y, before.z).path;
        const group = road === j.paths[0] ? 0 : 1;
        // Stop short of the widest road crossed. A lane that ends at the junction (to turn into
        // another) is already that far from its centre at its end.
        const crossed = j.paths.filter((id) => id !== road).map((id) => network.path(id).halfWidth);
        const endsHere = !path.closed && at.s >= path.length - 0.01;
        const already = endsHere ? Math.sqrt(at.distanceSq) : 0;
        const s = at.s - Math.max(0, Math.max(0, ...crossed) + STOP_LINE_SETBACK - already);
        if (path.closed || s > 0) stops.push({ junction: k, group, s: path.wrap(s) });
      });
      return {
        path,
        speed: l.speedLimit,
        stops,
        next: l.closed
          ? []
          : l.next.flatMap((id) => {
              const lane = ids.get(id);
              if (lane === undefined) return [];
              const end = path.pointAt(path.length);
              const entry = paths[lane]!.project3(end.x, end.y, end.z, { maxRise: MAX_RISE });
              const s = Number.isFinite(entry.distanceSq)
                ? entry.s
                : paths[lane]!.project(end.x, end.z).s;
              return [{ lane, entry: s }];
            }),
      };
    });
  }

  /** Bumper-to-bumper gap to whatever is ahead in the lane (agent or rider), and its speed. */
  private gapAhead(a: Agent, lane: Path): [number, number] {
    let best = Infinity;
    let speed = 0;
    const halfA = KIND[a.kind].half[2];
    for (const b of this.agents) {
      if (b === a || b.mode !== 'path' || b.path !== a.path || !isTraffic(b.kind)) continue;
      const d = lane.delta(a.s, b.s);
      if (d <= 0) continue;
      const gap = d - halfA - KIND[b.kind].half[2];
      if (gap < best) {
        best = gap;
        speed = b.speed;
      }
    }
    // Near the end of an open lane, the traffic past the point where it joins its next lane.
    const info = this.lanes[a.path]!;
    if (!lane.closed && a.next >= 0) {
      const toEnd = lane.length - a.s;
      const entry = this.entryOf(info, a.next);
      const target = this.lanes[a.next]!.path;
      for (const b of this.agents) {
        if (b.mode !== 'path' || b.path !== a.next || !isTraffic(b.kind)) continue;
        const past = target.closed ? target.delta(entry, b.s) : b.s - entry;
        if (past < 0) continue;
        const gap = toEnd + past - halfA - KIND[b.kind].half[2];
        if (gap < best) {
          best = gap;
          speed = b.speed;
        }
      }
    }
    const riders = this.riderOnLane[a.path]!;
    for (let r = 0; r < riders.length; r += 3) {
      const s = riders[r]!;
      if (Number.isNaN(s)) continue;
      const d = lane.delta(a.s, s);
      if (d <= 0) continue;
      const gap = d - halfA - 1;
      if (gap < best) {
        best = gap;
        speed = riders[r + 2]!;
      }
    }
    return [best, speed];
  }

  private walk(a: Agent, riders: readonly RiderView[]): void {
    if (this.flinch(a, riders)) return;
    if (a.mode === 'plaza') {
      this.stroll(a);
      return;
    }
    if (a.state === AGENT_STATE.IDLE) {
      a.speed = 0;
      if (--a.timer <= 0) a.state = AGENT_STATE.MOVE;
      return;
    }
    if (a.mode === 'cross') {
      this.crossStep(a, CROSS_SPEED);
      return;
    }
    const path = this.sidewalks[a.path]!;
    const prev = a.s;
    a.speed = a.pace;
    a.s = path.wrap(a.s + a.dir * a.speed * SIM_DT);
    a.state = a.kind === 'jogger' ? AGENT_STATE.RUN : AGENT_STATE.MOVE;
    if (!path.closed && (a.s <= 0 || a.s >= path.length)) a.dir = a.dir === 1 ? -1 : 1;
    if (a.kind === 'pedestrian') {
      if (this.rng.next() < IDLE_CHANCE_PER_SEC * SIM_DT) {
        a.state = AGENT_STATE.IDLE;
        a.timer = Math.floor(this.rng.range(120, 360));
      }
      if (this.maybeCross(a, path, prev)) return;
    }
    this.placeOnPath(a, path);
  }

  /** Step aside (on a sidewalk) or freeze (on the road) when a rider bears down. True while flinching. */
  private flinch(a: Agent, riders: readonly RiderView[]): boolean {
    if (a.state === AGENT_STATE.FLINCH) {
      a.speed = 0;
      if (a.mode === 'path') {
        const path = this.sidewalks[a.path]!;
        a.lateral = Math.max(
          -SIDEWALK_HALF_WIDTH,
          Math.min(SIDEWALK_HALF_WIDTH, a.lateral + a.crossDir * SIDESTEP_SPEED * SIM_DT),
        );
        this.placeOnPath(a, path);
      }
      if (--a.timer <= 0) a.state = AGENT_STATE.MOVE;
      return true;
    }
    for (const r of riders) {
      if (r.crashed) continue;
      const dx = a.x - r.x;
      const dz = a.z - r.z;
      const d2 = dx * dx + dz * dz;
      if (d2 > FLINCH_RANGE * FLINCH_RANGE) continue;
      const closing = (dx * r.vx + dz * r.vz) / Math.sqrt(d2 || 1);
      if (closing < FLINCH_CLOSING_SPEED) continue;
      a.state = AGENT_STATE.FLINCH;
      a.timer = FLINCH_TICKS;
      // On a sidewalk, sidestep away from the rider: + lateral is to the right of the path, (cos, -sin).
      if (a.mode === 'path') {
        const yaw = this.sidewalks[a.path]!.yawAt(a.s);
        a.crossDir = dx * Math.cos(yaw) - dz * Math.sin(yaw) >= 0 ? 1 : -1;
      }
      a.speed = 0;
      return true;
    }
    return false;
  }

  private maybeCross(a: Agent, path: Path, prev: number): boolean {
    for (let c = 0; c < this.crossings.length; c++) {
      const cr = this.crossings[c]!;
      const [sa, sb] = cr.sOn[a.path]!;
      const end = Number.isNaN(sa) ? (Number.isNaN(sb) ? NaN : sb) : sa;
      if (Number.isNaN(end)) continue;
      const before = path.delta(prev, end);
      const after = path.delta(a.s, end);
      if (Math.sign(before) === Math.sign(after) || Math.abs(before) > 2) continue;
      if (this.rng.next() >= CROSS_CHANCE) continue;
      a.mode = 'cross';
      a.crossing = c;
      a.crossDir = Number.isNaN(sa) ? -1 : 1;
      a.crossT = 0;
      this.crossStep(a, 0);
      return true;
    }
    return false;
  }

  private crossStep(a: Agent, speed: number): void {
    const cr = this.crossings[a.crossing]!;
    a.speed = speed;
    a.state = AGENT_STATE.MOVE;
    a.crossT = Math.min(1, a.crossT + (speed * SIM_DT) / cr.length);
    const t = a.crossDir === 1 ? a.crossT : 1 - a.crossT;
    a.x = cr.ax + (cr.bx - cr.ax) * t;
    a.z = cr.az + (cr.bz - cr.az) * t;
    const onRoad = a.crossT > 0.12 && a.crossT < 0.88;
    a.y = onRoad ? Math.min(cr.ay, cr.by) - KERB_HEIGHT : a.crossDir === 1 ? cr.by : cr.ay;
    if (a.crossT < 0.12) a.y = a.crossDir === 1 ? cr.ay : cr.by;
    a.yaw = Math.atan2(-(cr.bx - cr.ax) * a.crossDir, -(cr.bz - cr.az) * a.crossDir);
    if (a.crossT >= 1) {
      // Join the sidewalk at the far end.
      const fx = a.x;
      const fz = a.z;
      let best = a.path;
      let bestD = Infinity;
      let bestS = a.s;
      this.sidewalks.forEach((w, i) => {
        const p = w.project(fx, fz);
        if (p.distanceSq < bestD) {
          bestD = p.distanceSq;
          best = i;
          bestS = p.s;
        }
      });
      a.mode = 'path';
      a.path = best;
      a.s = bestS;
      a.lateral = 0;
      a.dir = this.rng.next() < 0.5 ? 1 : -1;
    }
  }

  private dog(a: Agent, riders: readonly RiderView[]): void {
    const home = this.dogHomes[a.home]!;
    if (a.cooldown > 0) a.cooldown--;
    if (a.chasing >= 0) {
      const r = riders[a.chasing]!;
      const fromHome = Math.hypot(a.x - home.x, a.z - home.z);
      const toRider = Math.hypot(r.x - a.x, r.z - a.z);
      if (r.crashed || fromHome > DOG_LEASH || toRider > DOG_GIVE_UP) {
        a.chasing = -1;
        a.cooldown = DOG_COOLDOWN_TICKS;
        a.tx = home.x;
        a.tz = home.z;
      } else {
        // Run beside the rider, on the dog's side, barking: a hazard to swerve away from rather
        // than a dog thrown under the wheel.
        const speed = Math.hypot(r.vx, r.vz);
        let tx = r.x;
        let tz = r.z;
        if (speed > 0.5) {
          const fx = r.vx / speed;
          const fz = r.vz / speed;
          // Right of travel (fx, fz) is (-fz, fx); pick the side the dog is on.
          const side = Math.sign((a.x - r.x) * -fz + (a.z - r.z) * fx) || 1;
          tx += -fz * side * DOG_BESIDE + r.vx * 0.15;
          tz += fx * side * DOG_BESIDE + r.vz * 0.15;
        }
        this.moveToward(a, tx, tz, DOG_CHASE_SPEED);
        a.state = AGENT_STATE.RUN;
        a.y = 0;
        return;
      }
    }
    if (a.cooldown === 0 && a.state !== AGENT_STATE.FLINCH) {
      for (let i = 0; i < riders.length; i++) {
        const r = riders[i]!;
        if (r.crashed || Math.hypot(r.vx, r.vz) < 4) continue;
        if ((r.x - a.x) ** 2 + (r.z - a.z) ** 2 < DOG_NOTICE * DOG_NOTICE) {
          a.chasing = i;
          return;
        }
      }
    }
    const atTarget = Math.hypot(a.tx - a.x, a.tz - a.z) < 0.2;
    if (a.state === AGENT_STATE.IDLE || atTarget) {
      a.speed = 0;
      a.state = AGENT_STATE.IDLE;
      if (--a.timer > 0) return;
      const ang = this.rng.range(-Math.PI, Math.PI);
      const r = this.rng.range(0, DOG_WANDER);
      a.tx = home.x + Math.cos(ang) * r;
      a.tz = home.z + Math.sin(ang) * r;
      a.timer = Math.floor(this.rng.range(60, 300));
      a.state = AGENT_STATE.MOVE;
    }
    const far = Math.hypot(a.x - home.x, a.z - home.z) > DOG_WANDER + 0.5;
    this.moveToward(a, a.tx, a.tz, far ? DOG_RETURN_SPEED : KIND.dog.speed);
    a.state = far ? AGENT_STATE.RUN : AGENT_STATE.MOVE;
    a.y = far ? 0 : home.y;
  }

  /** Walk to a random spot in the plaza, stand a while, pick another. */
  private stroll(a: Agent): void {
    if (a.state === AGENT_STATE.IDLE) {
      a.speed = 0;
      if (--a.timer > 0) return;
      const p = this.pointInPlaza(a.home);
      a.tx = p.x;
      a.tz = p.z;
      a.state = AGENT_STATE.MOVE;
    }
    this.moveToward(a, a.tx, a.tz, a.pace);
    a.y = this.plazas[a.home]!.y;
    if (Math.hypot(a.tx - a.x, a.tz - a.z) < 0.3) {
      a.state = AGENT_STATE.IDLE;
      a.timer = Math.floor(this.rng.range(PLAZA_PAUSE_MIN_TICKS, PLAZA_PAUSE_MAX_TICKS));
    }
  }

  private cow(a: Agent): void {
    if (a.state === AGENT_STATE.IDLE) {
      a.speed = 0;
      if (--a.timer > 0) return;
      const p = this.pointInZone(a.home);
      a.tx = p.x;
      a.tz = p.z;
      a.state = AGENT_STATE.MOVE;
    }
    this.moveToward(a, a.tx, a.tz, KIND.cow.speed);
    if (Math.hypot(a.tx - a.x, a.tz - a.z) < 0.3) {
      a.state = AGENT_STATE.IDLE;
      a.timer = Math.floor(this.rng.range(COW_GRAZE_MIN_TICKS, COW_GRAZE_MAX_TICKS));
    }
  }

  private hit(a: Agent): void {
    if (isTraffic(a.kind) || a.kind === 'cow') {
      a.timer = 90;
      return;
    }
    a.state = AGENT_STATE.KNOCKED;
    a.timer = KNOCKED_TICKS;
    a.speed = 0;
    a.chasing = -1;
    a.collider.setEnabled(false);
  }

  // ---- helpers

  private placeOnPath(a: Agent, path: Path): void {
    const p = path.pointAt(a.s, this.scratch);
    const yaw = path.yawAt(a.s);
    // Right of travel for yaw θ is (cos θ, -sin θ).
    a.x = p.x + Math.cos(yaw) * a.lateral;
    a.y = p.y;
    a.z = p.z - Math.sin(yaw) * a.lateral;
    a.yaw = a.dir === 1 ? yaw : yaw + Math.PI;
  }

  private moveToward(a: Agent, tx: number, tz: number, speed: number): void {
    const dx = tx - a.x;
    const dz = tz - a.z;
    const d = Math.hypot(dx, dz);
    const step = Math.min(d, speed * SIM_DT);
    a.speed = d > 1e-3 ? speed : 0;
    if (d < 1e-3) return;
    a.x += (dx / d) * step;
    a.z += (dz / d) * step;
    const target = Math.atan2(-dx, -dz);
    let dy = target - a.yaw;
    dy = Math.atan2(Math.sin(dy), Math.cos(dy));
    a.yaw += Math.max(-0.15, Math.min(0.15, dy));
  }

  private pointInZone(zone: number): { x: number; y: number; z: number } {
    const z = this.cowZones[zone]!;
    const u = this.rng.range(-1, 1) * z.halfExtents[0];
    const v = this.rng.range(-1, 1) * z.halfExtents[1];
    // Zone axes: local x across, local -z along the yaw (yaw 0 faces -Z).
    const c = Math.cos(z.yaw);
    const s = Math.sin(z.yaw);
    return { x: z.center[0] + u * c - v * s, y: z.center[1], z: z.center[2] - u * s - v * c };
  }

  /** A random point inside plaza `i`'s outline (rejection sampling over its bounding box). */
  private pointInPlaza(i: number): { x: number; y: number; z: number } {
    const pl = this.plazas[i]!;
    let x = (pl.min[0] + pl.max[0]) / 2;
    let z = (pl.min[1] + pl.max[1]) / 2;
    for (let tries = 0; tries < 30; tries++) {
      const px = this.rng.range(pl.min[0], pl.max[0]);
      const pz = this.rng.range(pl.min[1], pl.max[1]);
      if (insidePolygon(pl.xz, px, pz)) {
        x = px;
        z = pz;
        break;
      }
    }
    return { x, y: pl.y, z };
  }

  private nearGrid(p: { x: number; z: number }, grid: readonly Vec3[], clearance: number): boolean {
    return grid.some((g) => (g[0] - p.x) ** 2 + (g[2] - p.z) ** 2 < clearance * clearance);
  }

  private nearAnyRider(a: Agent, riders: readonly RiderView[]): boolean {
    for (const r of riders) {
      if ((r.x - a.x) ** 2 + (r.z - a.z) ** 2 < ACTIVE_RADIUS * ACTIVE_RADIUS) return true;
    }
    return false;
  }

  /** Each rider's position along each lane (s, |lateral|, speed along the lane), NaN when off it. */
  private projectRiders(riders: readonly RiderView[]): void {
    if (
      this.riderOnLane.length !== this.lanes.length ||
      this.riderOnLane[0]?.length !== riders.length * 3
    ) {
      this.riderOnLane = this.lanes.map(() => new Float64Array(riders.length * 3));
    }
    this.lanes.forEach(({ path: lane }, l) => {
      const out = this.riderOnLane[l]!;
      riders.forEach((r, i) => {
        // At the rider's height: a rider on a bridge doesn't hold up the lane under it.
        const p = lane.project3(r.x, r.y, r.z, { maxRise: MAX_RISE });
        const on = Number.isFinite(p.distanceSq) && Math.abs(p.lateral) < LANE_HALF_WIDTH;
        const yaw = lane.yawAt(p.s);
        out[i * 3] = on ? p.s : NaN;
        out[i * 3 + 1] = Math.abs(p.lateral);
        out[i * 3 + 2] = on ? Math.max(0, -Math.sin(yaw) * r.vx - Math.cos(yaw) * r.vz) : 0;
      });
    });
  }

  private shuffle<T>(list: T[]): T[] {
    for (let i = list.length - 1; i > 0; i--) {
      const j = Math.floor(this.rng.next() * (i + 1));
      [list[i], list[j]] = [list[j]!, list[i]!];
    }
    return list;
  }
}

/** Even-odd test of (x, z) against a polygon given as [x0, z0, x1, z1, ...]. */
function insidePolygon(xz: readonly number[], x: number, z: number): boolean {
  let inside = false;
  const n = xz.length / 2;
  for (let i = 0, j = n - 1; i < n; j = i++) {
    const xi = xz[2 * i]!;
    const zi = xz[2 * i + 1]!;
    const xj = xz[2 * j]!;
    const zj = xz[2 * j + 1]!;
    if (zi > z !== zj > z && x < ((xj - xi) * (z - zi)) / (zj - zi) + xi) inside = !inside;
  }
  return inside;
}
