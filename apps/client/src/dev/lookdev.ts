/**
 * Look-dev page (dev only, /lookdev.html): the street corner from generators/lookdev.py rendered in the
 * browser beside the Cycles reference. Drag across the image to move the split; numbers show frame time.
 * Build its files with `pnpm assets:build lookdev`.
 */
import {
  AgXToneMapping,
  AnimationMixer,
  Color,
  DirectionalLight,
  EquirectangularReflectionMapping,
  Mesh,
  MeshStandardMaterial,
  PCFSoftShadowMap,
  PerspectiveCamera,
  Quaternion,
  Scene,
  SRGBColorSpace,
  TextureLoader,
  Vector3,
  type Object3D,
} from 'three';
import { HDRLoader } from 'three/addons/loaders/HDRLoader.js';
import { WebGPURenderer } from 'three/webgpu';
import { AssetLibrary, assetRoot, instantiate } from '../render/assets';
import { dressRider } from '../render/rider-view';

interface Placement {
  asset: string;
  position: [number, number, number];
  yaw: number;
  clip: string | null;
  time: number;
  attach?: string;
  parent?: number;
}

interface Layout {
  camera: {
    position: [number, number, number];
    target: [number, number, number];
    vfov: number;
    aspect: number;
  };
  sun: { direction: [number, number, number]; intensity: number; color: [number, number, number] };
  environment: { hdri: string; intensity: number };
  exposure: number;
  lightmap: { file: string; scale: number; uv: number };
  static: string;
  placements: Placement[];
}

const BASE = `${import.meta.env.BASE_URL}assets/`;
/** Folder of each asset kind under public/assets. */
const FOLDERS: Record<string, string> = {
  bike: 'bikes',
  rider: 'riders',
  agent: 'agents',
  car: 'vehicles',
  weapon: 'weapons',
};

function folderFor(asset: string): string {
  if (asset === 'rider') return FOLDERS['rider']!;
  if (asset.startsWith('agent_')) return FOLDERS['agent']!;
  if (asset.startsWith('car_')) return FOLDERS['car']!;
  if (asset.startsWith('weapon_')) return FOLDERS['weapon']!;
  return FOLDERS['bike']!;
}

