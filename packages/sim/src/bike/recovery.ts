import RAPIER from '@dimforge/rapier3d-compat';
import { SIM_DT, SIM_HZ, type InputCommand } from '@street-rash/shared';
import { add, LOCAL_FORWARD, rotate, v3, yawQuat, type Quat, type V3 } from '../vec';

/**
 * What a knocked-off rider is doing, from the crash until they ride again. The rider is thrown clear
 * of the bike, gets up, walks to wherever the bike came to rest, stands it up and climbs back on.
 */
export const RIDER_STATE = {
  RIDING: 0,
  /** Flying and sliding along the ground after the crash. */
  THROWN: 1,
  /** Lying still for a moment. */
  DOWN: 2,
  /** Getting up off the ground. */
  GETTING_UP: 3,
  /** Walking back to the bike. */
  WALKING: 4,
  /** Standing the bike back up. */
  LIFTING: 5,
  /** Climbing back on. */
  MOUNTING: 6,
} as const;
export type RiderState = (typeof RIDER_STATE)[keyof typeof RIDER_STATE];

const sec = (s: number) => Math.round(s * SIM_HZ);
/** Phase lengths. The thrown phase lasts until the rider stops sliding, at least this long. */
const THROWN_MIN = sec(0.8);
const THROWN_MAX = sec(3);
const DOWN = sec(0.6);
const GETTING_UP = sec(1.0);
const WALK_MAX = sec(4);
const LIFTING = sec(1.1);
const MOUNTING = sec(0.6);

/** Share of the bike's velocity the rider keeps when thrown, and the upward kick. */
const THROW_CARRY = 0.75;
const THROW_UP = 2.5;
const THROW_SIDE = 1.5;
/** A rider on foot hit by a bike: share of the bike's velocity they take, and the upward kick. */
const KNOCK_CARRY = 0.35;
const KNOCK_UP = 1.5;
const GRAVITY = 9.81;
/** Deceleration of a tumbling, sliding body on the road, m/s². */
const SLIDE_DECEL = 7;
const WALK_SPEED = 2.2;
/** The rider stands this far to the bike's left (where riders get on) to lift it and climb on. */
const BESIDE = 0.75;
/** Height above the rider's feet at which walls stop a sliding rider. */
const WALL_CHECK_HEIGHT = 0.4;
/** A rider walking under the player's control: forward and backward speeds (m/s) and turn rate (rad/s). */
/** The player runs back to the bike (W); bots walk. */
const CONTROLLED_WALK_SPEED = 5.5;
const CONTROLLED_BACK_SPEED = 1.4;
const CONTROLLED_TURN_RATE = 3.2;
/** A controlled rider can start lifting the bike from this close to it, metres. */
export const LIFT_REACH = 2.0;
/** A bike resting farther than this from the last good riding spot has left the course: recover there. */
const LOST_DISTANCE = 30;

export interface RecoveryBikeTarget {
  position: V3;
  rotation: Quat;
}

/**
 * The rider's half of a crash, deterministic and independent of the renderer. The bike body keeps
 * simulating on its own until the rider reaches it; the controller then holds it to `bikePose()`.
 */
export class Recovery {
  state: RiderState = RIDER_STATE.RIDING;
  /** Ticks spent in the current state. */
  ticks = 0;
  /** Rider position (feet) and heading while off the bike. */
  readonly position: V3 = v3();
  yaw = 0;
  private readonly velocity: V3 = v3();
  private grounded = false;
  /**
   * When set, the rider walks only as the input says (W/S walk, A/D turn) and stands the bike up when
   * the swing button is pressed within reach; otherwise they walk straight back on their own.
   */
  controlled = false;
  /** A controlled rider is close enough to the bike to lift it. */
  canLift = false;
  /** Bike pose at the start of the lift, and where the lift ends. */
  private liftFrom: RecoveryBikeTarget = { position: v3(), rotation: { x: 0, y: 0, z: 0, w: 1 } };
  private liftTo: RecoveryBikeTarget = { position: v3(), rotation: { x: 0, y: 0, z: 0, w: 1 } };

  get active(): boolean {
    return this.state !== RIDER_STATE.RIDING;
  }

