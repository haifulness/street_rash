import { parseTrack, type TrackMeta, type TrackProp } from '@street-rash/track-format';
import {
  BufferGeometry,
  Color,
  Group,
  InstancedMesh,
  Material,
  Matrix4,
  Mesh,
  MeshStandardMaterial,
  Object3D,
  Quaternion,
  Raycaster,
  Vector3,
  type Intersection,
} from 'three';
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js';
import { vertexColor } from 'three/tsl';
import { IrradianceNode, MeshStandardNodeMaterial } from 'three/webgpu';
import type { AssetLibrary } from './assets';
import { LIVE_SIGNAL_PART } from './signals-view';

const BASE = `${import.meta.env.BASE_URL}assets/`;
const UP = new Vector3(0, 1, 0);

/** Chunks start loading this far (horizontal distance to their bounding circle) from the camera… */
const LOAD_DISTANCE = 320;
/** …and are dropped beyond this (hysteresis so a chunk at the edge doesn't reload every frame). */
const UNLOAD_DISTANCE = 460;
/** Full-detail chunk meshes within this distance, the decimated ones beyond. */
const LOD0_DISTANCE = 140;
/** A knocked prop is matched to the nearest drawn prop within this distance, metres. */
const KNOCK_MATCH = 0.6;
/** Lift that keeps a table tipped on its side resting on the ground (half its width), metres. */
const TIPPED_LIFT = 0.32;
/** Instanced props of a chunk are drawn within this distance of it. */
const PROP_DISTANCE = 220;

/** Materials whose colour comes from each instance (props) or each vehicle (paint). */
const TINTED = /^M_(tint_|paint$)/;
/** Surfaces that roof a road: the tunnel's ceiling, and the bridge deck's underside (retaining wall). */
const COVER = /^M_(tunnel_ceiling|retaining_wall)$/;

interface ChunkState {
  index: number;
  center: Vector3;
  radius: number;
  file: string;
  /** Loaded scenery, or undefined. */
  group?: Group | undefined;
  lod0: Object3D[];
  lod1: Object3D[];
  /** Meshes that roof a road (see COVER). */
  cover: Mesh[];
  loading: boolean;
  props?: Group | undefined;
  proxy?: Object3D;
}

/**
 * A track's static scenery. Chunks stream in and out around the camera; an always-loaded proxy stands
 * in for chunks that aren't loaded. Chunk meshes carry their baked sky and bounce light in COLOR_0
 * and get shared materials (materials.glb) whose indirect diffuse light is that colour, scaled.
 */
export class TrackView {
  readonly root = new Group();
  private readonly chunks: ChunkState[];
  private readonly bakedMaterials = new Map<string, Material>();
  private readonly propsByChunk: TrackProp[][];
  private readonly propModels = new Map<string, GLTF>();
  private readonly scratch = new Vector3();
  /** Props a bike knocked over: drawn on their side. */
  private readonly knocked = new Set<TrackProp>();
  private readonly ray = new Raycaster();
  private readonly hits: Intersection[] = [];

  private constructor(
    readonly track: TrackMeta,
    readonly folder: string,
    private readonly assets: AssetLibrary,
    private readonly materials: ReadonlyMap<string, Material>,
  ) {
    this.root.name = `track:${track.id}`;
    this.chunks = track.render.chunks.map((c, index) => ({
      index,
      center: new Vector3(...c.center),
      radius: c.radius,
      file: c.file,
      lod0: [],
      lod1: [],
      cover: [],
      loading: false,
    }));
    // Each prop belongs to the chunk whose centre is nearest.
    this.propsByChunk = this.chunks.map(() => []);
    for (const p of track.render.props) {
      let best = 0;
      let bestD = Infinity;
      this.chunks.forEach((c, i) => {
        const d = (c.center.x - p.position[0]) ** 2 + (c.center.z - p.position[2]) ** 2;
        if (d < bestD) {
          bestD = d;
          best = i;
        }
      });
      this.propsByChunk[best]!.push(p);
    }
  }

  /** Fetch and validate track.json, then load the shared materials, the proxy and the prop models. */
  static async load(id: string, assets: AssetLibrary): Promise<TrackView> {
    const folder = `tracks/${id}`;
    const res = await fetch(`${BASE}${folder}/track.json`);
    if (!res.ok) throw new Error(`track ${id}: ${res.status} ${res.statusText}`);
    const track = parseTrack(await res.json());
    const matsGltf = await assets.load(`${folder}/materials.glb`);
    const materials = new Map<string, Material>();
    matsGltf.scene.traverse((n) => {
      if (n instanceof Mesh) materials.set((n.material as Material).name, n.material as Material);
    });
    const view = new TrackView(track, folder, assets, materials);
    await Promise.all([view.loadProxy(), view.loadPropModels()]);
    return view;
  }

