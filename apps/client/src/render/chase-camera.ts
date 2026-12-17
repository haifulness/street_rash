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

const forward = new Vector3();
const look = new Vector3();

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

  constructor(private readonly camera: PerspectiveCamera) {}

  /** Jump straight behind the target next update (e.g. after a respawn). */
  snap(): void {
    this.initialized = false;
  }

  update(target: Object3D, speed: number, nitro: boolean, dt: number): void {
    forward.set(0, 0, -1).applyQuaternion(target.quaternion).setY(0);
    if (forward.lengthSq() < 1e-6) forward.copy(this.heading);
    forward.normalize();

    if (!this.initialized) {
      this.heading.copy(forward);
      this.height = target.position.y;
      this.initialized = true;
    } else {
      this.heading.lerp(forward, 1 - Math.exp(-HEADING_RATE * dt)).normalize();
      this.height += (target.position.y - this.height) * (1 - Math.exp(-HEIGHT_RATE * dt));
    }

    const t = Math.min(1, Math.max(0, Math.abs(speed) / FOV_FULL_SPEED));
    const distance = DISTANCE + SPEED_DISTANCE * t;
    this.camera.position.copy(target.position).addScaledVector(this.heading, -distance);
    this.camera.position.y = this.height + HEIGHT;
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
