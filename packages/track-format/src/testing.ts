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
    version: 1,
    id: 'square',
    name: 'Square',
    laps: 3,
    length: 400,
    centerline: loop,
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
    lanes: [{ id: 'lane_01', direction: 1, points: loop, speedLimit: 8 }],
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
      },
    ],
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
