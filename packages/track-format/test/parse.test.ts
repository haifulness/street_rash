import { describe, expect, it } from 'vitest';
import { parseTrack, TrackFormatError } from '../src';
import {
  figureEightTrack,
  forkTrack,
  junctionTrack,
  ovalForkTrack,
  ovalTrack,
  squareTrack,
} from '../src/testing';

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

  it('accepts every test track', () => {
    for (const t of [
      ovalTrack(),
      forkTrack(),
      junctionTrack(),
      figureEightTrack(),
      ovalForkTrack(),
    ])
      expect(issuesOf(t)).toEqual([]);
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
    expect(issuesOf({ ...squareTrack(), version: 3 }).join()).toMatch(/version/);
  });

  it('reads a version 1 track as a network with only the main route', () => {
    const { branches, sideStreets, junctions, ...v1 } = squareTrack();
    void [branches, sideStreets, junctions];
    const lanes = v1.lanes.map(({ closed, next, ...l }) => (void [closed, next], l));
    const t = parseTrack({ ...v1, version: 1, lanes });
    expect(t.version).toBe(2);
    expect(t.branches).toEqual([]);
    expect(t.junctions).toEqual([]);
    expect(t.lanes[0]).toMatchObject({ closed: true, next: [] });
  });

  it('rejects a branch whose ends are away from the route', () => {
    const t = squareTrack();
    t.branches = [
      {
        id: 'cut',
        kind: 'alley',
        points: [
          [0, 0, -20],
          [-50, 0, -50],
          [-100, 0, -80],
        ],
        racingLine: [
          [0, 0, -20],
          [-100, 0, -80],
        ],
        halfWidth: 1.5,
        from: 20,
        to: 140, // 40 m along the second leg: (-40, 0, -100), far from where the branch ends
      },
    ];
    expect(issuesOf(t)).toContainEqual(expect.stringMatching(/branches\.cut: its to end is/));
  });

  it('rejects a gate on a stretch of route a branch skips', () => {
    const t = forkTrack();
    t.checkpoints[1] = { position: [0, 0, -50], yaw: 0, halfWidth: 6 };
    expect(issuesOf(t)).toEqual([
      'checkpoints.1: on the stretch of route that branch "alley" skips',
    ]);
  });

  it('rejects junctions and lanes that name paths that do not exist', () => {
    const t = squareTrack();
    t.junctions = [{ id: 'j1', position: [0, 0, 0], paths: ['route', 'nowhere'] }];
    t.lanes[0]!.next = ['lane_99'];
    expect(issuesOf(t).sort()).toEqual([
      'junctions.j1: unknown path "nowhere"',
      'lanes.lane_01: unknown next lane "lane_99"',
    ]);
  });
});
