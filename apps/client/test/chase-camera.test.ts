import { Object3D, PerspectiveCamera } from 'three';
import { describe, expect, it } from 'vitest';
import { ChaseCamera } from '../src/render/chase-camera';

const bikeAt = (x: number, z: number, yaw = 0) => {
  const o = new Object3D();
  o.position.set(x, 0.5, z);
  o.rotation.y = yaw;
  return o;
};

describe('ChaseCamera', () => {
  it('sits behind and above the bike, looking ahead', () => {
    const camera = new PerspectiveCamera();
    const chase = new ChaseCamera(camera);
    chase.update(bikeAt(0, 0), 0, false, 1 / 60);
    expect(camera.position.z).toBeGreaterThan(5); // bike faces -Z, so behind is +Z
    expect(camera.position.y).toBeGreaterThan(2);
    expect(Math.abs(camera.position.x)).toBeLessThan(1e-6);
  });

  it('keeps the same distance behind a fast bike instead of trailing', () => {
    const camera = new PerspectiveCamera();
    const chase = new ChaseCamera(camera);
    chase.update(bikeAt(0, 0), 40, false, 1 / 60);
    const gap = camera.position.z - 0;
    chase.update(bikeAt(0, -0.67), 40, false, 1 / 60); // one frame at 40 m/s
    expect(camera.position.z - -0.67).toBeCloseTo(gap, 5);
  });

  it('swings round smoothly when the bike turns, and snaps on request', () => {
    const camera = new PerspectiveCamera();
    const chase = new ChaseCamera(camera);
    chase.update(bikeAt(0, 0), 0, false, 1 / 60);
    const turned = bikeAt(0, 0, -Math.PI / 2); // now facing +X
    chase.update(turned, 0, false, 1 / 60);
    expect(camera.position.z).toBeGreaterThan(4); // still mostly behind the old heading
    for (let i = 0; i < 120; i++) chase.update(turned, 0, false, 1 / 60);
    expect(camera.position.x).toBeLessThan(-4); // caught up: now behind the new heading
    chase.snap();
    chase.update(bikeAt(0, 0), 0, false, 1 / 60);
    expect(camera.position.z).toBeGreaterThan(5);
  });

  it('widens the field of view with speed and nitro', () => {
    const camera = new PerspectiveCamera();
    const chase = new ChaseCamera(camera);
    for (let i = 0; i < 300; i++) chase.update(bikeAt(0, 0), 0, false, 1 / 60);
    const still = camera.fov;
    for (let i = 0; i < 300; i++) chase.update(bikeAt(0, 0), 40, false, 1 / 60);
    const fast = camera.fov;
    for (let i = 0; i < 300; i++) chase.update(bikeAt(0, 0), 40, true, 1 / 60);
    expect(fast).toBeGreaterThan(still + 5);
    expect(camera.fov).toBeGreaterThan(fast + 3);
  });
});