async function main(): Promise<void> {
  const canvas = document.querySelector<HTMLCanvasElement>('#view')!;
  const info = document.querySelector<HTMLDivElement>('#info')!;
  const stage = document.querySelector<HTMLDivElement>('#stage')!;
  const reference = document.querySelector<HTMLImageElement>('#reference')!;

  const layout = (await (await fetch(`${BASE}lookdev/layout.json`)).json()) as Layout;
  reference.src = `${BASE}lookdev/reference.png`;

  const renderer = new WebGPURenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.toneMapping = AgXToneMapping;
  renderer.toneMappingExposure = 2 ** layout.exposure;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = PCFSoftShadowMap;
  await renderer.init();
  const backend = 'isWebGPUBackend' in renderer.backend ? 'WebGPU' : 'WebGL2';

  const scene = new Scene();
  const env = await new HDRLoader().loadAsync(`${BASE}lookdev/${layout.environment.hdri}`);
  env.mapping = EquirectangularReflectionMapping;
  scene.environment = env;
  scene.background = env;
  scene.environmentIntensity = layout.environment.intensity;
  scene.backgroundIntensity = layout.environment.intensity;
  // Blender's equirect seam sits half a turn from three's.
  scene.environmentRotation.y = Math.PI;
  scene.backgroundRotation.y = Math.PI;

  const sun = new DirectionalLight(new Color().setRGB(...layout.sun.color), layout.sun.intensity);
  sun.position.set(...layout.sun.direction).multiplyScalar(40);
  sun.castShadow = true;
  sun.shadow.mapSize.set(4096, 4096);
  sun.shadow.bias = -0.0003;
  sun.shadow.normalBias = 0.02;
  Object.assign(sun.shadow.camera, {
    left: -20,
    right: 20,
    top: 20,
    bottom: -20,
    near: 1,
    far: 100,
  });
  scene.add(sun, sun.target);

  const camera = new PerspectiveCamera(layout.camera.vfov, layout.camera.aspect, 0.1, 500);
  camera.position.set(...layout.camera.position);
  camera.lookAt(new Vector3(...layout.camera.target));

  const assets = await AssetLibrary.create(renderer);

  // Static street with its baked bounce light (lightmap on the second UV set).
  const [street, lightmap] = await Promise.all([
    assets.load(`lookdev/${layout.static}`),
    new TextureLoader().loadAsync(`${BASE}lookdev/${layout.lightmap.file}`),
  ]);
  lightmap.colorSpace = SRGBColorSpace;
  lightmap.flipY = false;
  lightmap.channel = layout.lightmap.uv;
  const lit = new Map<MeshStandardMaterial, MeshStandardMaterial>();
  street.scene.traverse((n) => {
    if (!(n instanceof Mesh)) return;
    n.castShadow = true;
    n.receiveShadow = true;
    const mat = n.material as MeshStandardMaterial;
    let copy = lit.get(mat);
    if (!copy) {
      copy = mat.clone();
      copy.lightMap = lightmap;
      copy.lightMapIntensity = layout.lightmap.scale;
      lit.set(mat, copy);
    }
    n.material = copy;
  });
  scene.add(street.scene);

  // Dynamic assets, posed like the reference frame.
  const roots: Object3D[] = [];
  const mixers: AnimationMixer[] = [];
  const yawQ = new Quaternion();
  for (const p of layout.placements) {
    const gltf = await assets.load(`${folderFor(p.asset)}/${p.asset}.glb`);
    const instance = instantiate(gltf);
    const root = assetRoot(instance);
    root.traverse((n) => {
      if (/_lod[12]$/.test(n.name)) n.visible = false;
      if (n.name.startsWith('upgrade_') && n.name !== 'upgrade_nitro_1') n.visible = false;
      if (n instanceof Mesh) {
        n.castShadow = true;
        n.receiveShadow = true;
      }
    });
    if (p.asset === 'rider') dressRider(root, 0);
    if (p.attach !== undefined && p.parent !== undefined) {
      const socket = roots[p.parent]!.getObjectByName(p.attach)!;
      socket.add(root);
      root.position.set(0, 0, 0);
    } else {
      scene.add(instance);
      root.position.set(...p.position);
      root.quaternion.premultiply(yawQ.setFromAxisAngle(new Vector3(0, 1, 0), p.yaw));
    }
    if (p.clip) {
      const clip = gltf.animations.find((a) => a.name === p.clip);
      if (clip) {
        const mixer = new AnimationMixer(root);
        mixer.clipAction(clip).play();
        mixer.setTime(p.time);
        mixers.push(mixer);
      }
    }
    roots.push(root);
  }

  // handles for poking at the scene from the console
  Object.assign(window, { lookdev: { renderer, scene, sun, camera, street: street.scene } });

  const resize = (): void => {
    const { width, height } = stage.getBoundingClientRect();
    renderer.setSize(width, height, false);
  };
  window.addEventListener('resize', resize);
  resize();
  stage.addEventListener('pointermove', (e) => {
    const r = stage.getBoundingClientRect();
    stage.style.setProperty('--split', `${(((e.clientX - r.left) / r.width) * 100).toFixed(1)}%`);
  });

  let frames = 0;
  let since = performance.now();
  await renderer.setAnimationLoop((now) => {
    renderer.render(scene, camera);
    frames++;
    if (now - since >= 1000) {
      const fps = (frames * 1000) / (now - since);
      info.textContent = `${backend} · ${fps.toFixed(0)} fps · ${(1000 / fps).toFixed(1)} ms\nleft: browser · right: Cycles reference (move the pointer to split)`;
      frames = 0;
      since = now;
    }
  });
}

main().catch((err: unknown) => {
  console.error(err);
  document.querySelector('#info')!.textContent =
    `Failed: ${err instanceof Error ? err.message : String(err)}`;
});
