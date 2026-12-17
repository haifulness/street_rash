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

/** Validate parsed `track.json` content. Throws a TrackFormatError listing every problem. */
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
  return issues;
}
