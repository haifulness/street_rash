import { Object3D, PerspectiveCamera, Vector3 } from 'three';

const BASE_FOV = 62;
const SPEED_FOV = 16; // extra degrees at FOV_FULL_SPEED
const NITRO_FOV = 8;
const FOV_FULL_SPEED = 55; // m/s
const DISTANCE = 5.5;
const SPEED_DISTANCE = 1.5; // extra metres at full speed
const HEIGHT = 2.2;
const LOOK_AHEAD = 6;
const HEADING_RATE = 5; // 1/s: how quickly the camera swings round behind a turning bike
const HEIGHT_RATE = 6; // 1/s: soaks up bumps and landings
const FOV_RATE = 3;
/** After pulling in for a wall, the camera eases back out at this rate, 1/s. */
const WALL_RELEASE_RATE = 2.5;
/** Eye point on the rider the camera must keep a clear line to, metres above the bike. */
const EYE_HEIGHT = 1.4;
/** Pulled in shorter than this, the camera rises over the rider: RISE_PER_METRE metres per metre short. */
const MIN_BOOM = 2.2;
const RISE_PER_METRE = 1.2;
const UP = new Vector3(0, 1, 0);
/**
 * In a lane narrower than this (wall to wall through the rider's eye, metres) the camera rides a
 * shorter boom, so it doesn't scrape the walls each time the bike swings.
 */
const NARROW_WIDTH = 6;
const NARROW_DISTANCE = 3.6;
/** Extra height in a narrow lane, metres: the camera looks down the lane over the rider's head. */
const NARROW_RISE = 0.45;
/** 1/s: how quickly the boom shortens and lengthens on entering and leaving a narrow lane. */
const NARROW_RATE = 2;

/**
 * Clear distance from a point along a unit direction before touching the level, up to `max`.
 * `Sim.clearDistance` with a fixed radius.
 */
export type WallProbe = (from: Vector3, dir: Vector3, max: number) => number;

const forward = new Vector3();
const look = new Vector3();
const eye = new Vector3();
const toCamera = new Vector3();
const side = new Vector3();

/**
 * Third-person camera behind the bike. Position is locked to the bike so it never trails at speed;
 * only the heading (swing into turns) and height (bumps, jumps) are smoothed. Ignores lean and
 * pitch, and widens the field of view with speed and nitro.
 */
export class ChaseCamera {
  private readonly heading = new Vector3(0, 0, -1);
  private height = 0;
  private fov = BASE_FOV;
  private initialized = false;
  /** Current boom length after pulling in for walls. */
  private boom = DISTANCE;
  /** 0 on an open street, 1 between close walls: blends the boom towards NARROW_DISTANCE. */
  private narrow = 0;

  constructor(
    private readonly camera: PerspectiveCamera,
    /** Without a probe the camera ignores walls. */
    private readonly probe?: WallProbe,
  ) {}

  /** Jump straight behind the target next update (e.g. after a respawn). */
  snap(): void {
    this.initialized = false;
  }

  update(target: Object3D, speed: number, nitro: boolean, dt: number): void {
    forward.set(0, 0, -1).applyQuaternion(target.quaternion).setY(0);
    if (forward.lengthSq() < 1e-6) forward.copy(this.heading);
    forward.normalize();

    const first = !this.initialized;
    if (first) {
      this.heading.copy(forward);
      this.height = target.position.y;
      this.initialized = true;
    } else {
      this.heading.lerp(forward, 1 - Math.exp(-HEADING_RATE * dt)).normalize();
      this.height += (target.position.y - this.height) * (1 - Math.exp(-HEIGHT_RATE * dt));
    }

    const t = Math.min(1, Math.max(0, Math.abs(speed) / FOV_FULL_SPEED));
    // Ideal spot behind the bike, then pulled in along the line from the rider so no wall sits
    // between: in at once, back out gently.
    eye.copy(target.position);
    eye.y = this.height + EYE_HEIGHT;
    if (this.probe) {
      side.set(-this.heading.z, 0, this.heading.x);
      const width =
        this.probe(eye, side, NARROW_WIDTH) + this.probe(eye, side.negate(), NARROW_WIDTH);
      const want = width < NARROW_WIDTH ? 1 : 0;
      this.narrow = first ? want : this.narrow + (want - this.narrow) * (1 - Math.exp(-NARROW_RATE * dt));
    }
    const open = DISTANCE + SPEED_DISTANCE * t;
    const distance = open + (Math.min(open, NARROW_DISTANCE) - open) * this.narrow;
    toCamera.copy(this.heading).multiplyScalar(-distance);
    toCamera.y = HEIGHT + NARROW_RISE * this.narrow - EYE_HEIGHT;
    const want = toCamera.length();
    toCamera.divideScalar(want);
    const clear = this.probe ? this.probe(eye, toCamera, want) : want;
    if (first || clear < this.boom || dt === 0) this.boom = Math.min(clear, want);
    else this.boom += (Math.min(clear, want) - this.boom) * (1 - Math.exp(-WALL_RELEASE_RATE * dt));
    this.camera.position.copy(eye).addScaledVector(toCamera, this.boom);
    // Backed against a wall there is no room behind: rise above the rider instead and look down past
    // them, rather than ending up inside their head.
    if (this.boom < MIN_BOOM) {
      const want = (MIN_BOOM - this.boom) * RISE_PER_METRE;
      const room = this.probe ? this.probe(this.camera.position, UP, want) : want;
      this.camera.position.y += Math.max(0, room - 0.2);
    }
    look.copy(target.position).addScaledVector(this.heading, LOOK_AHEAD);
    look.y = this.height + 0.8;
    this.camera.lookAt(look);

    const targetFov = BASE_FOV + SPEED_FOV * t + (nitro ? NITRO_FOV : 0);
    this.fov += (targetFov - this.fov) * (1 - Math.exp(-FOV_RATE * dt));
    if (Math.abs(this.camera.fov - this.fov) > 0.01) {
      this.camera.fov = this.fov;
      this.camera.updateProjectionMatrix();
    }
  }
}
