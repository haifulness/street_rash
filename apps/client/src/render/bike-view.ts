import type { BikeModel, BikeStats } from '@street-rash/shared';
import { MOUNT_Y, SNAPSHOT, SNAPSHOT_STRIDE, type SimSnapshot } from '@street-rash/sim';
import {
  BoxGeometry,
  CylinderGeometry,
  Euler,
  Group,
  Mesh,
  MeshStandardMaterial,
  Quaternion,
  SphereGeometry,
  TorusGeometry,
  Vector3,
  type ColorRepresentation,
  type Material,
  type Object3D,
} from 'three';
import { DecalGeometry } from 'three/addons/geometries/DecalGeometry.js';
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js';
import { assetRoot, instantiate, LodSwitch } from './assets';
import { type Crew, crewTexture } from './crews';
import { Headlight } from './headlight';
import { applyInterpolatedPose, lerpField } from './interpolate';
import { RiderView, type RiderPose, type WeaponModels } from './rider-view';

const tyre = new MeshStandardMaterial({ color: 0x1b1b1b, roughness: 0.9 });
const metal = new MeshStandardMaterial({ color: 0x8a9099, roughness: 0.35, metalness: 0.8 });
const seatMat = new MeshStandardMaterial({ color: 0x222222, roughness: 0.8 });
const riderMat = new MeshStandardMaterial({ color: 0x2c3440, roughness: 0.8 });

/** Rider torso pitch forward (rad) per seat pose. */
const TORSO_PITCH = { upright: 0.15, sport_tuck: 0.75, cruiser: -0.1 } as const;

/** Share of suspension travel used at rest; the model's wheels sit there in its rest pose. */
const REST_SAG = 0.4;

/** Optional Blender models; without `bike` the view is built from primitives. */
export interface BikeModels {
  bike?: GLTF | undefined;
  rider?: GLTF | undefined;
  /** Index into the rider model's `outfits` extra. */
  outfit?: number;
  /** Weapon models by weapon id. */
  weapons?: WeaponModels;
  /** A police bike: a flashing red and blue light bar. */
  police?: boolean;
  /** The rider's crew: its badge goes on the rider and on both sides of the bike's tank. */
  crew?: Crew | undefined;
  /** The headlamp also casts real light (the player's bike only: lights cost every shader). */
  spotlight?: boolean;
}

/** Physics state a bike's moving parts follow. Angles in radians, compressions in metres. */
interface PartsPose {
  fork: number;
  spin: number;
  compressionFront: number;
  compressionRear: number;
}

interface BikeParts {
  /** Where the rider sits: the rider's origin goes here while riding. */
  readonly seat: Object3D;
  /** The headlamp's lens, when the model marks it. */
  readonly headlamp?: Object3D | undefined;
  pose(p: PartsPose): void;
  tick(dt: number, cameraDistance: number): void;
}

/**
 * A bike and rider following the physics body. Lean, fork steering, wheel spin and suspension are
 * visual only. Uses the Blender model when one is built for this bike, else a primitive placeholder.
 */
export class BikeView {
  readonly root = new Group();
  /** The rider, a separate object: on the seat while riding, on the ground after a crash. */
  readonly rider: RiderView | undefined;
  /** Rolls around the tyre contact line, so leaning looks like leaning, not tipping at the hip. */
  private readonly lean = new Group();
  private readonly parts: BikeParts;
  private readonly pose: PartsPose = { fork: 0, spin: 0, compressionFront: 0, compressionRear: 0 };
  private readonly worldPos = new Vector3();
  private readonly lights: PoliceLights | undefined;
  private readonly headlight: Headlight;
  private headlightOn = false;
  private readonly ridingPose: RiderPose = {
    state: 0,
    phase: 0,
    position: new Vector3(),
    yaw: 0,
    weapon: 0,
    swingPhase: 0,
    swingSide: 1,
    swingProgress: 1,
  };

