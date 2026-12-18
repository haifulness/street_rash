import { z } from 'zod';

/**
 * Track metadata (`track.json`), exported from the track's .blend by assets/blender/export_track.py.
 * Every position is in game space: metres, +Y up, a yaw of 0 faces -Z, positive yaw turns left
 * (counter-clockwise seen from above), the same as a rider's yaw in the sim.
 */
/**
 * Version 2 adds the street network (branches, side streets, junctions, open and linked lanes).
 * Version 1 files still load: they read as a network with only the main route.
 */
export const FORMAT_VERSION = 2;
export const SPAWN_SLOTS = 8;

const finite = z.number().finite();
export const vec3 = z.tuple([finite, finite, finite]);
export type Vec3 = z.infer<typeof vec3>;

/** An ordered list of points, 2 or more. */
const polyline = z.array(vec3).min(2);

const pose = z.object({ position: vec3, yaw: finite });

export const surfaces = ['asphalt', 'concrete', 'grass', 'dirt'] as const;
export type Surface = (typeof surfaces)[number];

const trimesh = z.object({
  name: z.string(),
  surface: z.enum(surfaces),
  /** x, y, z per vertex. */
  vertices: z.array(finite).min(9),
  /** Three vertex indices per triangle. */
  indices: z.array(z.number().int().nonnegative()).min(3),
});

const box = z.object({
  name: z.string(),
  halfExtents: vec3,
  position: vec3,
  yaw: finite,
  /** Small street furniture a bike rides through and knocks over, instead of a solid wall. */
  knockable: z.boolean().optional(),
});

/** Kinds of street, for building and for how riders and agents use them. */
export const streetKinds = ['street', 'alley', 'plaza', 'tunnel', 'bridge'] as const;
export type StreetKind = (typeof streetKinds)[number];

/**
 * Another way between two places on the main route: it leaves the route at main-route distance
 * `from` and joins it again at `to`, both measured along `centerline` from its first point. A lap
 * is measured along the main route, so a rider on a branch counts as being in between.
 */
const branch = z.object({
  id: z.string(),
  kind: z.enum(streetKinds),
  /** Along the branch's own driving direction, from where it leaves the route to where it rejoins. */
  points: polyline,
  /** Kerb-to-centre distance, metres. */
  halfWidth: z.number().positive(),
  /** The line a fast rider follows along it; for bots. Same direction as `points`. */
  racingLine: polyline,
  from: z.number().nonnegative(),
  to: z.number().nonnegative(),
});

/** A street off the route that does not rejoin it: scenery, cross traffic and walkers only. */
const sideStreet = z.object({
  id: z.string(),
  kind: z.enum(streetKinds),
  points: polyline,
  halfWidth: z.number().positive(),
});

/** Where streets meet; a junction with `signal` has traffic lights. */
const junction = z.object({
  id: z.string(),
  position: vec3,
  /** Ids of the paths that meet here: 'route', branch ids or side-street ids. */
  paths: z.array(z.string()).min(2),
  /** Traffic-light cycle, seconds: green, amber and all-red per phase; `offset` shifts it in time. */
  signal: z
    .object({
      green: z.number().positive(),
      amber: z.number().positive(),
      allRed: z.number().nonnegative(),
      offset: finite,
    })
    .optional(),
});