  /** Stream chunks and pick detail levels for a camera at `eye`. */
  update(eye: Vector3): void {
    for (const c of this.chunks) {
      const d = Math.max(0, Math.hypot(eye.x - c.center.x, eye.z - c.center.z) - c.radius);
      if (!c.group && !c.loading && d < LOAD_DISTANCE) void this.loadChunk(c);
      if (c.group && d > UNLOAD_DISTANCE) this.unloadChunk(c);
      if (c.group) {
        const near = d < LOD0_DISTANCE;
        for (const n of c.lod0) n.visible = near;
        for (const n of c.lod1) n.visible = !near;
        if (c.props) c.props.visible = d < PROP_DISTANCE;
      }
      if (c.proxy) c.proxy.visible = !c.group;
    }
  }

  /** A prop model, once loaded. */
  propModel(model: string): GLTF | undefined {
    return this.propModels.get(model);
  }

  /**
   * Height of the roof over `at` (a tunnel ceiling or a bridge deck), metres above it, or Infinity
   * with open sky within `max`. Only loaded chunks count.
   */
  roofAbove(at: Vector3, max = 12): number {
    this.ray.set(at, UP);
    this.ray.far = max;
    let best = Infinity;
    for (const c of this.chunks) {
      if (!c.group || !c.cover.length) continue;
      if ((at.x - c.center.x) ** 2 + (at.z - c.center.z) ** 2 > (c.radius + max) ** 2) continue;
      for (const hit of this.ray.intersectObjects(c.cover, false, this.hits))
        best = Math.min(best, hit.distance);
      this.hits.length = 0;
    }
    return best;
  }

  /** Number of chunks currently loaded (for the debug overlay). */
  get loadedChunks(): number {
    return this.chunks.filter((c) => c.group).length;
  }

  // ---- loading

  private async loadProxy(): Promise<void> {
    const gltf = await this.assets.load(`${this.folder}/${this.track.render.proxy}`);
    const proxy = gltf.scene;
    proxy.traverse((n) => {
      if (!(n instanceof Mesh)) return;
      n.material = this.materials.get((n.material as Material).name) ?? n.material;
      n.receiveShadow = true;
      // A chunk's proxy is one mesh, or a group of meshes when it has several materials.
      const own = /^proxy_(\d+)$/.exec(n.name);
      const parent = /^proxy_(\d+)$/.exec(n.parent?.name ?? '');
      if (own) this.chunks[Number(own[1])]!.proxy = n;
      else if (parent) this.chunks[Number(parent[1])]!.proxy = n.parent!;
    });
    this.root.add(proxy);
  }

  private async loadPropModels(): Promise<void> {
    const models = [...new Set(this.track.render.props.map((p) => p.model))];
    await Promise.all(
      models.map(async (m) => {
        const gltf = await this.assets.load(`${this.folder}/props/${m}.glb`);
        gltf.scene.updateMatrixWorld(true);
        this.propModels.set(m, gltf);
      }),
    );
  }

  private async loadChunk(c: ChunkState): Promise<void> {
    c.loading = true;
    try {
      const gltf = await this.assets.loadOnce(`${this.folder}/${c.file}`);
      const group = new Group();
      group.name = `chunk_${c.index}`;
      group.add(gltf.scene);
      c.lod0 = [];
      c.lod1 = [];
      c.cover = [];
      gltf.scene.traverse((n) => {
        if (/_lod0$/.test(n.name)) c.lod0.push(n);
        else if (/_lod1$/.test(n.name)) c.lod1.push(n);
        if (!(n instanceof Mesh)) return;
        if (COVER.test((n.material as Material).name)) c.cover.push(n);
        n.material = this.baked((n.material as Material).name);
        n.castShadow = true;
        n.receiveShadow = true;
      });
      c.props = this.buildProps(c.index);
      group.add(c.props);
      c.group = group;
      this.root.add(group);
    } finally {
      c.loading = false;
    }
  }

  private unloadChunk(c: ChunkState): void {
    if (!c.group) return;
    this.root.remove(c.group);
    c.group.traverse((n) => {
      // Chunk geometry is the chunk's own; prop geometry and every material are shared.
      if (n instanceof Mesh && !(n instanceof InstancedMesh)) (n.geometry as BufferGeometry).dispose();
      if (n instanceof InstancedMesh) n.dispose();
    });
    c.group = undefined;
    c.props = undefined;
    c.lod0 = [];
    c.lod1 = [];
    c.cover = [];
  }

