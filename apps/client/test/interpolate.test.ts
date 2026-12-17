import { Object3D } from 'three';
import { describe, expect, it } from 'vitest';
import { applyInterpolated } from '../src/render/interpolate';

describe('applyInterpolated', () => {
  it('blends position and rotation between two snapshots', () => {
    const s = Math.SQRT1_2;
    const prev = { tick: 1, riders: new Float64Array([0, 0, 0, 0, 0, 0, 1]) };
    // 90° about Y
    const curr = { tick: 2, riders: new Float64Array([10, 2, -4, 0, s, 0, s]) };
    const obj = new Object3D();
    applyInterpolated(prev, curr, 0.5, [obj]);
    expect(obj.position.toArray()).toEqual([5, 1, -2]);
    const angle = 2 * Math.acos(obj.quaternion.w);
    expect(angle).toBeCloseTo(Math.PI / 4);
  });
});
