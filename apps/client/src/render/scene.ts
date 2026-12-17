import { Color, DirectionalLight, Fog, HemisphereLight, PerspectiveCamera, Scene } from 'three';
import { WebGPURenderer } from 'three/webgpu';

export interface GameView {
  renderer: WebGPURenderer;
  scene: Scene;
  camera: PerspectiveCamera;
  sun: DirectionalLight;
  /** 'WebGPU' or 'WebGL2' — WebGPURenderer falls back automatically. */
  backend: string;
}

/** Renderer, sky, lights and camera. Content (map, bikes) is added by the caller. */
export async function createView(canvas: HTMLCanvasElement): Promise<GameView> {
  const renderer = new WebGPURenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(window.innerWidth, window.innerHeight, false);
  renderer.shadowMap.enabled = true;
  await renderer.init();
  const backend = 'isWebGPUBackend' in renderer.backend ? 'WebGPU' : 'WebGL2';

  const scene = new Scene();
  scene.background = new Color(0x9fc7e8);
  scene.fog = new Fog(0x9fc7e8, 120, 500);

  const camera = new PerspectiveCamera(62, window.innerWidth / window.innerHeight, 0.1, 1200);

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

  window.addEventListener('resize', () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight, false);
  });

  return { renderer, scene, camera, sun, backend };
}
