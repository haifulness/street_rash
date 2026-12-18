import { SNAPSHOT, SNAPSHOT_STRIDE } from '@street-rash/sim';
import { Object3D } from 'three';
import { describe, expect, it } from 'vitest';
import { applyInterpolatedPose, lerpField } from '../src/render/interpolate';

function snapshot(tick: number, riders: number[][]) {
  const data = new Float64Array(riders.length * SNAPSHOT_STRIDE);
  riders.forEach((r, i) => data.set(r, i * SNAPSHOT_STRIDE));
  return { tick, riders: data, agents: new Float32Array(0), signals: new Uint8Array(0) };
}

const s = Math.SQRT1_2;
// rider 0 moves and turns 90° about Y; rider 1 only changes lean
const prev = snapshot(1, [
  [0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0],
  [5, 0, 0, 0, 0, 0, 1, 0.2, 0, 0, 0, 0, 0],
]);
const curr = snapshot(2, [
  [10, 2, -4, 0, s, 0, s, 0, 0, 0, 0, 0, 0],
  [5, 0, 0, 0, 0, 0, 1, 0.6, 0, 0, 0, 0, 0],
]);

describe('interpolation', () => {
  it('blends a rider pose between two snapshots', () => {
    const obj = new Object3D();
    applyInterpolatedPose(prev, curr, 0.5, 0, obj);
    expect(obj.position.toArray()).toEqual([5, 1, -2]);
    expect(2 * Math.acos(obj.quaternion.w)).toBeCloseTo(Math.PI / 4);
  });

  it('blends any snapshot field for the right rider', () => {
    expect(lerpField(prev, curr, 0.25, 1, SNAPSHOT.LEAN)).toBeCloseTo(0.3);
    expect(lerpField(prev, curr, 1, 0, SNAPSHOT.POS)).toBe(10);
  });

  it('leaves the object alone for a rider that does not exist', () => {
    const obj = new Object3D();
    applyInterpolatedPose(prev, curr, 0.5, 5, obj);
    expect(obj.position.toArray()).toEqual([0, 0, 0]);
  });
});