  /** Extra visual lean from a blow (radians, positive right) and its rate. */
  private recoil = 0;
  private recoilRate = 0;
  constructor(
    private readonly index: number,
    stats: BikeStats,
    model: BikeModel,
    color: ColorRepresentation,
    models: BikeModels = {},
  ) {
    // Ground level in body space when the suspension sits at REST_SAG.
    const groundY =
      MOUNT_Y -
      stats.suspensionTravel * (1 - REST_SAG) -
      Math.max(stats.wheelRadiusFront, stats.wheelRadiusRear);
    this.root.add(this.lean);
    this.lean.position.y = groundY;
    this.parts = models.bike
      ? new ModelParts(this.lean, stats, model, color, models.bike, models.crew)
      : new PlaceholderParts(this.lean, groundY, stats, model, color, !models.rider);
    if (models.police) this.lights = new PoliceLights(this.lean, this.parts.seat);
    // The lamp in the leaning frame where the model's socket is (it doesn't turn with the bars).
    const lamp = new Vector3(0, 0.95, -0.85);
    if (this.parts.headlamp) {
      this.lean.updateWorldMatrix(true, true);
      this.lean.worldToLocal(this.parts.headlamp.getWorldPosition(lamp));
    }
    this.headlight = new Headlight(this.lean, lamp, models.spotlight ?? false);
    if (models.rider)
      this.rider = new RiderView(models.rider, models.outfit ?? 0, model.seatPose, models.weapons, models.crew);
  }

  /** The objects to add to the scene. */
  get objects(): Object3D[] {
    return this.rider ? [this.root, this.rider.root] : [this.root];
  }

  update(prev: SimSnapshot, curr: SimSnapshot, alpha: number): void {
    const i = this.index;
    // A parked police bike is off the course; on the tick it arrives there is nothing to blend from.
    const here = (s: SimSnapshot) => (s.riders[i * SNAPSHOT_STRIDE + SNAPSHOT.PRESENT] ?? 1) > 0.5;
    const present = here(prev) && here(curr);
    this.root.visible = present;
    if (this.rider) this.rider.root.visible = present;
    if (!present) return;
    applyInterpolatedPose(prev, curr, alpha, i, this.root);
    // Positive lean = right; rolling right about the forward (-Z) axis is a negative Z rotation.
    this.lean.rotation.z = -(lerpField(prev, curr, alpha, i, SNAPSHOT.LEAN) + this.recoil);
    this.pose.fork = lerpField(prev, curr, alpha, i, SNAPSHOT.FORK);
    this.pose.spin = lerpField(prev, curr, alpha, i, SNAPSHOT.WHEEL_ANGLE);
    this.pose.compressionFront = lerpField(prev, curr, alpha, i, SNAPSHOT.COMPRESSION_FRONT);
    this.pose.compressionRear = lerpField(prev, curr, alpha, i, SNAPSHOT.COMPRESSION_REAR);
    this.parts.pose(this.pose);
    if (this.rider) {
      const o = (f: number) => lerpField(prev, curr, alpha, i, f);
      this.ridingPose.state = curr.riders[i * SNAPSHOT_STRIDE + SNAPSHOT.RIDER_STATE] ?? 0;
      this.ridingPose.phase =
        this.ridingPose.state === (prev.riders[i * SNAPSHOT_STRIDE + SNAPSHOT.RIDER_STATE] ?? 0)
          ? o(SNAPSHOT.RIDER_PHASE)
          : (curr.riders[i * SNAPSHOT_STRIDE + SNAPSHOT.RIDER_PHASE] ?? 0);
      this.ridingPose.position.set(
        o(SNAPSHOT.RIDER_POS),
        o(SNAPSHOT.RIDER_POS + 1),
        o(SNAPSHOT.RIDER_POS + 2),
      );
      const c = (f: number) => curr.riders[i * SNAPSHOT_STRIDE + f] ?? 0;
      this.ridingPose.yaw = c(SNAPSHOT.RIDER_YAW);
      this.ridingPose.weapon = c(SNAPSHOT.WEAPON);
      this.ridingPose.swingPhase = c(SNAPSHOT.SWING_PHASE);
      this.ridingPose.swingSide = c(SNAPSHOT.SWING_SIDE);
      // Blend within a swing; a new swing starts from its own first frame.
      this.ridingPose.swingProgress =
        o(SNAPSHOT.SWING_PROGRESS) <= c(SNAPSHOT.SWING_PROGRESS)
          ? o(SNAPSHOT.SWING_PROGRESS)
          : c(SNAPSHOT.SWING_PROGRESS);
    }
  }

