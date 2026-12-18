import {
  AGENT,
  AGENT_KIND_SPECS,
  AGENT_STATE,
  AGENT_STRIDE,
  type AgentKind,
  type SimSnapshot,
} from '@street-rash/sim';
import {
  AnimationAction,
  AnimationMixer,
  Color,
  type Material,
  Mesh,
  MeshStandardMaterial,
  Object3D,
  Quaternion,
  Vector3,
} from 'three';
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js';
import { assetRoot, type AssetLibrary, instantiate, LodSwitch } from './assets';
import { dressRider } from './rider-view';

/** Drawn instances per kind at most; the sim keeps far more agents than are ever near a rider. */
const POOL: Record<AgentKind, number> = {
  car: 14,
  scooter: 24,
  truck: 5,
  pedestrian: 36,
  jogger: 8,
  dog: 8,
  cow: 6,
};
const X = new Vector3(1, 0, 0);
const q = new Quaternion();

/** Agents farther than this from the camera are not drawn even when the sim runs them. */
const DRAW_DISTANCE = 140;

const PAINT = [0xd9d9d6, 0x1d1f22, 0x9a1b1b, 0x2f4f7a, 0x8d8f91, 0xece4d0, 0x355e3b, 0xb08d57];
const TRUCK_PAINT = [0x2b5aa8, 0x2f7a4a, 0xd8d6cf, 0xb0362e];
const SCOOTER_PAINT = [0x1d1f22, 0xb51f2a, 0xe8e4da, 0x2a5fa8, 0x6b6e72, 0xd38a1f];

/** Which clip each state plays, per animated kind, with the speed the clip was authored at. */
const CLIPS: Partial<Record<AgentKind, Record<number, { clip: string; speed?: number }>>> = {
  pedestrian: {
    [AGENT_STATE.IDLE]: { clip: 'idle' },
    [AGENT_STATE.MOVE]: { clip: 'walk', speed: 1.3 },
    [AGENT_STATE.RUN]: { clip: 'walk', speed: 1.3 },
    [AGENT_STATE.FLINCH]: { clip: 'flinch' },
    [AGENT_STATE.KNOCKED]: { clip: 'idle' },
  },
  jogger: {
    [AGENT_STATE.IDLE]: { clip: 'idle' },
    [AGENT_STATE.MOVE]: { clip: 'walk', speed: 1.3 },
    [AGENT_STATE.RUN]: { clip: 'jog', speed: 2.9 },
    [AGENT_STATE.FLINCH]: { clip: 'flinch' },
    [AGENT_STATE.KNOCKED]: { clip: 'idle' },
  },
  dog: {
    [AGENT_STATE.IDLE]: { clip: 'idle' },
    [AGENT_STATE.MOVE]: { clip: 'walk', speed: 1.0 },
    [AGENT_STATE.RUN]: { clip: 'flee', speed: 6.0 },
    [AGENT_STATE.FLINCH]: { clip: 'flinch' },
    [AGENT_STATE.KNOCKED]: { clip: 'idle' },
  },
  cow: {
    [AGENT_STATE.IDLE]: { clip: 'idle' },
    [AGENT_STATE.MOVE]: { clip: 'walk', speed: 0.8 },
    [AGENT_STATE.RUN]: { clip: 'flee', speed: 3.0 },
    [AGENT_STATE.FLINCH]: { clip: 'flinch' },
    [AGENT_STATE.KNOCKED]: { clip: 'idle' },
  },
};

interface Slot {
  root: Object3D;
  lod: LodSwitch[];
  mixer?: AnimationMixer | undefined;
  actions: Map<string, AnimationAction>;
  playing?: AnimationAction;
  /** Agent drawn last frame, so a slot keeps its agent (and its colour) while it stays near. */
  agent: number;
  wheels: { node: Object3D; rest: Quaternion }[];
  spin: number;
}

interface KindPool {
  kind: AgentKind;
  slots: Slot[];
  clips: Record<number, { clip: string; speed?: number }> | undefined;
}

/**
 * Draws the ambient agents near the camera from a fixed pool of models per kind. The sim snapshot
 * says where each agent is and what it is doing; the nearest active agents of each kind get a model.
 */
export class AgentView {
  readonly root = new Object3D();
  private readonly pools: KindPool[] = [];
  private readonly byKind = new Map<AgentKind, number[]>();