  /** 0..1 progress through the current state, for animation. */
  get phase(): number {
    const length =
      this.state === RIDER_STATE.DOWN
        ? DOWN
        : this.state === RIDER_STATE.GETTING_UP
          ? GETTING_UP
          : this.state === RIDER_STATE.LIFTING
            ? LIFTING
            : this.state === RIDER_STATE.MOUNTING
              ? MOUNTING
              : this.state === RIDER_STATE.THROWN
                ? THROWN_MAX
                : WALK_MAX;
    return Math.min(1, this.ticks / length);
  }

  /** Rough 0..1 progress of the whole recovery, for the HUD. */
  get progress(): number {
    return this.active ? (this.state - 1 + this.phase) / 6 : 1;
  }

  /** Throw the rider off a bike at `seat` moving at `velocity`, heading `yaw`. */
  start(seat: V3, velocity: V3, yaw: number): void {
    this.state = RIDER_STATE.THROWN;
    this.ticks = 0;
    Object.assign(this.position, seat);
    // Off over the bike's left side as well, so even a slow fall lands the rider clear of the bike.
    // Left of travel for yaw θ is (-cos θ, sin θ).
    Object.assign(
      this.velocity,
      v3(
        velocity.x * THROW_CARRY - Math.cos(yaw) * THROW_SIDE,
        THROW_UP,
        velocity.z * THROW_CARRY + Math.sin(yaw) * THROW_SIDE,
      ),
    );
    this.yaw = yaw;
    this.grounded = false;
  }

  /**
   * A bike ran into the rider on foot: down they go again, pushed along at `velocity`. Only while
   * getting up or walking; lying down, lifting or mounting riders are left alone.
   */
  knock(velocity: V3): boolean {
    if (this.state !== RIDER_STATE.GETTING_UP && this.state !== RIDER_STATE.WALKING) return false;
    this.enter(RIDER_STATE.THROWN);
    Object.assign(this.velocity, v3(velocity.x * KNOCK_CARRY, KNOCK_UP, velocity.z * KNOCK_CARRY));
    this.grounded = false;
    return true;
  }

  /**
   * Advance one tick. `bike` is the bike's current pose; `ride` is the heading and height the bike
   * should have once stood up (the last good riding direction). Returns true when the rider is back on.
   */
  update(
    world: RAPIER.World,
    bikeBody: RAPIER.RigidBody,
    ride: { yaw: number; height: number; fallback: V3 },
    input?: InputCommand,
  ): boolean {
    this.ticks++;
    this.canLift = false;
    switch (this.state) {
      case RIDER_STATE.THROWN: {
        this.fly(world, bikeBody);
        const still = this.grounded && Math.hypot(this.velocity.x, this.velocity.z) < 0.3;
        if ((still && this.ticks >= THROWN_MIN) || this.ticks >= THROWN_MAX)
          this.enter(RIDER_STATE.DOWN);
        break;
      }
      case RIDER_STATE.DOWN:
        if (this.ticks >= DOWN) this.enter(RIDER_STATE.GETTING_UP);
        break;
      case RIDER_STATE.GETTING_UP:
        if (this.ticks >= GETTING_UP) this.enter(RIDER_STATE.WALKING);
        break;
      case RIDER_STATE.WALKING: {
        const target = this.besideBike(world, bikeBody, ride);
        if (this.controlled) {
          this.walkControlled(world, bikeBody, ride, target, input);
          break;
        }
        const dx = target.x - this.position.x;
        const dz = target.z - this.position.z;
        const d = Math.hypot(dx, dz);
        if (d > 0.05) this.yaw = Math.atan2(-dx, -dz);
        const step = WALK_SPEED * SIM_DT;
        if (d <= step || this.ticks >= WALK_MAX) {
          // Arrived (or stuck behind something: step the rest of the way).
          Object.assign(this.position, target);
          this.startLift(world, bikeBody, ride);
        } else {
          this.position.x += (dx / d) * step;
          this.position.z += (dz / d) * step;
          this.position.y = groundHeight(world, this.position, bikeBody) ?? this.position.y;
        }
        break;
      }
      case RIDER_STATE.LIFTING:
        this.yaw = ride.yaw;
        if (this.ticks >= LIFTING) this.enter(RIDER_STATE.MOUNTING);
        break;
      case RIDER_STATE.MOUNTING:
        if (this.ticks >= MOUNTING) {
          this.enter(RIDER_STATE.RIDING);
          return true;
        }
        break;
    }
    return false;
  }