  /**
   * Rocks the bike and rider on a blow: `roll` in radians of lean velocity, positive to the right. The
   * look only (the sim's shove moves the bike); it swings out and settles back in about a second.
   */
  knock(roll: number): void {
    this.recoilRate += roll;
  }

  /** Light the headlamp (in a tunnel); it fades on and off. */
  setHeadlight(on: boolean): void {
    this.headlightOn = on;
  }

  /** Per-frame work independent of the sim: rider animation and level of detail. */
  tick(dt: number, camera: Object3D): void {
    // Recoil: a damped spring on the extra lean.
    const step = Math.min(dt, 1 / 30);
    this.recoilRate += (-RECOIL_STIFFNESS * this.recoil - RECOIL_DAMPING * this.recoilRate) * step;
    this.recoil += this.recoilRate * step;
    this.root.getWorldPosition(this.worldPos);
    const distance = this.worldPos.distanceTo(camera.position);
    this.parts.tick(dt, distance);
    this.lights?.tick(dt);
    this.headlight.update(this.headlightOn && this.root.visible, dt);
    this.root.updateMatrixWorld(true);
    this.rider?.update(this.ridingPose, this.parts.seat, dt, distance);
  }
}

const Y = new Vector3(0, 1, 0);
const X = new Vector3(1, 0, 0);

/** Recoil spring on a blow: about 1.4 Hz, settled within a second. */
const RECOIL_STIFFNESS = 80;
const RECOIL_DAMPING = 7;

/** Strobe pattern: seconds per half cycle (red, then blue), each flashing twice. */
const STROBE_HALF_SEC = 0.36;

/**
 * Police light bar on a short mast behind the seat, and a blue strobe pair low at the front. Red
 * and blue alternate, each double-flashing, like a patrol bike's.
 */
class PoliceLights {
  private readonly red: MeshStandardMaterial;
  private readonly blue: MeshStandardMaterial;
  private time = 0;

  constructor(parent: Object3D, seat: Object3D) {
    const emissive = (color: number) =>
      new MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0, roughness: 0.3 });
    this.red = emissive(0xff1a1a);
    this.blue = emissive(0x1a4dff);
    const dark = new MeshStandardMaterial({ color: 0x111111, roughness: 0.5 });
    // `parent` has the ground at y = 0; lights sit relative to the seat.
    const at = new Vector3();
    seat.updateWorldMatrix(true, false);
    parent.updateWorldMatrix(true, false);
    parent.worldToLocal(seat.getWorldPosition(at));
    const bar = new Group();
    bar.position.set(0, at.y + 0.38, at.z + 0.42);
    const mast = new Mesh(new CylinderGeometry(0.012, 0.012, 0.36, 8), dark);
    mast.position.y = -0.18;
    const base = new Mesh(new BoxGeometry(0.34, 0.03, 0.07), dark);
    const left = new Mesh(new BoxGeometry(0.15, 0.06, 0.06), this.red);
    left.position.set(-0.085, 0.045, 0);
    const right = new Mesh(new BoxGeometry(0.15, 0.06, 0.06), this.blue);
    right.position.set(0.085, 0.045, 0);
    bar.add(mast, base, left, right);
    parent.add(bar);
    // Front strobes either side of the fork, below the headlamp.
    for (const x of [-0.12, 0.12]) {
      const strobe = new Mesh(new BoxGeometry(0.05, 0.035, 0.03), x < 0 ? this.red : this.blue);
      strobe.position.set(x, 0.72, at.z - 1.05);
      parent.add(strobe);
    }
  }

  tick(dt: number): void {
    this.time = (this.time + dt) % (STROBE_HALF_SEC * 2);
    const redHalf = this.time < STROBE_HALF_SEC;
    const t = (this.time % STROBE_HALF_SEC) / STROBE_HALF_SEC;
    // Two flashes in each half: on for 0-0.3 and 0.45-0.75.
    const on = t < 0.3 || (t > 0.45 && t < 0.75) ? 6 : 0;
    this.red.emissiveIntensity = redHalf ? on : 0;
    this.blue.emissiveIntensity = redHalf ? 0 : on;
  }
}