  private constructor(kinds: readonly AgentKind[]) {
    this.root.name = 'agents';
    kinds.forEach((k, i) => {
      const list = this.byKind.get(k) ?? [];
      list.push(i);
      this.byKind.set(k, list);
    });
  }

  static async create(assets: AssetLibrary, kinds: readonly AgentKind[]): Promise<AgentView> {
    const view = new AgentView(kinds);
    const present = new Set(kinds);
    const load = (p: string) => assets.tryLoad(p);
    const [sedan, truck, sparrow, rider, pedestrian, jogger, dog, cow] = await Promise.all([
      load('vehicles/car_sedan.glb'),
      load('vehicles/car_truck.glb'),
      load('bikes/sparrow-110.glb'),
      load('riders/rider_tee.glb'),
      load('agents/agent_pedestrian.glb'),
      load('agents/agent_jogger.glb'),
      load('agents/agent_dog.glb'),
      load('agents/agent_cow.glb'),
    ]);
    const models: Record<AgentKind, GLTF | undefined> = {
      car: sedan,
      truck: truck ?? sedan,
      scooter: sparrow,
      pedestrian,
      jogger: jogger ?? pedestrian,
      dog,
      cow,
    };
    for (const kind of present) {
      const gltf = models[kind];
      if (!gltf) continue;
      const pool: KindPool = { kind, slots: [], clips: CLIPS[kind] };
      const count = Math.min(POOL[kind], view.byKind.get(kind)!.length);
      for (let i = 0; i < count; i++) {
        const slot = view.makeSlot(kind, gltf, i, kind === 'scooter' ? rider : undefined);
        pool.slots.push(slot);
        view.root.add(slot.root);
      }
      view.pools.push(pool);
    }
    return view;
  }

  /** Place the pooled models on the nearest active agents. */
  update(snap: SimSnapshot, camX: number, camZ: number, dt: number): void {
    const a = snap.agents;
    for (const pool of this.pools) {
      const ids = this.byKind.get(pool.kind)!;
      // Nearest active agents of this kind within draw distance.
      const near: { id: number; d: number }[] = [];
      for (const id of ids) {
        const o = id * AGENT_STRIDE;
        if (a[o + AGENT.ACTIVE] !== 1) continue;
        const d = Math.hypot(a[o + AGENT.POS]! - camX, a[o + AGENT.POS + 2]! - camZ);
        if (d < DRAW_DISTANCE) near.push({ id, d });
      }
      near.sort((p, q) => p.d - q.d);
      const chosen = new Map(near.slice(0, pool.slots.length).map((n) => [n.id, n.d]));
      // Slots keep their agent if it is still chosen; free slots take the rest.
      const free: Slot[] = [];
      for (const slot of pool.slots) {
        if (chosen.has(slot.agent)) chosen.delete(slot.agent);
        else free.push(slot);
      }
      for (const [id] of chosen) {
        const slot = free.pop();
        if (!slot) break;
        slot.agent = id;
      }
      for (const slot of free) {
        slot.agent = -1;
        slot.root.visible = false;
      }
      for (const slot of pool.slots) {
        if (slot.agent >= 0) this.pose(pool, slot, a, camX, camZ, dt);
      }
    }
  }

