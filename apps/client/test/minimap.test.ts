import { describe, expect, it } from 'vitest';
import { mapTransform, toMap } from '../src/ui/minimap';

describe('minimap projection', () => {
  const size = 200;
  const centre = (yaw: number) => mapTransform(10, -20, yaw, 2, size);

  it('puts the player in the middle', () => {
    const [x, y] = toMap(centre(0.7), 10, -20);
    expect(x).toBeCloseTo(size / 2);
    expect(y).toBeCloseTo(size / 2);
  });

  it('turns with the player: ahead is up and right is right, whichever way they face', () => {
    for (const yaw of [0, Math.PI / 2, -2.4]) {
      const m = centre(yaw);
      // 10 m ahead along (−sin θ, −cos θ) and 10 m to the right along (cos θ, −sin θ).
      const ahead = toMap(m, 10 - 10 * Math.sin(yaw), -20 - 10 * Math.cos(yaw));
      const right = toMap(m, 10 + 10 * Math.cos(yaw), -20 - 10 * Math.sin(yaw));
      expect(ahead[0]).toBeCloseTo(size / 2);
      expect(ahead[1]).toBeCloseTo(size / 2 - 20);
      expect(right[0]).toBeCloseTo(size / 2 + 20);
      expect(right[1]).toBeCloseTo(size / 2);
    }
  });
});
