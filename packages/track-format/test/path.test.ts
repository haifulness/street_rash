import { describe, expect, it } from 'vitest';
import { Path } from '../src';
import { squareTrack } from '../src/testing';

describe('Path', () => {
  const loop = new Path(squareTrack().centerline, true);

  it('measures a closed loop including the closing segment', () => {
    expect(loop.length).toBeCloseTo(400);
    expect(new Path(squareTrack().centerline, false).length).toBeCloseTo(300);
  });

  it('samples points and wraps past the end', () => {
    expect(loop.pointAt(150)).toMatchObject({ x: -50, z: -100 });
    expect(loop.pointAt(450)).toMatchObject({ x: 0, z: -50 });
    expect(loop.pointAt(-50)).toMatchObject({ x: -50, z: 0 });
  });

  it('gives the heading as a sim yaw', () => {
    expect(loop.yawAt(10)).toBeCloseTo(0); // toward -Z
    expect(loop.yawAt(110)).toBeCloseTo(Math.PI / 2); // toward -X: a left turn
  });

  it('projects with distance along and signed lateral offset', () => {
    const p = loop.project(2, -30); // 2 m right of the first leg
    expect(p.s).toBeCloseTo(30);
    expect(p.lateral).toBeCloseTo(2);
    expect(loop.project(-3, -60).lateral).toBeCloseTo(-3);
  });

  it('takes the short way round for deltas on a loop', () => {
    expect(loop.delta(390, 10)).toBeCloseTo(20);
    expect(loop.delta(10, 390)).toBeCloseTo(-20);
  });
});
