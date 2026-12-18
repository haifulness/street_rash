import {
  InstancedMesh,
  Matrix4,
  MeshStandardMaterial,
  Quaternion,
  TorusGeometry,
  Vector3,
} from 'three';

/**
 * Links in the swinging length of chain, and the distance between their centres, metres: 0.55 m, the
 * same reach as every other weapon (TIP in assets/blender/generators/weapons.py).
 */
const LINKS = 11;
const PITCH = 0.05;
/** Constraint passes per step: more is a stiffer, less stretchy chain. */
const ITERATIONS = 8;
const GRAVITY = -9.8;
/** Fraction of velocity kept per 1/60 s: air drag, so it settles rather than swinging forever. */
const DAMPING = 0.985;
/** The hand moving further than this in one frame (a remount or a reset) re-lays the chain. */
const TELEPORT = 2.5;

const steel = new MeshStandardMaterial({ color: 0x8d9096, metalness: 1, roughness: 0.32 });
/** One oval link, its long axis along local Y. */
const linkGeometry = new TorusGeometry(0.02, 0.0065, 5, 10).scale(1, 1.55, 1);

const up = new Vector3(0, 1, 0);
const v = new Vector3();
const dir = new Vector3();
const q = new Quaternion();
const roll = new Quaternion().setFromAxisAngle(up, Math.PI / 2);
const m = new Matrix4();
const one = new Vector3(1, 1, 1);

/**
 * A loose steel chain (its mesh belongs in the scene itself: the link matrices are world space) hanging from the fist: a string of points under gravity (Verlet), the first pinned
 * to the hand, kept a link's length apart; drawn as alternating oval links. It trails behind a swing,
 * whips out as the arm comes round and drapes when the rider is still. World space, so it lags the hand
 * the way a real chain does.
 */
export class ChainRope {
  readonly mesh: InstancedMesh;
  private readonly pts: Vector3[] = [];
  private readonly prev: Vector3[] = [];
  private laid = false;

  constructor() {
    this.mesh = new InstancedMesh(linkGeometry, steel, LINKS);
    this.mesh.frustumCulled = false;
    this.mesh.castShadow = true;
    for (let i = 0; i <= LINKS; i++) {
      this.pts.push(new Vector3());
      this.prev.push(new Vector3());
    }
  }

  /**
   * Advance by `dt` with the chain held at `grip` (world space), hanging out along `along` when it is
   * first laid. Call after the rider's pose has been applied and their world matrices updated.
   */
  /**
   * `taut` (0..1) pulls the chain out straight along `along`, as the speed of a swing does: at 1 (the
   * strike) it is a straight line at full length, so it reaches as far as any other weapon.
   */
  step(dt: number, grip: Vector3, along: Vector3, taut = 0): void {
    if (!this.laid || this.pts[0]!.distanceTo(grip) > TELEPORT) this.lay(grip, along);
    if (dt > 0) {
      const h = Math.min(dt, 1 / 30);
      const keep = Math.pow(DAMPING, h * 60);
      for (let i = 1; i <= LINKS; i++) {
        const p = this.pts[i]!;
        const o = this.prev[i]!;
        v.subVectors(p, o).multiplyScalar(keep);
        o.copy(p);
        p.add(v);
        p.y += GRAVITY * h * h;
      }
    }
    this.pts[0]!.copy(grip);
    this.prev[0]!.copy(grip);
    if (taut > 0) {
      dir.copy(along).normalize();
      const pull = Math.min(1, taut * taut * 0.6);
      for (let i = 1; i <= LINKS; i++) {
        v.copy(grip).addScaledVector(dir, i * PITCH);
        this.pts[i]!.lerp(v, pull);
      }
    }
    for (let k = 0; k < ITERATIONS; k++) {
      for (let i = 0; i < LINKS; i++) {
        const a = this.pts[i]!;
        const b = this.pts[i + 1]!;
        dir.subVectors(b, a);
        const len = dir.length() || 1e-6;
        const fix = (len - PITCH) / len;
        // The pinned end does not move.
        if (i === 0) b.addScaledVector(dir, -fix);
        else {
          a.addScaledVector(dir, fix / 2);
          b.addScaledVector(dir, -fix / 2);
        }
      }
    }
    this.draw();
  }

  private lay(grip: Vector3, along: Vector3): void {
    dir.copy(along).normalize();
    for (let i = 0; i <= LINKS; i++) {
      this.pts[i]!.copy(grip).addScaledVector(dir, i * PITCH);
      this.prev[i]!.copy(this.pts[i]!);
    }
    this.laid = true;
  }

  /** Link i sits between points i and i+1, turned along the chain, every other one rolled a quarter turn. */
  private draw(): void {
    for (let i = 0; i < LINKS; i++) {
      const a = this.pts[i]!;
      const b = this.pts[i + 1]!;
      dir.subVectors(b, a).normalize();
      q.setFromUnitVectors(up, dir);
      if (i % 2) q.multiply(roll);
      v.addVectors(a, b).multiplyScalar(0.5);
      this.mesh.setMatrixAt(i, m.compose(v, q, one));
    }
    this.mesh.instanceMatrix.needsUpdate = true;
  }
}
