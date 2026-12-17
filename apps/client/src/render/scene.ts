import { RIDER_HALF_EXTENTS } from '@street-rash/sim';
import {
  BoxGeometry,
  Color,
  DirectionalLight,
  Fog,
  GridHelper,
  HemisphereLight,
  Mesh,
  MeshStandardMaterial,
  PerspectiveCamera,
  PlaneGeometry,
  Scene,
} from 'three';
import { WebGPURenderer } from 'three/webgpu';

export interface GameView {
  renderer: WebGPURenderer;
  scene: Scene;
  camera: PerspectiveCamera;
  sun: DirectionalLight;
  riders: Mesh[];
  /** 'WebGPU' or 'WebGL2' — WebGPURenderer falls back automatically. */
  backend: string;
}

const PLAYER_COLOR = 0xff5a1f;
const OPPONENT_COLOR = 0x3b82f6;

/** Test scene: ground, sky, sun with shadows, and one box per rider. */
export async function createView(canvas: HTMLCanvasElement, riderCount: number): Promise<GameView> {
  const renderer = new WebGPURenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(window.innerWidth, window.innerHeight, false);
  renderer.shadowMap.enabled = true;
  await renderer.init();
  const backend = 'isWebGPUBackend' in renderer.backend ? 'WebGPU' : 'WebGL2';

  const scene = new Scene();
  scene.background = new Color(0x9fc7e8);
  scene.fog = new Fog(0x9fc7e8, 80, 400);

  const camera = new PerspectiveCamera(65, window.innerWidth / window.innerHeight, 0.1, 1000);

  scene.add(new HemisphereLight(0xdfefff, 0x5a4a3a, 1.2));
  const sun = new DirectionalLight(0xfff1dd, 2.5);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  const s = sun.shadow.camera;
  s.left = -40;
  s.right = 40;
  s.top = 40;
  s.bottom = -40;
  s.near = 1;
  s.far = 200;
  scene.add(sun, sun.target);

  const ground = new Mesh(
    new PlaneGeometry(1000, 1000),
    new MeshStandardMaterial({ color: 0x55585c }),
  );
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  scene.add(ground);
  const grid = new GridHelper(1000, 250, 0x8a8f96, 0x6b7077);
  grid.position.y = 0.01;
  scene.add(grid);

  const { x, y, z } = RIDER_HALF_EXTENTS;
  const geometry = new BoxGeometry(x * 2, y * 2, z * 2);
  const riders: Mesh[] = [];
  for (let i = 0; i < riderCount; i++) {
    const mesh = new Mesh(
      geometry,
      new MeshStandardMaterial({ color: i === 0 ? PLAYER_COLOR : OPPONENT_COLOR, roughness: 0.6 }),
    );
    mesh.castShadow = true;
    riders.push(mesh);
    scene.add(mesh);
  }

  window.addEventListener('resize', () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight, false);
  });

  return { renderer, scene, camera, sun, riders, backend };
}
