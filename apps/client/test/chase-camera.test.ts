import { Object3D, PerspectiveCamera, Vector3 } from 'three';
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

  it('pulls in in front of a wall behind the bike, and eases back out once clear', () => {
    const camera = new PerspectiveCamera();
    let wall = 3; // clear metres along the boom from the rider's eye (bike at y 0.5, eye 1.4 m above)
    const chase = new ChaseCamera(camera, (_from, _dir, max) => Math.min(max, wall));
    chase.update(bikeAt(0, 0), 0, false, 1 / 60);
    const blocked = camera.position.distanceTo(new Vector3(0, 1.9, 0));
    expect(blocked).toBeCloseTo(3, 5);
    wall = Infinity;
    chase.update(bikeAt(0, 0), 0, false, 1 / 60);
    const easing = camera.position.distanceTo(new Vector3(0, 1.9, 0));
    expect(easing).toBeGreaterThan(3);
    expect(easing).toBeLessThan(4);
    for (let i = 0; i < 300; i++) chase.update(bikeAt(0, 0), 0, false, 1 / 60);
    expect(camera.position.distanceTo(new Vector3(0, 1.9, 0))).toBeGreaterThan(5);
  });

  it('rides a shorter boom down a narrow lane, and lengthens it again on the open street', () => {
    const camera = new PerspectiveCamera();
    // Walls 1.8 m either side of the rider (sideways probes), the lane clear ahead and behind.
    let walls = 1.8;
    const chase = new ChaseCamera(camera, (_from, dir, max) =>
      Math.abs(dir.x) > 0.99 ? Math.min(max, walls) : max,
    );
    chase.update(bikeAt(0, 0), 0, false, 1 / 60);
    // Distance behind the rider; in the lane the camera also rides a little higher.
    expect(camera.position.z).toBeLessThan(3.7);
    const narrowHeight = camera.position.y;
    walls = Infinity;
    for (let i = 0; i < 300; i++) chase.update(bikeAt(0, 0), 0, false, 1 / 60);
    expect(camera.position.z).toBeGreaterThan(5);
    expect(narrowHeight).toBeGreaterThan(camera.position.y + 0.3);
  });

  it('rises over the rider when backed against a wall, instead of ending up in their head', () => {
    const camera = new PerspectiveCamera();
    // A wall 0.3 m behind the eye; open sky above.
    const chase = new ChaseCamera(camera, (_from, dir, max) => (dir.y > 0.99 ? max : Math.min(max, 0.3)));
    chase.update(bikeAt(0, 0), 0, false, 1 / 60);
    expect(camera.position.y).toBeGreaterThan(1.9 + 1.5);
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