  /** One tick of walking under the player's control. */
  private walkControlled(
    world: RAPIER.World,
    bikeBody: RAPIER.RigidBody,
    ride: { yaw: number; height: number; fallback: V3 },
    target: V3,
    input: InputCommand | undefined,
  ): void {
    const throttle = input?.throttle ?? 0;
    const brake = input?.brake ?? 0;
    // Positive steer turns right; positive yaw turns left.
    this.yaw -= (input?.steer ?? 0) * CONTROLLED_TURN_RATE * SIM_DT;
    const speed = throttle * CONTROLLED_WALK_SPEED - brake * CONTROLLED_BACK_SPEED;
    // Forward for yaw θ is (-sin θ, -cos θ).
    const step = speed * SIM_DT;
    if (Math.abs(step) > 1e-6) {
      const dir = v3(
        -Math.sin(this.yaw) * Math.sign(step),
        0,
        -Math.cos(this.yaw) * Math.sign(step),
      );
      const p = this.position;
      const from = v3(p.x, p.y + WALL_CHECK_HEIGHT, p.z);
      const hit = world.castRay(
        new RAPIER.Ray(from, dir),
        Math.abs(step) + 0.3,
        true,
        RAPIER.QueryFilterFlags.EXCLUDE_SENSORS,
        undefined,
        undefined,
        bikeBody,
      );
      if (!hit) {
        p.x += dir.x * Math.abs(step);
        p.z += dir.z * Math.abs(step);
        p.y = groundHeight(world, p, bikeBody) ?? p.y;
      }
    }
    const t = bikeBody.translation();
    this.canLift = Math.hypot(t.x - this.position.x, t.z - this.position.z) < LIFT_REACH;
    if (this.canLift && input?.swing) {
      Object.assign(this.position, target);
      this.startLift(world, bikeBody, ride);
    }
  }

  /** Where the bike is held while the rider lifts and mounts it (null while it moves freely). */
  bikePose(): RecoveryBikeTarget | null {
    if (this.state === RIDER_STATE.LIFTING) {
      // Ease in and out: the rider heaves the bike up, then settles it.
      const t = smoothstep(Math.min(1, this.ticks / LIFTING));
      return {
        position: lerp3(this.liftFrom.position, this.liftTo.position, t),
        rotation: slerp(this.liftFrom.rotation, this.liftTo.rotation, t),
      };
    }
    if (this.state === RIDER_STATE.MOUNTING) return this.liftTo;
    return null;
  }

  private enter(state: RiderState): void {
    this.state = state;
    this.ticks = 0;
  }

  private startLift(
    world: RAPIER.World,
    bikeBody: RAPIER.RigidBody,
    ride: { yaw: number; height: number; fallback: V3 },
  ): void {
    const t = bikeBody.translation();
    const r = bikeBody.rotation();
    this.liftFrom = { position: v3(t.x, t.y, t.z), rotation: { x: r.x, y: r.y, z: r.z, w: r.w } };
    const ground = groundHeight(world, v3(t.x, t.y, t.z), bikeBody) ?? t.y;
    this.liftTo = { position: v3(t.x, ground + ride.height, t.z), rotation: yawQuat(ride.yaw) };
    this.yaw = ride.yaw;
    this.enter(RIDER_STATE.LIFTING);
  }

  /** The spot to the left of the bike (as it will stand), or the fallback if the bike is lost. */
  private besideBike(
    world: RAPIER.World,
    bikeBody: RAPIER.RigidBody,
    ride: { yaw: number; fallback: V3 },
  ): V3 {
    const t = bikeBody.translation();
    let base = v3(t.x, this.position.y, t.z);
    const lost =
      Math.hypot(t.x - ride.fallback.x, t.z - ride.fallback.z) > LOST_DISTANCE ||
      t.y < ride.fallback.y - 10 ||
      insideSolid(world, t);
    if (lost) {
      // The bike went somewhere the rider can't follow: it is brought back to the last good spot.
      bikeBody.setTranslation(ride.fallback, true);
      bikeBody.setRotation(yawQuat(ride.yaw), true);
      bikeBody.setLinvel(v3(), true);
      bikeBody.setAngvel(v3(), true);
      base = v3(ride.fallback.x, this.position.y, ride.fallback.z);
    }
    // Left of travel for yaw θ is (-cos θ, sin θ).
    return v3(base.x - Math.cos(ride.yaw) * BESIDE, base.y, base.z + Math.sin(ride.yaw) * BESIDE);
  }

