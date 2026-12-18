import RAPIER from '@dimforge/rapier3d-compat';
import { SIM_DT, type BikeStats, type InputCommand } from '@street-rash/shared';
import {
  add,
  clamp,
  dot,
  LOCAL_FORWARD,
  LOCAL_RIGHT,
  normalize,
  projectOnPlane,
  rotate,
  scale,
  smoothing,
  v3,
  WORLD_UP,
  yawQuat,
  type V3,
} from '../vec';
import { detectCrash, SAFE_POINT_INTERVAL_TICKS, type CrashCause } from './crash';
import { Nitro } from './nitro';
import { headingOf, Recovery } from './recovery';
import { stabilize } from './stabilizer';
import { makeWheels, MOUNT_Y, updateWheel, type Wheel } from './suspension';

/**
 * Chassis collider: the bike and rider body, used for hitting walls, traffic and other riders.
 * It sits well above the wheels (≈ 35 cm ground clearance): ground, kerbs, bumps and ramp lips are
 * the wheels' job, and a low chassis snags their edges through predictive contacts at speed.
 */
const CHASSIS_HALF_WIDTH = 0.3;
const CHASSIS_HALF_HEIGHT = 0.4;
const CHASSIS_CENTER_Y = 0.25;
const CHASSIS_OVERHANG = 0.1;
/** Ticks a weapon shove is spread over. */
const SHOVE_TICKS = 6;
/** Seat height above the body origin, where a thrown rider leaves the bike. */
const SEAT_HEIGHT = 0.55;
const CHASSIS_ROUNDING = 0.08;
/** Centre of mass relative to the body origin, around engine height. */
const COM_OFFSET_Y = -0.05;
/** Metres of predictive contact: covers a step at well above any bike's nitro top speed. */
const SOFT_CCD_DISTANCE = 1.5;

const ROLLING_RESISTANCE = 0.8; // m/s², includes engine braking
const AIR_DRAG = 0.0004; // m/s² per (m/s)²
const REVERSE_ACCEL = 3; // m/s²
const REVERSE_MAX_SPEED = 4; // m/s
/** Below this forward speed, S switches from braking to reversing. */
const REVERSE_THRESHOLD = 0.5;
/** Steering needs some speed to bite; full authority from this speed up. */
const STEER_FULL_SPEED = 4;
/** High speed calms steering: authority / (1 + v² / this). */
const STEER_SPEED_SOFTEN = 1500;
/** Yaw rate may exceed what grip allows by this factor, so hard turns slide a little. */
const STEER_GRIP_OVERSHOOT = 1.2;
const STEER_RESPONSE = 10;

/** Lean limit, rad (≈ 30°): heavy street bikes never lie over on their side. */
const MAX_LEAN = 0.52;
/** Share of the balancing lean shown: riders hold the bike more upright and lean their weight instead. */
const LEAN_SHARE = 0.7;
/** How fast the lean follows, 1/s, for a bike of LEAN_REFERENCE_KG; heavier bikes roll in more slowly. */
const LEAN_RESPONSE = 4;
const LEAN_REFERENCE_KG = 150;
const MAX_FORK_ANGLE = 0.5;
const FORK_RESPONSE = 12;
const GRAVITY = 9.81;

/** Where parked bikes wait: well below anything on a course. */
const PARK_POSITION = v3(0, -500, 0);

export type BikeEvent =
  | { type: 'nitroStart' }
  | { type: 'nitroEnd' }
  | { type: 'nitroReady' }
  | { type: 'crash'; cause: CrashCause }
  /** The rider is back on the bike after a crash. */
  | { type: 'remount' };

/** One rider's bike: a single dynamic body held up by two raycast wheels. */
export class Bike {
  readonly body: RAPIER.RigidBody;
  readonly collider: RAPIER.Collider;
  readonly wheels: [Wheel, Wheel];
  readonly nitro: Nitro;
  stats: BikeStats;

  /** True from a crash until the rider is back on the bike. */
  crashed = false;
  /** False while parked off the course (a police bike off duty): no physics, no contacts. */
  active = true;
  /** The knocked-off rider: thrown, getting up, walking back, lifting the bike, climbing on. */
  readonly recovery = new Recovery();
  /** Signed speed along the bike's heading, m/s. */
  forwardSpeed = 0;

  // Render-only state, read by the snapshot.
  lean = 0;
  forkAngle = 0;
  wheelAngle = 0;

  private velocityBeforeStep: V3 = v3();
  private shoveVelocity: V3 = v3();
  private shoveTicks = 0;
  private safePoint: { position: V3; yaw: number };
  private ticksSinceSafePoint = 0;