/** Drives the named nodes of a Blender bike (docs/art-guide.md) and seats the rider model on it. */
class ModelParts implements BikeParts {
  readonly headlamp: Object3D | undefined;
  private readonly fork: Object3D;
  private readonly forkLower: Object3D;
  private readonly swingarm: Object3D;
  private readonly wheelF: Object3D;
  private readonly wheelR: Object3D;
  private readonly rest: Record<'fork' | 'swingarm' | 'wheelF' | 'wheelR', Quaternion>;
  private readonly forkLowerRestY: number;
  private readonly cosRake: number;
  private readonly swingarmLength: number;
  private readonly restCompressionFront: number;
  private readonly restCompressionRear: number;
  private readonly frontSpinRatio: number;
  private readonly lods: LodSwitch[] = [];
  private readonly q = new Quaternion();
  readonly seat: Object3D;

  constructor(
    parent: Object3D,
    stats: BikeStats,
    model: BikeModel,
    color: ColorRepresentation,
    bikeGltf: GLTF,
    crew?: Crew,
  ) {
    const scene = instantiate(bikeGltf);
    const root = assetRoot(scene);
    parent.add(scene);
    const node = (name: string): Object3D => {
      const n = root.getObjectByName(name);
      if (!n) throw new Error(`${model.id}: model has no "${name}" node`);
      return n;
    };
    this.fork = node('fork');
    this.forkLower = node('fork_lower');
    this.swingarm = node('swingarm');
    this.wheelF = node('wheel_F');
    this.wheelR = node('wheel_R');
    this.rest = {
      fork: this.fork.quaternion.clone(),
      swingarm: this.swingarm.quaternion.clone(),
      wheelF: this.wheelF.quaternion.clone(),
      wheelR: this.wheelR.quaternion.clone(),
    };
    this.forkLowerRestY = this.forkLower.position.y;
    // The fork node's +Y is the steering axis, tilted back by the rake.
    this.cosRake = Math.cos(2 * Math.acos(Math.min(1, Math.abs(this.rest.fork.w))));
    this.swingarmLength = this.wheelR.position.length();
    const maxR = Math.max(stats.wheelRadiusFront, stats.wheelRadiusRear);
    const sag = stats.suspensionTravel * REST_SAG;
    this.restCompressionFront = sag + stats.wheelRadiusFront - maxR;
    this.restCompressionRear = sag + stats.wheelRadiusRear - maxR;
    this.frontSpinRatio = stats.wheelRadiusRear / stats.wheelRadiusFront;

    const paint = new MeshStandardMaterial();
    root.traverse((n) => {
      if (n.name.startsWith('upgrade_')) n.visible = false; // no upgrades fitted yet
      if (!(n instanceof Mesh)) return;
      n.castShadow = true;
      const mat = n.material as Material;
      if (mat.name === 'M_paint' && mat instanceof MeshStandardMaterial) {
        paint.copy(mat);
        paint.color.set(color);
        n.material = paint;
      }
    });
    this.seat = node('socket_seat');
    this.headlamp = root.getObjectByName('socket_headlight');
    if (crew) tankBadges(root, this.seat, crew);
    this.lods.push(new LodSwitch(root));
  }

  pose(p: PartsPose): void {
    // Steering: positive fork angle turns the front wheel right (about the steering axis).
    this.fork.quaternion.copy(this.rest.fork).multiply(this.q.setFromAxisAngle(Y, -p.fork));
    // Front suspension slides the lower fork along the steering axis.
    const df = p.compressionFront - this.restCompressionFront;
    this.forkLower.position.y = this.forkLowerRestY + df / this.cosRake;
    // Rear suspension swings the arm about its pivot so the axle rises by the compression change.
    const dr = p.compressionRear - this.restCompressionRear;
    const s = Math.max(-1, Math.min(1, dr / this.swingarmLength));
    this.swingarm.quaternion
      .copy(this.q.setFromAxisAngle(X, -Math.asin(s)))
      .multiply(this.rest.swingarm);
    // Rolling forward (-Z) turns the wheels about -X.
    const spin = -p.spin;
    this.wheelR.quaternion.copy(this.rest.wheelR).multiply(this.q.setFromAxisAngle(X, spin));
    this.wheelF.quaternion
      .copy(this.rest.wheelF)
      .multiply(this.q.setFromAxisAngle(X, spin * this.frontSpinRatio));
  }

