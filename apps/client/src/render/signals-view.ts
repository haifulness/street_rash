import { SIGNAL, Signals, type Signal, type SimSnapshot } from '@street-rash/sim';
import { RouteNetwork, type TrackMeta, type TrackProp } from '@street-rash/track-format';
import {
  Box3,
  CanvasTexture,
  Color,
  type BufferGeometry,
  Group,
  InstancedMesh,
  type Material,
  Matrix4,
  Mesh,
  PlaneGeometry,
  Quaternion,
  SRGBColorSpace,
  Vector3,
} from 'three';
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js';
import { MeshBasicNodeMaterial } from 'three/webgpu';

/** Traffic-light prop models: `traffic_light_<arm reach × 10>`. */
export const SIGNAL_MODEL = /^traffic_light_/;
/** Parts of a traffic-light model drawn live by `SignalsView` instead of with the static prop. */
export const LIVE_SIGNAL_PART = /^M_signal_(red|amber_off|green_off|digits)$/;
/** The lamps of a signal head, top to bottom, by material. */
const LAMPS = ['M_signal_red', 'M_signal_amber_off', 'M_signal_green_off'] as const;
/** A light belongs to the signalled junction within this distance of it, metres. */
const JUNCTION_REACH = 40;
/** The road a light faces is found this far out along its facing, clear of the crossing road, metres. */
const FACING_PROBE = 6;

/** Lit and unlit colour of each lamp (linear, lit above 1 so it glows through the tone mapping). */
const LIT = [new Color(2.6, 0.08, 0.02), new Color(2.6, 1.0, 0.02), new Color(0.03, 1.7, 0.45)];
const DARK = [new Color(0.12, 0.01, 0.01), new Color(0.12, 0.07, 0), new Color(0, 0.08, 0.03)];
/** Countdown digits in the colour of the lamp that is lit, as CSS colours. */
const DIGIT_CSS = ['#ff3a1a', '#ffb020', '#2cff8a'] as const;

/** Which lamp of a signal head is lit for a colour: 0 red, 1 amber, 2 green. */
export function litLamp(state: Signal): 0 | 1 | 2 {
  return state === SIGNAL.RED ? 0 : state === SIGNAL.AMBER ? 1 : 2;
}

/** What the countdown shows with `seconds` left: whole seconds rounded up, at most 99; blank without lights. */
export function countdownText(seconds: number): string {
  if (!Number.isFinite(seconds)) return '';
  return String(Math.min(99, Math.max(0, Math.ceil(seconds - 1e-6))));
}

/** A traffic-light prop and the approach it controls. */
export interface SignalPost {
  prop: TrackProp;
  junction: number;
  group: 0 | 1;
}

/**
 * Which junction and which group of approaches each traffic-light prop shows: the nearest signalled
 * junction, and group 0 if the road the light faces down is the first one listed there (the sim's
 * rule for the traffic it stops).
 */
export function signalPosts(track: TrackMeta, network = new RouteNetwork(track)): SignalPost[] {
  const posts: SignalPost[] = [];
  for (const prop of track.render.props) {
    if (!SIGNAL_MODEL.test(prop.model)) continue;
    const [x, y, z] = prop.position;
    let junction = -1;
    let best = JUNCTION_REACH ** 2;
    track.junctions.forEach((j, k) => {
      if (!j.signal) return;
      const d = (j.position[0] - x) ** 2 + (j.position[2] - z) ** 2;
      if (d < best) {
        best = d;
        junction = k;
      }
    });
    if (junction < 0) continue;
    // The lenses face the model's +Z, turned by the prop's yaw.
    const fx = Math.sin(prop.yaw);
    const fz = Math.cos(prop.yaw);
    const road = network.locate(x + fx * FACING_PROBE, y, z + fz * FACING_PROBE).path;
    posts.push({ prop, junction, group: road === track.junctions[junction]!.paths[0] ? 0 : 1 });
  }
  return posts;
}

interface Countdown {
  canvas: HTMLCanvasElement;
  texture: CanvasTexture;
  shown: string;
}

/**
 * Live traffic lights: the lamps of every signal head light up in the colour the sim gives its
 * junction and approach, and the countdown box counts down to the next change. The static props are
 * drawn without these parts (`LIVE_SIGNAL_PART`).
 */
export class SignalsView {
  readonly root = new Group();
  private readonly signals: Signals;
  private readonly posts: SignalPost[];
  /** Per post, per lamp: the instanced mesh and the instance index of each head's lamp. */
  private readonly lamps: { mesh: InstancedMesh; index: number }[][][] = [];
  private readonly countdowns: Countdown[] = [];
  private readonly lit: number[];