  constructor(world: RAPIER.World, stats: BikeStats, position: V3, yaw: number) {
    this.stats = { ...stats };
    this.wheels = makeWheels(stats);
    this.nitro = Nitro.fromSeconds(stats.nitroDurationSec, stats.nitroCooldownSec);
    this.safePoint = { position, yaw };

    this.body = world.createRigidBody(
      RAPIER.RigidBodyDesc.dynamic()
        .setTranslation(position.x, position.y, position.z)
        .setRotation(yawQuat(yaw))
        .setAngularDamping(1)
        // Predictive contacts stop fast bikes tunnelling through thin walls. Unlike hard CCD they also
        // remove the velocity into the wall, which crash detection relies on.
        .setSoftCcdPrediction(SOFT_CCD_DISTANCE)
        .setCanSleep(false),
    );
    const halfLength = stats.wheelbase / 2 + CHASSIS_OVERHANG;
    this.collider = world.createCollider(
      RAPIER.ColliderDesc.roundCuboid(
        CHASSIS_HALF_WIDTH - CHASSIS_ROUNDING,
        CHASSIS_HALF_HEIGHT - CHASSIS_ROUNDING,
        halfLength - CHASSIS_ROUNDING,
        CHASSIS_ROUNDING,
      )
        .setTranslation(0, CHASSIS_CENTER_Y, 0)
        .setFriction(0.5),
      this.body,
    );
    this.applyMass();
  }

  /** Spawn height that puts the wheels just above flat ground at full extension. */
  static spawnHeight(stats: BikeStats): number {
    return (
      -MOUNT_Y +
      stats.suspensionTravel +
      Math.max(stats.wheelRadiusFront, stats.wheelRadiusRear) +
      0.02
    );
  }

  /** Swap in new stats (upgrades, live tuning). Wheelbase and wheel size changes need a new bike. */
  setStats(stats: BikeStats): void {
    this.stats = { ...stats };
    this.nitro.configure(stats.nitroDurationSec, stats.nitroCooldownSec);
    this.applyMass();
  }

  get grounded(): boolean {
    return this.wheels[0].grounded || this.wheels[1].grounded;
  }

  /** Apply this tick's controls. Call before `world.step()`. */
  preStep(world: RAPIER.World, input: InputCommand, events: BikeEvent[]): void {
    if (this.crashed) {
      this.updateCrashed(world, input, events);
      return;
    }

    const nitroChange = this.nitro.update(input.nitro, true);
    if (nitroChange === 'started') events.push({ type: 'nitroStart' });
    if (nitroChange === 'ended') events.push({ type: 'nitroEnd' });
    if (nitroChange === 'ready') events.push({ type: 'nitroReady' });

    const pos = this.body.translation();
    const rot = this.body.rotation();
    const up = rotate(rot, WORLD_UP);
    for (const wheel of this.wheels)
      updateWheel(world, this.body, wheel, this.stats, pos, rot, up, SIM_DT);

    const groundNormal = this.groundNormal();
    const plane = groundNormal ?? WORLD_UP;
    const forward = normalize(
      projectOnPlane(rotate(rot, LOCAL_FORWARD), plane),
      rotate(rot, LOCAL_FORWARD),
    );
    const right = normalize(
      projectOnPlane(rotate(rot, LOCAL_RIGHT), plane),
      rotate(rot, LOCAL_RIGHT),
    );

    if (groundNormal) {
      this.drive(input, forward);
      this.applyGrip(right);
      this.steer(input, groundNormal);
    }
    this.applyShove();
    stabilize(this.body, up, forward, right, groundNormal, SIM_DT);

    this.velocityBeforeStep = this.body.linvel();
    this.forwardSpeed = dot(this.velocityBeforeStep, forward);
    this.updateVisuals(input);
    this.updateSafePoint(pos, forward);
  }

  /** Check the result of the physics step. Call after `world.step()`. */
  postStep(events: BikeEvent[]): void {
    if (this.crashed) return;
    const up = rotate(this.body.rotation(), WORLD_UP);
    const cause = detectCrash(
      this.velocityBeforeStep,
      this.body.linvel(),
      up,
      this.stats.crashSpeedLoss,
    );
    if (cause) this.crash(cause, events);
  }

  private applyMass(): void {
    const m = this.stats.massKg;
    const w = CHASSIS_HALF_WIDTH * 2;
    const h = CHASSIS_HALF_HEIGHT * 2;
    const l = this.stats.wheelbase + CHASSIS_OVERHANG * 2;
    this.collider.setMassProperties(
      m,
      { x: 0, y: COM_OFFSET_Y, z: 0 },
      {
        x: (m / 12) * (h * h + l * l),
        y: (m / 12) * (w * w + l * l),
        z: (m / 12) * (w * w + h * h),
      },
      { x: 0, y: 0, z: 0, w: 1 },
    );
  }

