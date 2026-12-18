import type { TrackMeta, Vec3 } from './schema';

/** A minimal valid track: a 100 m square loop driven anticlockwise from above, start at the origin. */
export function squareTrack(): TrackMeta {
  // Driving order: from (0,0,0) toward -Z, then -X, +Z, +X.
  const loop: Vec3[] = [
    [0, 0, 0],
    [0, 0, -100],
    [-100, 0, -100],
    [-100, 0, 0],
  ];
  return {
    version: 2,
    id: 'square',
    name: 'Square',
    laps: 3,
    length: 400,
    centerline: loop,
    branches: [],
    sideStreets: [],
    junctions: [],
    racingLine: loop,
    spawns: Array.from({ length: 8 }, (_, i) => ({
      position: [i % 2 ? 1.5 : -1.5, 0, 4 + Math.floor(i / 2) * 4] as Vec3,
      yaw: 0,
    })),
    checkpoints: [
      { position: [0, 0, 0], yaw: 0, halfWidth: 6 },
      { position: [0, 0, -100], yaw: Math.PI / 2, halfWidth: 6 },
      { position: [-100, 0, -100], yaw: Math.PI, halfWidth: 6 },
    ],
    lanes: [{ id: 'lane_01', direction: 1, points: loop, speedLimit: 8, closed: true, next: [] }],
    plazas: [],
    sidewalks: [{ id: 'sidewalk_01', points: loop, closed: true }],
    crossings: [],
    cowZones: [],
    dogSpots: [],
    bumps: [],
    collision: {
      trimeshes: [
        {
          name: 'ground_col',
          surface: 'asphalt',
          vertices: [-200, 0, -200, 200, 0, -200, 200, 0, 200, -200, 0, 200],
          indices: [0, 2, 1, 0, 3, 2],
        },
      ],
      boxes: [],
    },
    agents: { cars: 0, scooters: 0, trucks: 0, pedestrians: 0, joggers: 0, dogs: 0, cows: 0 },
    render: {
      chunks: [],
      proxy: 'proxy.glb',
      props: [],
      lighting: {
        sun: { direction: [0, 1, 0], intensity: 3, color: [1, 1, 1] },
        environment: { hdri: 'env.hdr', intensity: 1 },
        exposure: 0,
        bakedLightScale: 1,
      },
    },
  };
}

/**
 * A 2-lane oval: two 150 m straights joined by 40 m-radius bends, driven anticlockwise from above,
 * start line at the origin heading -Z. Points every 2 m; a gate every 50 m; a flat ground plane.
 */
export function ovalTrack(): TrackMeta {
  const straight = 150;
  const radius = 40;
  const pts: Vec3[] = [];
  // Up the right-hand straight (x = 0) toward -Z, round the far bend, down x = -80, round the near bend.
  for (let d = 0; d < straight; d += 2) pts.push([0, 0, -d]);
  for (let a = 0; a < Math.PI; a += 2 / radius) {
    pts.push([-radius + radius * Math.cos(a), 0, -straight - radius * Math.sin(a)]);
  }
  for (let d = 0; d < straight; d += 2) pts.push([-2 * radius, 0, -straight + d]);
  for (let a = 0; a < Math.PI; a += 2 / radius) {
    pts.push([-radius - radius * Math.cos(a), 0, radius * Math.sin(a)]);
  }
  const length = 2 * straight + 2 * Math.PI * radius;
  const base = squareTrack();
  const gates = Array.from({ length: Math.floor(length / 50) }, (_, k) => {
    const i = Math.round((k * 50 * pts.length) / length) % pts.length;
    const p = pts[i]!;
    const q = pts[(i + 1) % pts.length]!;
    return { position: p, yaw: Math.atan2(-(q[0] - p[0]), -(q[2] - p[2])), halfWidth: 8 };
  });
  return {
    ...base,
    id: 'oval',
    name: 'Oval',
    length,
    roadHalfWidth: 5,
    centerline: pts,
    racingLine: pts,
    spawns: Array.from({ length: 8 }, (_, i) => ({
      position: [i % 2 ? 1.5 : -1.5, 0, 6 + Math.floor(i / 2) * 4] as Vec3,
      yaw: 0,
    })),
    checkpoints: gates,
    lanes: [
      {
        id: 'lane_01',
        direction: 1,
        points: pts.map(([x, y, z]) => [x + 2, y, z] as Vec3),
        speedLimit: 8,
        closed: true,
        next: [],
      },
    ],
    plazas: [],
    sidewalks: [
      { id: 'sidewalk_01', points: pts.map(([x, y, z]) => [x + 7, y, z] as Vec3), closed: true },
    ],
    collision: {
      trimeshes: [
        {
          name: 'ground_col',
          surface: 'asphalt',
          vertices: [-300, 0, -400, 300, 0, -400, 300, 0, 200, -300, 0, 200],
          indices: [0, 2, 1, 0, 3, 2],
        },
      ],
      boxes: [],
    },
  };
}