  private fly(world: RAPIER.World, bikeBody: RAPIER.RigidBody): void {
    const v = this.velocity;
    const p = this.position;
    if (!this.grounded) v.y -= GRAVITY * SIM_DT;
    else {
      // Tumbling to a stop.
      const speed = Math.hypot(v.x, v.z);
      const slowed = Math.max(0, speed - SLIDE_DECEL * SIM_DT);
      const k = speed > 1e-6 ? slowed / speed : 0;
      v.x *= k;
      v.z *= k;
      v.y = 0;
    }
    // Walls and parked things stop the rider.
    const horizontal = Math.hypot(v.x, v.z) * SIM_DT;
    if (horizontal > 1e-6) {
      const dir = { x: v.x / Math.hypot(v.x, v.z), y: 0, z: v.z / Math.hypot(v.x, v.z) };
      const from = v3(p.x, p.y + WALL_CHECK_HEIGHT, p.z);
      const hit = world.castRay(
        new RAPIER.Ray(from, dir),
        horizontal + 0.3,
        true,
        RAPIER.QueryFilterFlags.EXCLUDE_SENSORS,
        undefined,
        undefined,
        bikeBody,
      );
      if (hit) {
        v.x = 0;
        v.z = 0;
      }
    }
    p.x += v.x * SIM_DT;
    p.z += v.z * SIM_DT;
    const nextY = p.y + v.y * SIM_DT;
    const ground = groundHeight(world, v3(p.x, Math.max(p.y, nextY), p.z), bikeBody);
    if (ground !== null && nextY <= ground) {
      p.y = ground;
      this.grounded = true;
    } else {
      p.y = nextY;
      this.grounded = false;
    }
    // Keep facing the way the body is travelling.
    if (Math.hypot(v.x, v.z) > 0.5) this.yaw = Math.atan2(-v.x, -v.z);
  }
}

/** Height of the ground under `p` (searching from 1.5 m above it), ignoring the rider's own bike. */
/**
 * Whether a point is inside the level's solid geometry (a building block, a pole): a bike that came to
 * rest there, pushed through a wall while tumbling, can't be reached on foot.
 */
function insideSolid(world: RAPIER.World, p: V3): boolean {
  let inside = false;
  world.intersectionsWithPoint(
    p,
    () => {
      inside = true;
      return false; // one is enough
    },
    RAPIER.QueryFilterFlags.EXCLUDE_SENSORS |
      RAPIER.QueryFilterFlags.EXCLUDE_DYNAMIC |
      RAPIER.QueryFilterFlags.EXCLUDE_KINEMATIC,
  );
  return inside;
}

function groundHeight(world: RAPIER.World, p: V3, bikeBody: RAPIER.RigidBody): number | null {
  const from = v3(p.x, p.y + 1.5, p.z);
  const hit = world.castRay(
    new RAPIER.Ray(from, v3(0, -1, 0)),
    6,
    true,
    RAPIER.QueryFilterFlags.EXCLUDE_SENSORS,
    undefined,
    undefined,
    bikeBody,
  );
  return hit ? from.y - hit.timeOfImpact : null;
}

/** Heading of a body rotation: yaw of its forward axis on the ground plane. */
export function headingOf(q: Quat): number {
  const f = rotate(q, LOCAL_FORWARD);
  return Math.atan2(-f.x, -f.z);
}

const smoothstep = (t: number) => t * t * (3 - 2 * t);
const lerp3 = (a: V3, b: V3, t: number): V3 =>
  add(a, v3((b.x - a.x) * t, (b.y - a.y) * t, (b.z - a.z) * t));

function slerp(a: Quat, b: Quat, t: number): Quat {
  let bx = b.x;
  let by = b.y;
  let bz = b.z;
  let bw = b.w;
  let cos = a.x * bx + a.y * by + a.z * bz + a.w * bw;
  if (cos < 0) {
    cos = -cos;
    bx = -bx;
    by = -by;
    bz = -bz;
    bw = -bw;
  }
  let ka = 1 - t;
  let kb = t;
  if (cos < 0.9995) {
    const angle = Math.acos(cos);
    const s = Math.sin(angle);
    ka = Math.sin((1 - t) * angle) / s;
    kb = Math.sin(t * angle) / s;
  }
  const q = {
    x: a.x * ka + bx * kb,
    y: a.y * ka + by * kb,
    z: a.z * ka + bz * kb,
    w: a.w * ka + bw * kb,
  };
  const n = Math.hypot(q.x, q.y, q.z, q.w);
  return { x: q.x / n, y: q.y / n, z: q.z / n, w: q.w / n };
}