  /** Average normal under grounded wheels, or null when airborne. */
  private groundNormal(): V3 | null {
    const grounded = this.wheels.filter((w) => w.grounded);
    if (grounded.length === 0) return null;
    return normalize(grounded.reduce((sum, w) => add(sum, w.normal), v3()));
  }

  private applyShove(): void {
    if (this.shoveTicks <= 0) return;
    this.shoveTicks--;
    const v = this.shoveVelocity;
    const n = Math.hypot(v.x, v.z);
    if (n > 0) this.impulseAlong(v3(v.x / n, 0, v.z / n), n / SHOVE_TICKS);
  }

  private impulseAlong(direction: V3, deltaV: number): void {
    if (deltaV === 0) return;
    this.body.applyImpulse(scale(direction, deltaV * this.stats.massKg), true);
  }

  private drive(input: InputCommand, forward: V3): void {
    const s = this.stats;
    const v = dot(this.body.linvel(), forward);
    const boosting = this.nitro.active;
    const throttle = boosting ? 1 : input.throttle;
    let dv = 0;

    // Engine: only the rear wheel drives.
    if (this.wheels[1].grounded && throttle > 0) {
      const top = s.topSpeed + (boosting ? s.nitroTopSpeedBonus : 0);
      const accel = s.accel + (boosting ? s.nitroAccel : 0);
      const taper = v > 0 ? Math.max(0, 1 - (v / top) ** 2) : 1;
      dv += throttle * accel * taper * SIM_DT;
    }

    // Brake when rolling forward, reverse slowly when (nearly) stopped.
    if (input.brake > 0) {
      if (v > REVERSE_THRESHOLD) {
        dv -= Math.min(input.brake * s.brakeDecel * SIM_DT, v);
      } else if (throttle === 0) {
        dv -= Math.min(input.brake * REVERSE_ACCEL * SIM_DT, Math.max(0, v + REVERSE_MAX_SPEED));
      }
    }

    // Rolling resistance and air drag, never reversing the direction of travel.
    const drag = (ROLLING_RESISTANCE + AIR_DRAG * v * v) * SIM_DT;
    dv -= Math.sign(v) * Math.min(drag, Math.abs(v));

    this.impulseAlong(forward, dv);
  }

  /** Tyres resist sliding sideways up to the bike's grip; beyond that it slides. */
  private applyGrip(right: V3): void {
    const contact = this.wheels.filter((w) => w.grounded).length / 2;
    const maxDv = this.stats.grip * contact * SIM_DT;
    const lateral = dot(this.body.linvel(), right);
    this.impulseAlong(right, clamp(-lateral, -maxDv, maxDv));
  }

  private steer(input: InputCommand, normal: V3): void {
    const s = this.stats;
    const v = this.forwardSpeed;
    const speed = Math.abs(v);
    const authority =
      Math.min(1, speed / STEER_FULL_SPEED) / (1 + (speed * speed) / STEER_SPEED_SOFTEN);
    const gripLimit = speed > 0.1 ? (s.grip * STEER_GRIP_OVERSHOOT) / speed : Infinity;
    const rate = Math.min(s.turnRate * authority, gripLimit);
    // Positive steer (D) turns right = clockwise from above = negative yaw rate. Reversing flips it.
    const direction = v >= -0.1 ? 1 : -1;
    const target = -input.steer * rate * direction;

    const w = this.body.angvel();
    const current = dot(w, normal);
    this.body.setAngvel(
      add(w, scale(normal, (target - current) * smoothing(STEER_RESPONSE, SIM_DT))),
      true,
    );
  }

  private updateVisuals(input: InputCommand): void {
    const yawRate = dot(this.body.angvel(), WORLD_UP);
    // Lean that balances the turn: tan(lean) = v·ω / g. Positive lean = leaning right.
    const targetLean = this.grounded
      ? clamp(LEAN_SHARE * Math.atan2(-this.forwardSpeed * yawRate, GRAVITY), -MAX_LEAN, MAX_LEAN)
      : this.lean;
    const response = LEAN_RESPONSE * Math.sqrt(LEAN_REFERENCE_KG / this.stats.massKg);
    this.lean += (targetLean - this.lean) * smoothing(response, SIM_DT);
    const targetFork = (input.steer * MAX_FORK_ANGLE) / (1 + Math.abs(this.forwardSpeed) / 10);
    this.forkAngle += (targetFork - this.forkAngle) * smoothing(FORK_RESPONSE, SIM_DT);
    this.wheelAngle += (this.forwardSpeed / this.stats.wheelRadiusRear) * SIM_DT;
  }

  private updateSafePoint(pos: V3, forward: V3): void {
    this.ticksSinceSafePoint++;
    const bothGrounded = this.wheels[0].grounded && this.wheels[1].grounded;
    if (bothGrounded && this.ticksSinceSafePoint >= SAFE_POINT_INTERVAL_TICKS) {
      this.safePoint = {
        position: v3(pos.x, pos.y, pos.z),
        yaw: Math.atan2(-forward.x, -forward.z),
      };
      this.ticksSinceSafePoint = 0;
    }
  }