export const trackSchema = z.object({
  /** Version 1 files are read as version 2. */
  version: z
    .union([z.literal(1), z.literal(FORMAT_VERSION)])
    .transform((): typeof FORMAT_VERSION => FORMAT_VERSION),
  id: z.string().regex(/^[a-z0-9-]+$/),
  name: z.string().min(1),
  laps: z.number().int().positive(),
  /** Centre-line length, metres. */
  length: z.number().positive(),
  /**
   * The main route: a closed loop along the road centre, in driving order; the last point joins back
   * to the first. Laps, gates, the grid and positions are measured along it.
   */
  centerline: polyline.min(3),
  /** Other ways round parts of the route (forks, alleys, cuts across a square). */
  branches: z.array(branch).default([]),
  /** Streets off the route. */
  sideStreets: z.array(sideStreet).default([]),
  junctions: z.array(junction).default([]),
  /** Kerb-to-centre distance of the road, metres (riders stay within it); 4 when missing. */
  roadHalfWidth: z.number().positive().optional(),
  /** Closed loop a fast rider follows; for bots. */
  racingLine: polyline.min(3),
  /** Starting grid, pole first. */
  spawns: z.array(pose).length(SPAWN_SLOTS),
  /** Gates in driving order; gate 0 is the start/finish line. */
  checkpoints: z.array(pose.extend({ halfWidth: z.number().positive() })).min(3),
  /** Traffic lanes. Direction is relative to the centre-line's driving order. */
  lanes: z
    .array(
      z.object({
        id: z.string(),
        direction: z.union([z.literal(1), z.literal(-1)]),
        points: polyline,
        /** m/s */
        speedLimit: z.number().positive(),
        /** A loop (version 1 lanes always are); an open lane ends where it hands over to `next`. */
        closed: z.boolean().default(true),
        /** Lanes a vehicle can carry on into at this lane's end, through a junction. */
        next: z.array(z.string()).default([]),
      }),
    )
    .min(1),
  /** Open squares, as outline polygons: pedestrians wander inside them. */
  plazas: z.array(z.object({ id: z.string(), points: polyline.min(3) })).default([]),
  /** Walking paths (closed loops or open runs) for pedestrians and joggers. */
  sidewalks: z.array(z.object({ id: z.string(), points: polyline, closed: z.boolean() })),
  /** Places where pedestrians cross the road, from one sidewalk to the other. */
  crossings: z.array(z.object({ id: z.string(), a: vec3, b: vec3 })),
  /** Areas cows wander in (they may stand on the road). */
  cowZones: z.array(
    z.object({ id: z.string(), center: vec3, halfExtents: z.tuple([finite, finite]), yaw: finite }),
  ),
  /** Where dogs hang around. */
  dogSpots: z.array(pose),
  /** Speed bumps: cylinders lying across the road. */
  bumps: z.array(
    z.object({
      position: vec3,
      yaw: finite,
      halfLength: z.number().positive(),
      radius: z.number().positive(),
    }),
  ),
  collision: z.object({
    trimeshes: z.array(trimesh).min(1),
    boxes: z.array(box),
  }),
  /** How many ambient agents to keep in the pools. */
  agents: z.object({
    cars: z.number().int().nonnegative(),
    scooters: z.number().int().nonnegative(),
    trucks: z.number().int().nonnegative(),
    pedestrians: z.number().int().nonnegative(),
    joggers: z.number().int().nonnegative(),
    dogs: z.number().int().nonnegative(),
    cows: z.number().int().nonnegative(),
  }),
  /** Render data; the sim ignores it. Paths are relative to the track's folder. */
  render: z.object({
    /**
     * Streamed pieces of the static scenery. Their meshes carry the baked sky and bounce light in
     * COLOR_0 (times bakedLightScale) and only material names: the materials come from materials.glb,
     * shared by every chunk.
     */
    chunks: z.array(z.object({ id: z.string(), file: z.string(), center: vec3, radius: finite })),
    /** Always-loaded low-detail stand-in for every chunk, for the far view. */
    proxy: z.string(),
    /** Instanced props drawn with real-time lighting. */
    props: z.array(
      z.object({
        model: z.string(),
        position: vec3,
        yaw: finite,
        color: vec3.optional(),
      }),
    ),
    lighting: z.object({
      sun: z.object({ direction: vec3, intensity: finite, color: vec3 }),
      environment: z.object({ hdri: z.string(), intensity: finite }),
      exposure: finite,
      /** COLOR_0 times this is the baked irradiance. */
      bakedLightScale: z.number().positive(),
      lut: z.string().optional(),
    }),
    /** The camera of the Cycles reference render, to compare the browser view with. */
    reference: z.object({ position: vec3, forward: vec3, fovY: finite }).optional(),
  }),
});

/** A track as the game uses it (defaults filled in). */
export type TrackMeta = z.output<typeof trackSchema>;
/** A track as stored in `track.json` (network fields optional). */
export type TrackInput = z.input<typeof trackSchema>;
export type TrackBranch = TrackMeta['branches'][number];
export type TrackSideStreet = TrackMeta['sideStreets'][number];
export type TrackJunction = TrackMeta['junctions'][number];
export type TrackChunk = TrackMeta['render']['chunks'][number];
export type TrackProp = TrackMeta['render']['props'][number];
export type TrackLane = TrackMeta['lanes'][number];
export type TrackSidewalk = TrackMeta['sidewalks'][number];
export type TrackPlaza = TrackMeta['plazas'][number];
export type TrackTrimesh = TrackMeta['collision']['trimeshes'][number];
export type TrackBox = TrackMeta['collision']['boxes'][number];
export type TrackPose = z.infer<typeof pose>;