  constructor(track: TrackMeta, models: (model: string) => GLTF | undefined) {
    this.root.name = 'signals';
    this.signals = new Signals(track.junctions);
    this.posts = signalPosts(track);
    this.lit = this.posts.map(() => -1);

    const byModel = new Map<string, number[]>();
    this.posts.forEach((p, i) => {
      const list = byModel.get(p.prop.model) ?? [];
      list.push(i);
      byModel.set(p.prop.model, list);
      this.lamps[i] = [[], [], []];
    });
    const place = new Matrix4();
    const q = new Quaternion();
    const up = new Vector3(0, 1, 0);
    const at = new Vector3();
    const one = new Vector3(1, 1, 1);
    for (const [model, indices] of byModel) {
      const gltf = models(model);
      if (!gltf) continue;
      const propMatrix = (i: number) => {
        const { position, yaw } = this.posts[i]!.prop;
        return place.compose(at.set(...position), q.setFromAxisAngle(up, yaw), one);
      };
      gltf.scene.traverse((n) => {
        if (!(n instanceof Mesh)) return;
        const name = (n.material as Material).name;
        const lamp = LAMPS.indexOf(name as (typeof LAMPS)[number]);
        if (lamp >= 0) {
          const mesh = new InstancedMesh(
            n.geometry as BufferGeometry,
            new MeshBasicNodeMaterial({ color: 0xffffff, fog: true }),
            indices.length,
          );
          mesh.name = `${model}:lamp${lamp}`;
          indices.forEach((post, k) => {
            mesh.setMatrixAt(k, propMatrix(post).multiply(n.matrixWorld));
            mesh.setColorAt(k, DARK[lamp]!);
            this.lamps[post]![lamp]!.push({ mesh, index: k });
          });
          mesh.computeBoundingSphere();
          this.root.add(mesh);
        } else if (name === 'M_signal_digits') {
          // The baked digits are replaced by a screen of the same size the countdown is drawn on.
          const box = new Box3().setFromObject(n);
          const size = box.getSize(new Vector3());
          const centre = box.getCenter(new Vector3());
          const geometry = new PlaneGeometry(size.x * 1.15, size.y * 1.3);
          for (const post of indices) {
            const canvas = document.createElement('canvas');
            canvas.width = 64;
            canvas.height = 40;
            const texture = new CanvasTexture(canvas);
            texture.colorSpace = SRGBColorSpace;
            const screen = new Mesh(geometry, new MeshBasicNodeMaterial({ map: texture, fog: true }));
            screen.name = `${model}:countdown`;
            screen.matrixAutoUpdate = false;
            screen.matrix.copy(propMatrix(post)).multiply(new Matrix4().makeTranslation(centre.x, centre.y, centre.z + 0.004));
            this.root.add(screen);
            this.countdowns[post] = { canvas, texture, shown: '' };
          }
        }
      });
    }
  }

  /** Number of traffic lights drawn (for tests and the debug overlay). */
  get count(): number {
    return this.posts.length;
  }

  /** Show the lights of `snap`. */
  update(snap: SimSnapshot): void {
    this.posts.forEach((post, i) => {
      const state = (snap.signals[post.junction * 2 + post.group] ?? SIGNAL.GREEN) as Signal;
      const lamp = litLamp(state);
      if (this.lit[i] !== lamp) {
        this.lit[i] = lamp;
        this.lamps[i]!.forEach((heads, k) => {
          for (const { mesh, index } of heads) {
            mesh.setColorAt(index, k === lamp ? LIT[k]! : DARK[k]!);
            mesh.instanceColor!.needsUpdate = true;
          }
        });
      }
      const countdown = this.countdowns[i];
      if (!countdown) return;
      const text = countdownText(this.signals.remaining(post.junction, post.group, snap.tick));
      const key = `${lamp}${text}`;
      if (countdown.shown === key) return;
      countdown.shown = key;
      drawDigits(countdown.canvas, text, DIGIT_CSS[lamp]);
      countdown.texture.needsUpdate = true;
    });
  }
}

function drawDigits(canvas: HTMLCanvasElement, text: string, color: string): void {
  const g = canvas.getContext('2d');
  if (!g) return;
  g.fillStyle = '#050505';
  g.fillRect(0, 0, canvas.width, canvas.height);
  g.fillStyle = color;
  g.font = 'bold 34px "DejaVu Sans Mono", Menlo, monospace';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(text.padStart(2, '0'), canvas.width / 2, canvas.height / 2 + 2);
}
