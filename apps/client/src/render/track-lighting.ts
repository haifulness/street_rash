import type { TrackMeta } from '@street-rash/track-format';
import {
  AgXToneMapping,
  Color,
  DirectionalLight,
  EquirectangularReflectionMapping,
  Fog,
  type Light,
  type PerspectiveCamera,
  type Scene,
} from 'three';
import { CSMShadowNode } from 'three/addons/csm/CSMShadowNode.js';
import { HDRLoader } from 'three/addons/loaders/HDRLoader.js';
import { LUTCubeLoader } from 'three/addons/loaders/LUTCubeLoader.js';
import { lut3D } from 'three/addons/tsl/display/Lut3DNode.js';
import { float, pass, renderOutput, texture3D } from 'three/tsl';
import { RenderPipeline, type WebGPURenderer } from 'three/webgpu';

const BASE = `${import.meta.env.BASE_URL}assets/`;
/** Distance covered by the shadow cascades; beyond it the baked light carries the scene. */
const SHADOW_FAR = 260;
/** Extra exposure under a roof (tunnel, bridge deck) once the eye has adjusted, stops. */
const ROOFED_STOPS = 1.1;
/** How quickly the eye adjusts, 1/s: slowly to the dark, quicker back to daylight. */
const DARK_ADAPT_RATE = 1.2;
const LIGHT_ADAPT_RATE = 2.6;

/**
 * Eye adaptation as stops of extra exposure: eases up under a roof and back down outside, faster on
 * the way out so a tunnel exit glares only briefly.
 */
export class ExposureAdapter {
  stops = 0;

  update(roofed: boolean, dt: number): number {
    const target = roofed ? ROOFED_STOPS : 0;
    const rate = target > this.stops ? DARK_ADAPT_RATE : LIGHT_ADAPT_RATE;
    this.stops += (target - this.stops) * (1 - Math.exp(-rate * dt));
    return this.stops;
  }
}

export interface TrackLighting {
  sun: DirectionalLight;
  /** Draws a frame: scene, tone mapping and sRGB, then the colour grade. */
  render: () => void;
  /** Adjust the exposure for the camera being under a roof or not, `dt` seconds on. */
  adapt: (roofed: boolean, dt: number) => void;
}

/**
 * The track's sky, sun and grade, matching its Cycles reference: the HDRI (sun removed) lights and
 * reflects, a cascaded-shadow sun stands in for the removed sun, AgX at the baked exposure, then the
 * display-referred LUT.
 */
export async function setupTrackLighting(
  renderer: WebGPURenderer,
  scene: Scene,
  camera: PerspectiveCamera,
  track: TrackMeta,
  folder: string,
): Promise<TrackLighting> {
  const { lighting } = track.render;
  renderer.toneMapping = AgXToneMapping;
  renderer.toneMappingExposure = 2 ** lighting.exposure;

  // Earlier lights (the proving ground's) would double the sky.
  scene.children.filter((c) => (c as Light).isLight).forEach((l) => scene.remove(l));

  const [env, lut] = await Promise.all([
    new HDRLoader().loadAsync(`${BASE}${folder}/${lighting.environment.hdri}`),
    lighting.lut ? new LUTCubeLoader().loadAsync(`${BASE}${folder}/${lighting.lut}`) : undefined,
  ]);
  env.mapping = EquirectangularReflectionMapping;
  scene.environment = env;
  scene.background = env;
  scene.environmentIntensity = lighting.environment.intensity;
  scene.backgroundIntensity = lighting.environment.intensity;
  // Blender's equirect seam sits half a turn from three's.
  scene.environmentRotation.y = Math.PI;
  scene.backgroundRotation.y = Math.PI;
  // Late-afternoon haze, the colour of the sky near the horizon.
  scene.fog = new Fog(new Color(0.62, 0.6, 0.56), 180, 900);
  camera.far = 1200;
  camera.updateProjectionMatrix();

  const sun = new DirectionalLight(new Color().setRGB(...lighting.sun.color), lighting.sun.intensity);
  sun.position.set(...lighting.sun.direction).multiplyScalar(200);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.04;
  sun.shadow.camera.near = 1;
  sun.shadow.camera.far = 600;
  const csm = new CSMShadowNode(sun, { cascades: 3, maxFar: SHADOW_FAR, mode: 'practical', lightMargin: 120 });
  csm.fade = true;
  sun.shadow.shadowNode = csm;
  scene.add(sun, sun.target);

  const pipeline = new RenderPipeline(renderer);
  const display = renderOutput(pass(scene, camera));
  // Tone mapping and sRGB happen in `display`, before the grade, which works on display values.
  pipeline.outputColorTransform = false;
  pipeline.outputNode = lut ? lut3D(display, texture3D(lut.texture3D), lut.size, float(1)) : display;
  const eye = new ExposureAdapter();
  return {
    sun,
    render: () => pipeline.render(),
    adapt: (roofed, dt) => {
      renderer.toneMappingExposure = 2 ** (lighting.exposure + eye.update(roofed, dt));
    },
  };
}