  private pose(pool: KindPool, slot: Slot, a: Float32Array, camX: number, camZ: number, dt: number): void {
    const o = slot.agent * AGENT_STRIDE;
    const x = a[o + AGENT.POS]!;
    const y = a[o + AGENT.POS + 1]!;
    const z = a[o + AGENT.POS + 2]!;
    const yaw = a[o + AGENT.YAW]!;
    const speed = a[o + AGENT.SPEED]!;
    const state = a[o + AGENT.STATE]!;
    const root = slot.root;
    root.visible = true;
    root.position.set(x, y, z);
    root.rotation.set(0, yaw, 0);
    // Knocked people and animals topple onto their side, lie there, then push themselves back up.
    const down = state === AGENT_STATE.KNOCKED && !['car', 'truck', 'scooter'].includes(pool.kind);
    if (down) {
      const tip = knockedTilt(a[o + AGENT.KNOCKED]!);
      root.rotation.set(0, yaw, (Math.PI / 2) * tip, 'YXZ');
      root.position.y += AGENT_KIND_SPECS[pool.kind].half[0] * Math.sin((Math.PI / 2) * tip);
    }
    const d = Math.hypot(x - camX, z - camZ);
    for (const lod of slot.lod) lod.update(d);

    if (slot.wheels.length) {
      slot.spin += (speed * dt) / 0.32;
      // Rolling forward (-Z) turns the wheels about -X.
      for (const w of slot.wheels) w.node.quaternion.copy(w.rest).multiply(q.setFromAxisAngle(X, -slot.spin));
    }
    if (slot.mixer && pool.clips) {
      const pick = pool.clips[state] ?? pool.clips[AGENT_STATE.IDLE]!;
      const action = slot.actions.get(pick.clip);
      if (action && action !== slot.playing) {
        action.reset().play();
        if (slot.playing) action.crossFadeFrom(slot.playing, 0.2, false);
        slot.playing = action;
      }
      if (action) action.timeScale = pick.speed ? Math.max(0.3, speed / pick.speed) : 1;
      // Frozen while lying; the walk cycle runs on as they get up, so their legs move.
      slot.mixer.update(down && knockedTilt(a[o + AGENT.KNOCKED]!) > 0.6 ? 0 : dt);
    }
  }

  private makeSlot(kind: AgentKind, gltf: GLTF, index: number, rider?: GLTF): Slot {
    const scene = instantiate(gltf);
    const model = assetRoot(scene);
    const root = new Object3D();
    root.name = `agent:${kind}:${index}`;
    root.add(scene);
    root.visible = false;
    const lod = [new LodSwitch(model)];
    const wheels: Slot['wheels'] = [];
    const palette = kind === 'car' ? PAINT : kind === 'truck' ? TRUCK_PAINT : SCOOTER_PAINT;
    const paint = new MeshStandardMaterial();
    let painted = false;
    model.traverse((n) => {
      if (/^wheel_[A-Z]+$/.test(n.name) && !(n instanceof Mesh))
        wheels.push({ node: n, rest: n.quaternion.clone() });
      if (n.name.startsWith('upgrade_')) n.visible = false;
      if (!(n instanceof Mesh)) return;
      n.castShadow = true;
      n.frustumCulled = !(n as { isSkinnedMesh?: boolean }).isSkinnedMesh;
      const mat = n.material as Material;
      if (mat.name === 'M_paint' && mat instanceof MeshStandardMaterial) {
        if (!painted) {
          paint.copy(mat);
          paint.color = new Color(palette[(index * 5) % palette.length]!);
          painted = true;
        }
        n.material = paint;
      }
    });
    if (kind === 'pedestrian' || kind === 'jogger') dressRider(model, index);
    if (rider) {
      const seat = model.getObjectByName('socket_seat');
      if (seat) {
        const r = assetRoot(instantiate(rider));
        seat.add(r);
        r.position.set(0, 0, 0);
        dressRider(r, index + 3);
        lod.push(new LodSwitch(r));
        // A held pose: advance the seated clip once, then leave it.
        const clip = rider.animations.find((c) => c.name === 'upright') ?? rider.animations[0];
        if (clip) {
          const m = new AnimationMixer(r);
          m.clipAction(clip).play();
          m.update(0);
        }
      }
    }
    const actions = new Map<string, AnimationAction>();
    let mixer: AnimationMixer | undefined;
    if (gltf.animations.length) {
      mixer = new AnimationMixer(model);
      for (const clip of gltf.animations) actions.set(clip.name, mixer.clipAction(clip));
    }
    return { root, lod, mixer, actions, agent: -1, wheels, spin: index };
  }
}

/**
 * How far over a knocked person or animal is (0 standing, 1 flat on their side) at `t` through being
 * down: they go over fast (first 12%), lie still, then get back up over the last 30%, with a pause on an
 * elbow halfway.
 */
export function knockedTilt(t: number): number {
  if (t < 0.12) return Math.sin(((t / 0.12) * Math.PI) / 2);
  if (t < 0.7) return 1;
  const u = (t - 0.7) / 0.3;
  const eased = u < 0.4 ? (u / 0.4) * 0.5 : u < 0.6 ? 0.5 : 0.5 + ((u - 0.6) / 0.4) * 0.5;
  return 1 - eased * eased * (3 - 2 * eased);
}
