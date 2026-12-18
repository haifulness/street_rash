import { Path } from './path';
import { trackSchema, type TrackMeta } from './schema';

export class TrackFormatError extends Error {
  constructor(
    readonly trackId: string,
    readonly issues: string[],
  ) {
    super(`Invalid track "${trackId}":\n  ${issues.join('\n  ')}`);
    this.name = 'TrackFormatError';
  }
}

/**
 * Validate parsed `track.json` content (version 1 or 2; version 1 comes back as a version 2 track with
 * only a main route). Throws a TrackFormatError listing every problem.
 */
export function parseTrack(data: unknown): TrackMeta {
  const id =
    typeof data === 'object' && data && 'id' in data ? String((data as { id: unknown }).id) : '?';
  const result = trackSchema.safeParse(data);
  if (!result.success) {
    throw new TrackFormatError(
      id,
      result.error.issues.map((i) => `${i.path.join('.') || '(root)'}: ${i.message}`),
    );
  }
  const issues = crossCheck(result.data);
  if (issues.length) throw new TrackFormatError(id, issues);
  return result.data;
}

/** Rules the schema cannot express on its own. */
function crossCheck(t: TrackMeta): string[] {
  const issues: string[] = [];
  for (const m of t.collision.trimeshes) {
    if (m.vertices.length % 3) issues.push(`collision.${m.name}: vertex count not a multiple of 3`);
    if (m.indices.length % 3) issues.push(`collision.${m.name}: index count not a multiple of 3`);
    const n = m.vertices.length / 3;
    if (m.indices.some((i) => i >= n)) issues.push(`collision.${m.name}: index out of range`);
  }
  // The grid must sit near the start line, behind it in driving order.
  const start = t.checkpoints[0]!;
  const fwd = [-Math.sin(start.yaw), -Math.cos(start.yaw)] as const;
  t.spawns.forEach((s, i) => {
    const dx = s.position[0] - start.position[0];
    const dz = s.position[2] - start.position[2];
    const along = dx * fwd[0] + dz * fwd[1];
    if (along > 1) issues.push(`spawns.${i}: ahead of the start line by ${along.toFixed(1)} m`);
    if (Math.hypot(dx, dz) > 60) issues.push(`spawns.${i}: more than 60 m from the start line`);
  });
  const ids = (label: string, xs: { id: string }[]): void => {
    const seen = new Set<string>();
    for (const x of xs) {
      if (seen.has(x.id)) issues.push(`${label}: duplicate id "${x.id}"`);
      seen.add(x.id);
    }
  };
  ids('lanes', t.lanes);
  ids('sidewalks', t.sidewalks);
  ids('render.chunks', t.render.chunks);
  ids('junctions', t.junctions);
  issues.push(...networkIssues(t));
  return issues;
}

/** How far a branch's ends may be from the main route where they say they leave and rejoin it, metres. */
const BRANCH_END_SLACK = 2;
/** A gate belongs to the stretch of route within this height of it, metres (as `MAX_RISE`). */
const GATE_RISE = 2.5;

/** The street network: ids resolve, and every branch leaves and rejoins the route where it says. */
function networkIssues(t: TrackMeta): string[] {
  const issues: string[] = [];
  const route = new Path(t.centerline, true);
  const routeHalf = t.roadHalfWidth ?? 4;
  const paths = new Set<string>(['route']);
  for (const x of [...t.branches, ...t.sideStreets]) {
    if (paths.has(x.id)) issues.push(`network: duplicate path id "${x.id}"`);
    paths.add(x.id);
  }
  for (const b of t.branches) {
    for (const [end, s, at] of [
      ['from', b.from, b.points[0]!],
      ['to', b.to, b.points[b.points.length - 1]!],
    ] as const) {
      if (s > route.length) {
        issues.push(`branches.${b.id}: ${end} ${s.toFixed(1)} is past the route's length`);
        continue;
      }
      const on = route.pointAt(s);
      const gap = Math.hypot(at[0] - on.x, at[2] - on.z);
      if (gap > routeHalf + b.halfWidth + BRANCH_END_SLACK)
        issues.push(
          `branches.${b.id}: its ${end} end is ${gap.toFixed(1)} m from the route at ${s.toFixed(1)}`,
        );
    }
  }
  // Every gate on the shared route: a rider who takes a branch must still pass them all.
  t.checkpoints.forEach((c, k) => {
    const [x, y, z] = c.position;
    const on = route.project3(x, y, z, { maxRise: GATE_RISE });
    const s = Number.isFinite(on.distanceSq) ? on.s : route.project(x, z).s;
    for (const b of t.branches) {
      const into = route.wrap(s - b.from);
      if (into > 0 && into < route.wrap(b.to - b.from))
        issues.push(`checkpoints.${k}: on the stretch of route that branch "${b.id}" skips`);
    }
  });
  for (const j of t.junctions) {
    for (const id of j.paths)
      if (!paths.has(id)) issues.push(`junctions.${j.id}: unknown path "${id}"`);
  }
  const lanes = new Set(t.lanes.map((l) => l.id));
  for (const l of t.lanes) {
    for (const id of l.next)
      if (!lanes.has(id)) issues.push(`lanes.${l.id}: unknown next lane "${id}"`);
  }
  return issues;
}
