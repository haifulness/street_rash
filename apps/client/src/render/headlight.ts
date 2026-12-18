import { AdditiveBlending, ConeGeometry, DoubleSide, Group, Mesh, type Object3D, SpotLight, type Vector3 } from 'three';
import { color, float, uniform, uv } from 'three/tsl';
import { MeshBasicNodeMaterial } from 'three/webgpu';

/** Length of the visible beam, metres, and its radius at the far end. */
const BEAM_LENGTH = 9;
const BEAM_RADIUS = 1.7;
/** The beam dips this much below level, radians. */
const BEAM_DIP = 0.12;
/** How quickly the lamp comes on and goes off, 1/s. */
const SWITCH_RATE = 4;
/** The player's spot light at full power, candela, and its reach, metres. */
const SPOT_INTENSITY = 60;
const SPOT_DISTANCE = 40;

const beamGeometry = new ConeGeometry(BEAM_RADIUS, BEAM_LENGTH, 20, 1, true);
// Tip at the origin, opening along −Z (the bike's forward).
beamGeometry.translate(0, -BEAM_LENGTH / 2, 0);
beamGeometry.rotateX(Math.PI / 2);

/**
 * A bike's headlamp, switched on in the dark (tunnels): a faint additive beam cone that fades along
 * its length, and on the player's bike a real spot light that lights the road ahead.
 */
export class Headlight {
  readonly root = new Group();
  private readonly glow = uniform(0);
  private readonly spot: SpotLight | undefined;
  private readonly beam: Mesh;
  private level = 0;

  /** At `position` in `parent` (the bike's leaning frame), facing its −Z. */
  constructor(parent: Object3D, position: Vector3, withSpot: boolean) {
    const material = new MeshBasicNodeMaterial({
      transparent: true,
      depthWrite: false,
      side: DoubleSide,
      blending: AdditiveBlending,
      fog: true,
    });
    material.colorNode = color(1, 0.93, 0.78);
    // Bright at the lamp, gone at the far end (the cone's uv.y runs 0 there to 1 at the tip).
    material.opacityNode = uv().y.pow(float(2.2)).mul(this.glow).mul(0.3);
    const beam = new Mesh(beamGeometry, material);
    beam.rotation.x = -BEAM_DIP;
    beam.renderOrder = 2;
    beam.castShadow = false;
    beam.visible = false;
    this.beam = beam;
    this.root.add(beam);
    if (withSpot) {
      // Always in the scene (intensity 0 when off), so switching it doesn't rebuild every shader.
      this.spot = new SpotLight(0xfff1d6, 0, SPOT_DISTANCE, 0.5, 0.6, 1.6);
      this.spot.position.set(0, 0, 0);
      this.spot.target.position.set(0, -BEAM_LENGTH * Math.sin(BEAM_DIP) - 0.6, -BEAM_LENGTH);
      this.root.add(this.spot, this.spot.target);
    }
    this.root.position.copy(position);
    parent.add(this.root);
  }

  /** Ease towards on or off. */
  update(on: boolean, dt: number): void {
    this.level += ((on ? 1 : 0) - this.level) * (1 - Math.exp(-SWITCH_RATE * dt));
    if (!on && this.level < 0.01) this.level = 0;
    this.glow.value = this.level;
    this.beam.visible = this.level > 0;
    if (this.spot) this.spot.intensity = SPOT_INTENSITY * this.level;
  }
}
