import {
  BoxGeometry,
  Color,
  DynamicDrawUsage,
  InstancedMesh,
  Matrix4,
  MeshBasicMaterial,
  MeshStandardMaterial,
  Object3D,
  Quaternion,
  Vector3,
  type Camera,
} from 'three';

const GRAVITY = 9.81;
const MAX = 256;

interface Bit {
  pos: Vector3;
  vel: Vector3;
  spin: Vector3;
  rot: Quaternion;
  life: number;
  ttl: number;
  size: number;
}

/** A pool of small flying pieces drawn as one instanced mesh. Visual only: client randomness. */
class Burst {
  readonly mesh: InstancedMesh;
  private readonly bits: Bit[] = [];
  private readonly m = new Matrix4();
  private readonly s = new Vector3();
  private readonly q = new Quaternion();

  constructor(material: MeshBasicMaterial | MeshStandardMaterial, size: Vector3) {
    this.mesh = new InstancedMesh(new BoxGeometry(size.x, size.y, size.z), material, MAX);
    this.mesh.instanceMatrix.setUsage(DynamicDrawUsage);
    this.mesh.count = 0;
    this.mesh.frustumCulled = false;
  }

  emit(at: Vector3, count: number, speed: number, ttl: number, up: number): void {
    for (let i = 0; i < count && this.bits.length < MAX; i++) {
      const dir = new Vector3(
        Math.random() - 0.5,
        Math.random() * up,
        Math.random() - 0.5,
      ).normalize();
      this.bits.push({
        pos: at.clone(),
        vel: dir.multiplyScalar(speed * (0.4 + Math.random() * 0.6)),
        spin: new Vector3(Math.random(), Math.random(), Math.random()).multiplyScalar(20),
        rot: new Quaternion(),
        life: 0,
        ttl: ttl * (0.6 + Math.random() * 0.4),
        size: 0.6 + Math.random() * 0.8,
      });
    }
  }

  update(dt: number): void {
    let n = 0;
    for (let i = this.bits.length - 1; i >= 0; i--) {
      const b = this.bits[i]!;
      b.life += dt;
      if (b.life >= b.ttl) {
        this.bits.splice(i, 1);
        continue;
      }
      b.vel.y -= GRAVITY * dt;
      b.pos.addScaledVector(b.vel, dt);
      if (b.pos.y < 0.02 && b.vel.y < 0) {
        // Skitter along the road.
        b.vel.y *= -0.25;
        b.vel.x *= 0.6;
        b.vel.z *= 0.6;
      }
      this.q.setFromAxisAngle(this.s.copy(b.spin).normalize(), b.spin.length() * b.life);
      const fade = 1 - b.life / b.ttl;
      this.s.setScalar(b.size * fade);
      this.m.compose(b.pos, this.q, this.s);
      this.mesh.setMatrixAt(n++, this.m);
    }
    this.mesh.count = n;
    this.mesh.instanceMatrix.needsUpdate = true;
  }
}

/** Sparks and impact flecks for weapon hits, glass for a breaking bottle, and camera shake. */
export class HitFx {
  readonly root = new Object3D();
  private readonly sparks = new Burst(
    new MeshBasicMaterial({ color: new Color(1.0, 0.75, 0.35).multiplyScalar(6) }),
    new Vector3(0.012, 0.012, 0.06),
  );
  private readonly glass = new Burst(
    new MeshStandardMaterial({
      color: 0x1f5a2c,
      roughness: 0.05,
      metalness: 0.1,
      transparent: true,
      opacity: 0.8,
    }),
    new Vector3(0.025, 0.004, 0.03),
  );
  private shakeAmount = 0;
  private readonly offset = new Vector3();

  constructor() {
    this.root.name = 'hit-fx';
    this.root.add(this.sparks.mesh, this.glass.mesh);
  }

  hit(at: Vector3, damage: number): void {
    this.sparks.emit(at, Math.round(8 + damage * 0.6), 4 + damage * 0.08, 0.45, 1.2);
  }

  bottleBreak(at: Vector3): void {
    this.glass.emit(at, 40, 3.5, 1.2, 0.8);
  }

  /** Shake the camera; `amount` in metres, it settles in about half a second. */
  shake(amount: number): void {
    this.shakeAmount = Math.max(this.shakeAmount, amount);
  }

  /** Advance the pieces and nudge the camera (after the chase camera has placed it). */
  update(dt: number, camera: Camera): void {
    this.sparks.update(dt);
    this.glass.update(dt);
    if (this.shakeAmount > 0.001) {
      this.offset.set(Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5);
      camera.position.addScaledVector(this.offset, this.shakeAmount * 2);
      this.shakeAmount *= Math.exp(-dt * 9);
    }
  }
}