  /**
   * A sideways shove from a weapon hit: `velocity` (m/s, horizontal) is added over a few ticks, after
   * tyre grip, so the bike swerves and the grip pulls it straight again. It does not count as a crash.
   */
  shove(velocity: V3): void {
    this.shoveVelocity = velocity;
    this.shoveTicks = SHOVE_TICKS;
  }

  /**
   * Put the bike back on the road at `position` (ground level), upright, still and facing `yaw`:
   * for riders stuck or heading the wrong way. No effect while the rider is off the bike.
   */
  placeAt(position: V3, yaw: number): boolean {
    if (this.crashed) return false;
    const p = v3(position.x, position.y + Bike.spawnHeight(this.stats), position.z);
    this.body.setTranslation(p, true);
    this.body.setRotation(yawQuat(yaw), true);
    this.body.setLinvel(v3(), true);
    this.body.setAngvel(v3(), true);
    this.shoveTicks = 0;
    this.safePoint = { position: p, yaw };
    this.ticksSinceSafePoint = 0;
    return true;
  }

  /** Take the bike out of the world: far below the course, its body disabled. Riding bikes only. */
  park(): void {
    if (this.crashed || !this.active) return;
    this.placeAt(PARK_POSITION, 0);
    this.body.setEnabled(false);
    this.active = false;
    this.forwardSpeed = 0;
  }

  /** Bring a parked bike onto the course at `position`, heading `yaw` at `speed` m/s. */
  deploy(position: V3, yaw: number, speed: number): void {
    this.body.setEnabled(true);
    this.active = true;
    this.placeAt(position, yaw);
    this.body.setLinvel(v3(-Math.sin(yaw) * speed, 0, -Math.cos(yaw) * speed), true);
    this.forwardSpeed = speed;
  }

  /**
   * Keep `share` of the bike's horizontal speed: 0 stops it dead against something big met slowly,
   * just under 1 rides on through something small.
   */
  slow(share: number): void {
    if (this.crashed) return;
    const v = this.body.linvel();
    this.body.setLinvel(v3(v.x * share, v.y, v.z * share), true);
  }

  /** Bounce up at `speed` m/s: the bike riding over something it knocked down. */
  hop(speed: number): void {
    if (this.crashed) return;
    const v = this.body.linvel();
    this.body.setLinvel(v3(v.x, Math.max(v.y, 0) + speed, v.z), true);
  }

  /** Knock the rider off now (an ambient agent, or a weapon hit that took the last health). */
  knockOff(cause: CrashCause, events: BikeEvent[]): void {
    if (!this.crashed) this.crash(cause, events);
  }

  private crash(cause: CrashCause, events: BikeEvent[]): void {
    this.crashed = true;
    this.shoveTicks = 0;
    const t = this.body.translation();
    const rot = this.body.rotation();
    const seat = add(v3(t.x, t.y, t.z), rotate(rot, v3(0, SEAT_HEIGHT, 0)));
    this.recovery.start(seat, this.body.linvel(), headingOf(rot));
    // Riderless, the bike tumbles fast and spinning: full CCD keeps it out of the buildings. (While
    // riding, soft CCD is used instead so crash detection sees the speed into a wall.)
    this.body.enableCcd(true);
    if (this.nitro.cancel()) events.push({ type: 'nitroEnd' });
    for (const wheel of this.wheels) {
      wheel.grounded = false;
      wheel.compression = 0;
      wheel.rawCompression = 0;
    }
    events.push({ type: 'crash', cause });
  }

  private updateCrashed(world: RAPIER.World, input: InputCommand, events: BikeEvent[]): void {
    // Cooldown keeps running while down.
    const nitroChange = this.nitro.update(false, false);
    if (nitroChange === 'ready') events.push({ type: 'nitroReady' });
    this.forwardSpeed = 0;
    this.lean = 0;
    this.forkAngle = 0;
    const back = this.recovery.update(
      world,
      this.body,
      {
        yaw: this.safePoint.yaw,
        height: Bike.spawnHeight(this.stats),
        fallback: this.safePoint.position,
      },
      input,
    );
    // While the rider stands it up and climbs on, the bike goes where they put it.
    const held = this.recovery.bikePose();
    if (held) {
      this.body.setTranslation(held.position, true);
      this.body.setRotation(held.rotation, true);
      this.body.setLinvel(v3(), true);
      this.body.setAngvel(v3(), true);
    }
    if (!back) return;
    this.body.enableCcd(false);
    this.velocityBeforeStep = v3();
    this.crashed = false;
    this.ticksSinceSafePoint = 0;
    events.push({ type: 'remount' });
  }
}
