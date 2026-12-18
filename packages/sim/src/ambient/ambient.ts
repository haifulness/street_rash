import RAPIER from '@dimforge/rapier3d-compat';
import { SIM_DT } from '@street-rash/shared';
import { Path, type TrackMeta, type Vec3 } from '@street-rash/track-format';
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
const KNOCKED_TICKS = 150;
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

/** Agents never start nearer than this to a starting-grid slot (traffic: along the road too). */
const GRID_CLEARANCE = 8;
const GRID_CLEARANCE_TRAFFIC = 30;

type Mode = 'path' | 'cross' | 'free';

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
  private readonly lanes: Path[];
  private readonly laneSpeed: number[];
  private readonly sidewalks: Path[];
  private readonly crossings: Crossing[];
  private readonly dogHomes: { x: number; y: number; z: number; yaw: number }[];
  private readonly cowZones: TrackMeta['cowZones'];
  /** Per lane: each rider's [s, |lateral|] this tick (NaN when off the lane). */
  private riderOnLane: Float64Array[] = [];
  private readonly scratch = { x: 0, y: 0, z: 0 };

  constructor(
    private readonly world: RAPIER.World,
    track: TrackMeta,
    private readonly rng: Rng,
  ) {
    this.lanes = track.lanes.map((l) => new Path(l.points, true));
    this.laneSpeed = track.lanes.map((l) => l.speedLimit);
    this.sidewalks = track.sidewalks.map((w) => new Path(w.points, w.closed));
    this.crossings = track.crossings.map((c) => this.makeCrossing(c.a, c.b));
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
    if (this.sidewalks.length) {
      for (let i = 0; i < counts.pedestrians; i++) this.spawnWalker('pedestrian', grid);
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

  /** Whether `collider` belongs to an agent. */
  owns(collider: RAPIER.Collider): boolean {
    return this.agents.some((a) => a.collider.handle === collider.handle);
  }

  /** Move every active agent; call before the physics step. */
  update(riders: readonly RiderView[]): void {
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
  contacts(riderColliders: readonly RAPIER.Collider[], riders: readonly RiderView[]): AgentContact[] {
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
    };
    this.agents.push(agent);
    return agent;
  }

  private spawnTraffic(kinds: AgentKind[], grid: readonly Vec3[]): void {
    if (!this.lanes.length) return;
    const perLane: AgentKind[][] = this.lanes.map(() => []);
    kinds.forEach((k, i) => perLane[i % this.lanes.length]!.push(k));
    perLane.forEach((list, lane) => {
      const path = this.lanes[lane]!;
      const spacing = path.length / Math.max(list.length, 1);
      list.forEach((kind, i) => {
        let s = (i + this.rng.range(0, 0.5)) * spacing;
        // Slide forward past the starting grid.
        for (let tries = 0; tries < 50 && this.nearGrid(path.pointAt(s), grid, GRID_CLEARANCE_TRAFFIC); tries++) {
          s += 5;
        }
        const p = path.pointAt(s);
        const a = this.create(kind, p.x, p.y, p.z, path.yawAt(s));
        a.mode = 'path';
        a.path = lane;
        a.s = path.wrap(s);
        a.pace = KIND[kind].speed * this.rng.range(0.92, 1.08);
        a.speed = this.laneSpeed[lane]! * a.pace * 0.5;
        this.placeOnPath(a, path);
      });
    });
  }

  private spawnWalker(kind: AgentKind, grid: readonly Vec3[]): void {
    const w = Math.floor(this.rng.next() * this.sidewalks.length);
    const path = this.sidewalks[w]!;
    let s = this.rng.range(0, path.length);
    for (let tries = 0; tries < 50 && this.nearGrid(path.pointAt(s), grid, GRID_CLEARANCE); tries++) s += 3;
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
    const lane = this.lanes[a.path]!;
    const v0 = this.laneSpeed[a.path]! * a.pace;
    const [gap, leaderSpeed] = this.gapAhead(a, lane);
    const dv = a.speed - leaderSpeed;
    const want =
      IDM_MIN_GAP + a.speed * IDM_HEADWAY + (a.speed * dv) / (2 * Math.sqrt(IDM_ACCEL * IDM_BRAKE));
    const accel = IDM_ACCEL * (1 - (a.speed / v0) ** 4 - (Math.max(want, 0) / Math.max(gap, 0.1)) ** 2);
    a.speed = Math.max(0, a.speed + Math.max(accel, -3 * IDM_BRAKE) * SIM_DT);
    if (a.timer > 0) {
      // Stopped after a collision.
      a.timer--;
      a.speed = 0;
    }
    a.s = lane.wrap(a.s + a.speed * SIM_DT);
    a.state = a.speed > 0.3 ? AGENT_STATE.MOVE : AGENT_STATE.IDLE;
    this.placeOnPath(a, lane);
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
    if (this.riderOnLane.length !== this.lanes.length || this.riderOnLane[0]?.length !== riders.length * 3) {
      this.riderOnLane = this.lanes.map(() => new Float64Array(riders.length * 3));
    }
    this.lanes.forEach((lane, l) => {
      const out = this.riderOnLane[l]!;
      riders.forEach((r, i) => {
        const p = lane.project(r.x, r.z);
        const on = Math.abs(p.lateral) < LANE_HALF_WIDTH;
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