  tick(_dt: number, cameraDistance: number): void {
    for (const lod of this.lods) lod.update(cameraDistance);
  }
}

/** Primitive stand-in built from the bike's real dimensions, for bikes without a model yet. */
class PlaceholderParts implements BikeParts {
  private readonly front = new Group();
  private readonly fork = new Group();
  private readonly rear = new Group();
  private readonly frontWheel: Mesh;
  private readonly rearWheel: Mesh;
  readonly seat = new Group();

  constructor(
    lean: Object3D,
    groundY: number,
    private readonly stats: BikeStats,
    model: BikeModel,
    color: ColorRepresentation,
    boxRider: boolean,
  ) {
    const paint = new MeshStandardMaterial({ color, roughness: 0.4, metalness: 0.3 });
    const half = stats.wheelbase / 2;
    const body = new Group();
    body.position.y = -groundY;
    lean.add(body);

    // Wheels
    this.frontWheel = wheelMesh(stats.wheelRadiusFront);
    this.rearWheel = wheelMesh(stats.wheelRadiusRear);
    this.front.position.z = -half;
    this.rear.position.z = half;
    this.front.add(this.fork);
    this.fork.add(this.frontWheel);
    this.rear.add(this.rearWheel);
    body.add(this.front, this.rear);

    // Fork legs
    for (const x of [-0.09, 0.09]) {
      const leg = new Mesh(new CylinderGeometry(0.025, 0.025, 0.7), metal);
      leg.position.set(x, 0.3, 0);
      leg.rotation.x = -0.4;
      this.fork.add(leg);
    }
    const bars = new Mesh(new CylinderGeometry(0.015, 0.015, 0.7), metal);
    bars.rotation.z = Math.PI / 2;
    bars.position.set(0, 0.6, 0.12);
    this.fork.add(bars);

    // Frame, tank, seat, engine
    const frame = new Mesh(new BoxGeometry(0.12, 0.08, stats.wheelbase * 0.8), metal);
    frame.position.set(0, 0.15, 0);
    frame.rotation.x = 0.08;
    const tank = new Mesh(new BoxGeometry(0.32, 0.22, 0.5), paint);
    tank.position.set(0, 0.32, -half * 0.35);
    const seat = new Mesh(new BoxGeometry(0.26, 0.08, 0.55), seatMat);
    seat.position.set(0, model.seatPose === 'cruiser' ? 0.12 : 0.28, half * 0.35);
    const engine = new Mesh(new BoxGeometry(0.3, 0.3, 0.4), metal);
    engine.position.set(0, -0.05, 0);
    const tail = new Mesh(new BoxGeometry(0.22, 0.1, 0.35), paint);
    tail.position.set(0, 0.32, half * 0.75);
    tail.rotation.x = -0.25;
    body.add(frame, tank, seat, engine, tail);
    for (const mesh of [frame, tank, seat, engine, tail]) mesh.castShadow = true;

    // The rider model sits on the seat's top surface.
    this.seat.position.set(0, seat.position.y + 0.04, half * 0.3);
    body.add(this.seat);
    if (!boxRider) return;

    // No rider model built: a primitive rider (torso, helmet, legs)
    const rider = new Group();
    rider.position.set(0, seat.position.y + 0.05, half * 0.3);
    rider.rotation.x = -TORSO_PITCH[model.seatPose];
    const torso = new Mesh(new BoxGeometry(0.38, 0.6, 0.25), riderMat);
    torso.position.y = 0.3;
    const helmet = new Mesh(new SphereGeometry(0.14, 16, 12), paint);
    helmet.position.y = 0.72;
    const legs = new Mesh(new BoxGeometry(0.36, 0.18, 0.5), riderMat);
    legs.position.set(0, -0.05, -0.15);
    rider.add(torso, helmet, legs);
    for (const mesh of [torso, helmet, legs]) mesh.castShadow = true;
    body.add(rider);
  }

