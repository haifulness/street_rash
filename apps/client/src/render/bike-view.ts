import type { BikeModel, BikeStats } from '@street-rash/shared';
import { MOUNT_Y, SNAPSHOT, SNAPSHOT_STRIDE, type SimSnapshot } from '@street-rash/sim';
import {
  BoxGeometry,
  CylinderGeometry,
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
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js';
import { assetRoot, instantiate, LodSwitch } from './assets';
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
      ? new ModelParts(this.lean, stats, model, color, models.bike)
      : new PlaceholderParts(this.lean, groundY, stats, model, color, !models.rider);
    if (models.rider)
      this.rider = new RiderView(models.rider, models.outfit ?? 0, model.seatPose, models.weapons);
  }

  /** The objects to add to the scene. */
  get objects(): Object3D[] {
    return this.rider ? [this.root, this.rider.root] : [this.root];
  }

  update(prev: SimSnapshot, curr: SimSnapshot, alpha: number): void {
    const i = this.index;
    applyInterpolatedPose(prev, curr, alpha, i, this.root);
    // Positive lean = right; rolling right about the forward (-Z) axis is a negative Z rotation.
    this.lean.rotation.z = -lerpField(prev, curr, alpha, i, SNAPSHOT.LEAN);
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

  /** Per-frame work independent of the sim: rider animation and level of detail. */
  tick(dt: number, camera: Object3D): void {
    this.root.getWorldPosition(this.worldPos);
    const distance = this.worldPos.distanceTo(camera.position);
    this.parts.tick(dt, distance);
    this.root.updateMatrixWorld(true);
    this.rider?.update(this.ridingPose, this.parts.seat, dt, distance);
  }
}

const Y = new Vector3(0, 1, 0);
const X = new Vector3(1, 0, 0);

/** Drives the named nodes of a Blender bike (docs/art-guide.md) and seats the rider model on it. */
class ModelParts implements BikeParts {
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
    this.lods.push(new LodSwitch(root));

    this.seat = node('socket_seat');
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
