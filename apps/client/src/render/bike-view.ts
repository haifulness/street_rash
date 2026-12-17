import type { BikeModel, BikeStats } from '@street-rash/shared';
import { MOUNT_Y, SNAPSHOT, type SimSnapshot } from '@street-rash/sim';
import {
  BoxGeometry,
  CylinderGeometry,
  Group,
  Mesh,
  MeshStandardMaterial,
  SphereGeometry,
  TorusGeometry,
  type ColorRepresentation,
} from 'three';
import { applyInterpolatedPose, lerpField } from './interpolate';

const tyre = new MeshStandardMaterial({ color: 0x1b1b1b, roughness: 0.9 });
const metal = new MeshStandardMaterial({ color: 0x8a9099, roughness: 0.35, metalness: 0.8 });
const seatMat = new MeshStandardMaterial({ color: 0x222222, roughness: 0.8 });
const riderMat = new MeshStandardMaterial({ color: 0x2c3440, roughness: 0.8 });

/** Rider torso pitch forward (rad) per seat pose. */
const TORSO_PITCH = { upright: 0.15, sport_tuck: 0.75, cruiser: -0.1 } as const;

/**
 * Placeholder bike + rider built from the bike's real dimensions, until the Blender models exist.
 * The root follows the physics body; lean, fork steering, wheel spin and suspension are visual.
 */
export class BikeView {
  readonly root = new Group();
  /** Rolls around the tyre contact line, so leaning looks like leaning, not tipping at the hip. */
  private readonly lean = new Group();
  private readonly front = new Group();
  private readonly fork = new Group();
  private readonly frontWheel: Mesh;
  private readonly rearWheel: Mesh;
  private readonly rear = new Group();
  private readonly groundY: number;

  constructor(
    private readonly index: number,
    private readonly stats: BikeStats,
    model: BikeModel,
    color: ColorRepresentation,
  ) {
    const paint = new MeshStandardMaterial({ color, roughness: 0.4, metalness: 0.3 });
    const half = stats.wheelbase / 2;
    const rF = stats.wheelRadiusFront;
    const rR = stats.wheelRadiusRear;
    // Ground level in body space when the suspension is at rest-ish.
    this.groundY = MOUNT_Y - stats.suspensionTravel * 0.6 - Math.max(rF, rR);

    this.root.add(this.lean);
    this.lean.position.y = this.groundY;
    const body = new Group();
    body.position.y = -this.groundY;
    this.lean.add(body);

    // Wheels
    this.frontWheel = wheelMesh(rF);
    this.rearWheel = wheelMesh(rR);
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

    // Rider: torso, head (helmet), arms to the bars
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

  update(prev: SimSnapshot, curr: SimSnapshot, alpha: number): void {
    const i = this.index;
    applyInterpolatedPose(prev, curr, alpha, i, this.root);
    // Positive lean = right; rolling right about the forward (-Z) axis is a negative Z rotation.
    this.lean.rotation.z = -lerpField(prev, curr, alpha, i, SNAPSHOT.LEAN);
    this.fork.rotation.y = -lerpField(prev, curr, alpha, i, SNAPSHOT.FORK);
    const spin = -lerpField(prev, curr, alpha, i, SNAPSHOT.WHEEL_ANGLE);
    this.frontWheel.rotation.x = spin * (this.stats.wheelRadiusRear / this.stats.wheelRadiusFront);
    this.rearWheel.rotation.x = spin;
    // Wheel centre sits (travel - compression) below the mount.
    const travel = this.stats.suspensionTravel;
    this.front.position.y =
      MOUNT_Y - (travel - lerpField(prev, curr, alpha, i, SNAPSHOT.COMPRESSION_FRONT));
    this.rear.position.y =
      MOUNT_Y - (travel - lerpField(prev, curr, alpha, i, SNAPSHOT.COMPRESSION_REAR));
  }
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
