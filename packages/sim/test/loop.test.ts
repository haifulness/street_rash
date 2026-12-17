import { describe, expect, it } from 'vitest';
import { FixedStepLoop, Rng, sanitizeInput } from '../src';

describe('FixedStepLoop', () => {
  it('runs one step per fixed dt and carries the remainder', () => {
    const loop = new FixedStepLoop(0.1);
    let steps = 0;
    const alpha = loop.advance(0.25, () => steps++);
    expect(steps).toBe(2);
    expect(alpha).toBeCloseTo(0.5);
    loop.advance(0.05, () => steps++);
    expect(steps).toBe(3);
  });

  it('caps steps after a long stall and discards the backlog', () => {
    const loop = new FixedStepLoop(0.1, 5);
    let steps = 0;
    const alpha = loop.advance(10, () => steps++);
    expect(steps).toBe(5);
    expect(alpha).toBeGreaterThanOrEqual(0);
    expect(alpha).toBeLessThan(1);
    steps = 0;
    loop.advance(0.1, () => steps++);
    expect(steps).toBe(1);
  });

  it('ignores negative frame time', () => {
    const loop = new FixedStepLoop(0.1);
    let steps = 0;
    loop.advance(-1, () => steps++);
    expect(steps).toBe(0);
  });
});

describe('Rng', () => {
  it('is reproducible per seed and stays in [0, 1)', () => {
    const a = new Rng(99);
    const b = new Rng(99);
    const seqA = Array.from({ length: 1000 }, () => a.next());
    const seqB = Array.from({ length: 1000 }, () => b.next());
    expect(seqA).toEqual(seqB);
    expect(seqA.every((v) => v >= 0 && v < 1)).toBe(true);
    expect(new Rng(100).next()).not.toBe(seqA[0]);
  });
});

describe('sanitizeInput', () => {
  it('clamps ranges and replaces non-finite values', () => {
    expect(
      sanitizeInput({
        throttle: 2,
        brake: -1,
        steer: Number.POSITIVE_INFINITY,
        swing: true,
        nitro: false,
      }),
    ).toEqual({ throttle: 1, brake: 0, steer: 0, swing: true, nitro: false });
    expect(
      sanitizeInput({ throttle: 0.5, brake: 0, steer: -3, swing: false, nitro: true }).steer,
    ).toBe(-1);
  });
});
