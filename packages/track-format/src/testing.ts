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
