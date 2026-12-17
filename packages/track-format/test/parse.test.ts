import { describe, expect, it } from 'vitest';
import { parseTrack, TrackFormatError } from '../src';
import { squareTrack } from '../src/testing';

const issuesOf = (data: unknown): string[] => {
  try {
    parseTrack(data);
    return [];
  } catch (e) {
    if (e instanceof TrackFormatError) return e.issues;
    throw e;
  }
};

describe('parseTrack', () => {
  it('accepts a valid track', () => {
    expect(parseTrack(squareTrack()).id).toBe('square');
  });

  it('rejects a track without the full starting grid', () => {
    const t = squareTrack();
    t.spawns = t.spawns.slice(0, 5);
    expect(issuesOf(t).join()).toMatch(/spawns/);
  });

  it('rejects a track without checkpoints', () => {
    const t = { ...squareTrack(), checkpoints: undefined };
    expect(issuesOf(t).join()).toMatch(/checkpoints/);
  });

  it('rejects too few checkpoints', () => {
    const t = squareTrack();
    t.checkpoints = t.checkpoints.slice(0, 2);
    expect(issuesOf(t).join()).toMatch(/checkpoints/);
  });

  it('rejects a grid slot ahead of the start line', () => {
    const t = squareTrack();
    t.spawns[3] = { position: [0, 0, -10], yaw: 0 };
    expect(issuesOf(t)).toEqual(['spawns.3: ahead of the start line by 10.0 m']);
  });

  it('rejects collision indices past the vertex list', () => {
    const t = squareTrack();
    t.collision.trimeshes[0]!.indices = [0, 1, 9];
    expect(issuesOf(t).join()).toMatch(/index out of range/);
  });

  it('rejects duplicate lane ids', () => {
    const t = squareTrack();
    t.lanes.push({ ...t.lanes[0]! });
    expect(issuesOf(t).join()).toMatch(/duplicate id "lane_01"/);
  });

  it('rejects a wrong format version', () => {
    expect(issuesOf({ ...squareTrack(), version: 2 }).join()).toMatch(/version/);
  });
});