/**
 * The square track with a branch round the outside of its first leg: it leaves the route 20 m after
 * the start, swings 20 m out to the right (+X) and rejoins 80 m after the start. A 3 m alley.
 */
export function forkTrack(): TrackMeta {
  const base = squareTrack();
  const points: Vec3[] = [
    [0, 0, -20],
    [20, 0, -35],
    [20, 0, -65],
    [0, 0, -80],
  ];
  return {
    ...base,
    id: 'fork',
    name: 'Fork',
    branches: [
      { id: 'alley', kind: 'alley', points, racingLine: points, halfWidth: 1.5, from: 20, to: 80 },
    ],
  };
}

/** The square track with a 3 m side street leaving its first leg 50 m after the start, toward +X. */
export function junctionTrack(): TrackMeta {
  const base = squareTrack();
  return {
    ...base,
    id: 'junction',
    name: 'Junction',
    sideStreets: [
      {
        id: 'side',
        kind: 'street',
        points: [
          [4, 0, -50],
          [80, 0, -50],
        ],
        halfWidth: 3,
      },
    ],
    junctions: [{ id: 'j1', position: [0, 0, -50], paths: ['route', 'side'] }],
  };
}

/**
 * A figure-8 that crosses itself at the origin: the route passes there first on the ground (heading
 * +X) and again halfway round on a bridge 6 m up (heading -X). Points every 2° of the curve.
 */
export function figureEightTrack(): TrackMeta {
  const base = squareTrack();
  const pts: Vec3[] = [];
  for (let k = 0; k < 180; k++) {
    const t = (k / 180) * 2 * Math.PI;
    pts.push([100 * Math.sin(t), 3 - 3 * Math.cos(t), 60 * Math.sin(t) * Math.cos(t)]);
  }
  const yawAt = (i: number): number => {
    const p = pts[i]!;
    const q = pts[(i + 1) % pts.length]!;
    return Math.atan2(-(q[0] - p[0]), -(q[2] - p[2]));
  };
  // Gates every quarter: the start line on the ground at the crossing, and one on the bridge over it.
  const checkpoints = [0, 45, 90, 135].map((i) => ({
    position: pts[i]!,
    yaw: yawAt(i),
    halfWidth: 6,
  }));
  // The grid on the last stretch before the start line, about 4 m a slot.
  const spawns = Array.from({ length: 8 }, (_, k) => ({
    position: pts[178 - k]!,
    yaw: yawAt(178 - k),
  }));
  let length = 0;
  pts.forEach((p, i) => {
    const q = pts[(i + 1) % pts.length]!;
    length += Math.hypot(q[0] - p[0], q[2] - p[2]);
  });
  return {
    ...base,
    id: 'figure-eight',
    name: 'Figure eight',
    length,
    centerline: pts,
    racingLine: pts,
    checkpoints,
    spawns,
    lanes: [{ id: 'lane_01', direction: 1, points: pts, speedLimit: 8, closed: true, next: [] }],
    sidewalks: [],
  };
}

/**
 * The oval with an alley beside its first straight: it leaves the route 30 m after the start line,
 * runs 12 m out to the right (+X) and rejoins 120 m after it. Gates on the stretch it skips are left
 * out, so every way passes every gate.
 */
export function ovalForkTrack(): TrackMeta {
  const base = ovalTrack();
  const points: Vec3[] = [];
  for (let z = -30; z >= -120; z -= 2) {
    // Out over the first 16 m, along, and back over the last 16 m, with smooth S-bends.
    const out = Math.min(1, (-30 - z) / 16, (z + 120) / 16);
    points.push([12 * (0.5 - 0.5 * Math.cos(Math.PI * Math.max(0, out))), 0, z]);
  }
  return {
    ...base,
    id: 'oval-fork',
    name: 'Oval with an alley',
    checkpoints: base.checkpoints.filter(
      (c) => c.position[2] > -25 || c.position[2] < -125 || c.position[0] < -1,
    ),
    branches: [
      { id: 'alley', kind: 'alley', points, racingLine: points, halfWidth: 2.5, from: 30, to: 120 },
    ],
  };
}