  pose(p: PartsPose): void {
    this.fork.rotation.y = -p.fork;
    const spin = -p.spin;
    this.frontWheel.rotation.x = spin * (this.stats.wheelRadiusRear / this.stats.wheelRadiusFront);
    this.rearWheel.rotation.x = spin;
    // Wheel centre sits (travel - compression) below the mount.
    const travel = this.stats.suspensionTravel;
    this.front.position.y = MOUNT_Y - (travel - p.compressionFront);
    this.rear.position.y = MOUNT_Y - (travel - p.compressionRear);
  }

  tick(): void {}
}

function wheelMesh(radius: number): Mesh {
  const tube = 0.06;
  const wheel = new Mesh(new TorusGeometry(radius - tube, tube, 10, 28), tyre);
  wheel.rotation.order = 'YXZ';
  // Torus lies in XY; turn it to stand in the YZ plane, like a wheel on an X axle.
  wheel.geometry.rotateY(Math.PI / 2);
  const hub = new Mesh(new CylinderGeometry(radius * 0.35, radius * 0.35, 0.08, 12), metal);
  hub.geometry.rotateZ(Math.PI / 2);
  const spoke = new Mesh(new BoxGeometry(0.04, (radius - tube) * 2, 0.03), metal);
  wheel.add(hub, spoke);
  wheel.castShadow = true;
  return wheel;
}

/**
 * Puts the crew badge on both sides of the tank: decals projected sideways onto the painted body just
 * in front of the seat (the tank on most bikes, the side panel on scooters).
 */
function tankBadges(root: Object3D, seat: Object3D, crew: Crew): void {
  root.updateMatrixWorld(true);
  const body = root.getObjectByName('body_lod0');
  const paint: Mesh[] = [];
  body?.traverse((n) => {
    if (n instanceof Mesh && (n.material as Material).name === 'M_paint') paint.push(n);
  });
  if (paint.length === 0) return;
  const seatAt = seat.getWorldPosition(new Vector3());
  // Painted points from 5 to 55 cm in front of the seat (forward is -Z) and no lower than 20 cm below it.
  const pts: Vector3[] = [];
  const v = new Vector3();
  for (const m of paint) {
    const pos = m.geometry.getAttribute('position');
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i).applyMatrix4(m.matrixWorld);
      const ahead = seatAt.z - v.z;
      if (ahead > 0.05 && ahead < 0.55 && v.y > seatAt.y - 0.2) pts.push(v.clone());
    }
  }
  if (pts.length < 12) return;
  const centre = pts.reduce((a, p) => a.add(p), new Vector3()).divideScalar(pts.length);
  const material = new MeshStandardMaterial({
    map: crewTexture(crew, 'badge', true),
    roughness: 0.3,
    metalness: 0.1,
    alphaTest: 0.4,
    polygonOffset: true,
    polygonOffsetFactor: -4,
    depthWrite: false,
  });
  for (const side of [1, -1]) {
    // The widest point on this side, at the height of the middle of the tank.
    const band = pts.filter((p) => Math.abs(p.y - centre.y) < 0.06 && Math.sign(p.x - centre.x) === side);
    if (band.length === 0) continue;
    const edge = band.reduce((a, p) => (side * p.x > side * a.x ? p : a));
    const at = new Vector3(edge.x, centre.y, (edge.z + centre.z) / 2);
    // Projects inward from this side; the badge reads upright with forward on the viewer's right.
    const orientation = new Euler(0, (side * Math.PI) / 2, 0);
    for (const m of paint) {
      const geometry = new DecalGeometry(m, at, orientation, new Vector3(0.17, 0.17, 0.14));
      if (geometry.getAttribute('position').count === 0) continue;
      geometry.applyMatrix4(m.matrixWorld.clone().invert());
      const decal = new Mesh(geometry, material);
      decal.name = `crew_badge_${side > 0 ? 'L' : 'R'}`;
      decal.renderOrder = 1;
      m.add(decal);
    }
  }
}
