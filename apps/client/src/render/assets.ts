import type { Object3D } from 'three';
import { GLTFLoader, type GLTF } from 'three/addons/loaders/GLTFLoader.js';
import { KTX2Loader } from 'three/addons/loaders/KTX2Loader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { clone as cloneSkinned } from 'three/addons/utils/SkeletonUtils.js';
import type { WebGPURenderer } from 'three/webgpu';

const BASE = import.meta.env.BASE_URL;

/**
 * Runtime models built by `pnpm assets:build` (public/assets). Loads each file once; callers get clones.
 * `has` checks the build manifest so missing models fall back without a failed request.
 */
export class AssetLibrary {
  private readonly cache = new Map<string, Promise<GLTF>>();

  private constructor(
    private readonly loader: GLTFLoader,
    private readonly models: ReadonlySet<string>,
  ) {}

  /**
   * The renderer must be initialised: KTX2 transcoding targets the formats it supports. The Basis
   * transcoder ships with three and is bundled by Vite.
   */
  static async create(renderer: WebGPURenderer): Promise<AssetLibrary> {
    const ktx2 = new KTX2Loader().detectSupport(renderer);
    const loader = new GLTFLoader().setKTX2Loader(ktx2).setMeshoptDecoder(MeshoptDecoder);
    let models: string[] = [];
    try {
      const res = await fetch(`${BASE}assets/manifest.json`);
      if (res.ok) models = ((await res.json()) as { models: string[] }).models;
    } catch {
      // no built assets: every model falls back to its placeholder
    }
    return new AssetLibrary(loader, new Set(models));
  }

  has(path: string): boolean {
    return this.models.has(path);
  }

  /** Loads (once) a model by its path under public/assets, e.g. `bikes/sparrow-110.glb`. */
  load(path: string): Promise<GLTF> {
    let entry = this.cache.get(path);
    if (!entry) {
      entry = this.loader.loadAsync(`${BASE}assets/${path}`);
      this.cache.set(path, entry);
    }
    return entry;
  }

  /** Loads a model without keeping it: for streamed content the caller disposes of. */
  loadOnce(path: string): Promise<GLTF> {
    return this.loader.loadAsync(`${BASE}assets/${path}`);
  }

  /** Loads the model if it is built, else resolves to undefined. */
  async tryLoad(path: string): Promise<GLTF | undefined> {
    return this.has(path) ? this.load(path) : undefined;
  }
}

/** A deep copy of a model's scene that keeps skinned meshes bound to their own copied skeleton. */
export function instantiate(gltf: GLTF): Object3D {
  return cloneSkinned(gltf.scene);
}

/** The asset's root node: the scene child that carries the `asset_type` extra. */
export function assetRoot(scene: Object3D): Object3D {
  const root = scene.children.find((c) => 'asset_type' in c.userData);
  if (!root) throw new Error('model has no asset root (no asset_type extra)');
  return root;
}

const LOD_NAME = /_lod(\d)$/;

/**
 * Distance-based switching between `*_lodN` siblings, using the root's `lod_distances` extra.
 * Parts without coarser levels stay on their finest one.
 */
export class LodSwitch {
  private readonly levels: { node: Object3D; level: number; max: number }[] = [];
  private readonly distances: number[];
  private current = -1;

  constructor(root: Object3D) {
    this.distances = (root.userData['lod_distances'] as number[] | undefined) ?? [0];
    const maxByBase = new Map<string, number>();
    const found: { node: Object3D; base: string; level: number }[] = [];
    root.traverse((node) => {
      const m = LOD_NAME.exec(node.name);
      if (!m) return;
      const base = node.name.slice(0, m.index);
      const level = Number(m[1]);
      found.push({ node, base, level });
      maxByBase.set(base, Math.max(level, maxByBase.get(base) ?? 0));
    });
    for (const f of found)
      this.levels.push({ node: f.node, level: f.level, max: maxByBase.get(f.base)! });
    this.set(0);
  }

  update(distance: number): void {
    let level = 0;
    for (let i = 1; i < this.distances.length; i++) if (distance >= this.distances[i]!) level = i;
    if (level !== this.current) this.set(level);
  }

  private set(level: number): void {
    this.current = level;
    for (const l of this.levels) l.node.visible = l.level === Math.min(level, l.max);
  }
}
