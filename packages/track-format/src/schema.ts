import { z } from 'zod';

/**
 * Track metadata (`track.json`), exported from the track's .blend by assets/blender/export_track.py.
 * Every position is in game space: metres, +Y up, a yaw of 0 faces -Z, positive yaw turns left
 * (counter-clockwise seen from above), the same as a rider's yaw in the sim.
 */
export const FORMAT_VERSION = 1;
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

export const trackSchema = z.object({
  version: z.literal(FORMAT_VERSION),
  id: z.string().regex(/^[a-z0-9-]+$/),
  name: z.string().min(1),
  laps: z.number().int().positive(),
  /** Centre-line length, metres. */
  length: z.number().positive(),
  /** Closed loop along the road centre, in driving order; the last point joins back to the first. */
  centerline: polyline.min(3),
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
      }),
    )
    .min(1),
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

export type TrackMeta = z.infer<typeof trackSchema>;
export type TrackChunk = TrackMeta['render']['chunks'][number];
export type TrackProp = TrackMeta['render']['props'][number];
export type TrackLane = TrackMeta['lanes'][number];
export type TrackSidewalk = TrackMeta['sidewalks'][number];
export type TrackTrimesh = TrackMeta['collision']['trimeshes'][number];
export type TrackBox = TrackMeta['collision']['boxes'][number];
export type TrackPose = z.infer<typeof pose>;