  /**
   * The shared material `name` with its sky and bounce light taken from the baked vertex colour.
   */
  private baked(name: string): Material {
    let mat = this.bakedMaterials.get(name);
    if (mat) return mat;
    const src = this.materials.get(name);
    const node = new MeshStandardNodeMaterial();
    if (src instanceof MeshStandardMaterial) {
      node.name = src.name;
      node.color.copy(src.color);
      node.map = src.map;
      node.roughness = src.roughness;
      node.roughnessMap = src.roughnessMap;
      node.metalness = src.metalness;
      node.metalnessMap = src.metalnessMap;
      node.normalMap = src.normalMap;
      node.normalScale.copy(src.normalScale);
      node.emissive.copy(src.emissive);
      node.emissiveMap = src.emissiveMap;
      node.emissiveIntensity = src.emissiveIntensity;
      node.transparent = src.transparent;
      node.opacity = src.opacity;
      node.alphaTest = src.alphaTest;
      node.side = src.side;
    } else {
      node.name = name;
    }
    // Matte surfaces take all their sky and bounce light from the bake; only glossy and metal ones
    // keep the environment, for its reflections. (envMapIntensity can't do this: node materials
    // ignore it when the environment comes from the scene.)
    const glossy = node.metalness > 0.5 || node.roughness < 0.2;
    if (!glossy) node.setupEnvironment = () => null;
    // Cycles' diffuse light pass is the radiance of a white surface, irradiance / π; three divides
    // the irradiance it is given by π (Lambert), so the bake goes in times π.
    const scale = this.track.render.lighting.bakedLightScale * Math.PI;
    node.setupLightMap = () => new IrradianceNode(vertexColor().rgb.mul(scale));
    mat = node;
    this.bakedMaterials.set(name, mat);
    return mat;
  }

  /**
   * A bike knocked over the prop standing at (x, z): from now on it lies on its side. The sim only
   * knocks small furniture, so the nearest prop within reach is the one.
   */
  knock(x: number, z: number): void {
    let found: { prop: TrackProp; chunk: number } | undefined;
    let bestD = KNOCK_MATCH ** 2;
    this.propsByChunk.forEach((list, chunk) => {
      for (const prop of list) {
        const d = (prop.position[0] - x) ** 2 + (prop.position[2] - z) ** 2;
        if (d < bestD && !this.knocked.has(prop)) {
          bestD = d;
          found = { prop, chunk };
        }
      }
    });
    if (!found) return;
    this.knocked.add(found.prop);
    const c = this.chunks[found.chunk]!;
    if (!c.group || !c.props) return;
    const visible = c.props.visible;
    c.group.remove(c.props);
    c.props.traverse((n) => {
      if (n instanceof InstancedMesh) n.dispose();
    });
    c.props = this.buildProps(c.index);
    c.props.visible = visible;
    c.group.add(c.props);
  }

  /** One InstancedMesh per prop model part for the props of chunk `index`, with per-instance paint. */
  private buildProps(index: number): Group {
    const group = new Group();
    const byModel = new Map<string, TrackProp[]>();
    for (const p of this.propsByChunk[index]!) {
      const list = byModel.get(p.model) ?? [];
      list.push(p);
      byModel.set(p.model, list);
    }
    const place = new Matrix4();
    const q = new Quaternion();
    const one = new Vector3(1, 1, 1);
    const up = new Vector3(0, 1, 0);
    const side = new Vector3(1, 0, 0);
    const tip = new Quaternion();
    const color = new Color();
    for (const [model, list] of byModel) {
      const gltf = this.propModels.get(model);
      if (!gltf) continue;
      gltf.scene.traverse((n) => {
        if (!(n instanceof Mesh)) return;
        const parts = Array.isArray(n.material) ? n.material : [n.material];
        // A traffic light's lamps and countdown are drawn live (SignalsView).
        if (parts.some((m: Material) => LIVE_SIGNAL_PART.test(m.name))) return;
        const mesh = new InstancedMesh(n.geometry, n.material, list.length);
        mesh.name = `${model}:${n.name}`;
        const tinted = parts.some((m: Material) => TINTED.test(m.name));
        list.forEach((p, i) => {
          const down = this.knocked.has(p);
          q.setFromAxisAngle(up, p.yaw);
          // Knocked over: tipped onto its side about its own across axis, resting on the ground.
          if (down) q.multiply(tip.setFromAxisAngle(side, Math.PI / 2));
          place.compose(
            this.scratch.set(p.position[0], p.position[1] + (down ? TIPPED_LIFT : 0), p.position[2]),
            q,
            one,
          );
          mesh.setMatrixAt(i, place.multiply(n.matrixWorld));
          if (tinted) mesh.setColorAt(i, p.color ? color.setRGB(...p.color) : color.set(0xffffff));
        });
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        mesh.computeBoundingSphere();
        group.add(mesh);
      });
    }
    return group;
  }
}
