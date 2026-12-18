// Validate every runtime track (apps/client/public/assets/tracks/<id>/track.json) with the
// track-format parser and check that the files it names exist. Exits 1 on any problem.
// Usage: tsx assets/scripts/check-tracks.ts
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { MAX_RISE, parseTrack, RouteNetwork, type TrackMeta } from '@street-rash/track-format';

/** Buildings must stand clear of every road: no corner of a building's collision box on a road. */
function buildingsOnRoads(track: TrackMeta): string[] {
  const net = new RouteNetwork(track);
  const out: string[] = [];
  for (const b of track.collision.boxes) {
    if (!b.name.startsWith('bldg_')) continue;
    const [hx, , hz] = b.halfExtents;
    const c = Math.cos(b.yaw);
    const s = Math.sin(b.yaw);
    for (const [lx, lz] of [[-hx, -hz], [hx, -hz], [hx, hz], [-hx, hz], [0, 0]] as const) {
      const x = b.position[0] + lx * c + lz * s;
      const z = b.position[2] - lx * s + lz * c;
      const hit = net.paths.find((p) => p.path.project(x, z).distanceSq < (p.halfWidth - 0.3) ** 2);
      if (hit) {
        out.push(`${b.name} stands on ${hit.id} at (${x.toFixed(1)}, ${z.toFixed(1)})`);
        break;
      }
    }
  }
  return out;
}

/** Steepest grade a raised or sunk road may have, and the most it may change over 10 m (no launches). */
const MAX_GRADE = 0.075;
const MAX_GRADE_CHANGE = 0.0205; // 2%, with room for the exported heights' rounding

/**
 * The race line's heights ride smoothly (grade and its change within limits), and where it passes
 * over itself a rider on the deck and one on the road below are each placed on their own stretch.
 */
function levels(track: TrackMeta): { problems: string[]; stacked: number } {
  const net = new RouteNetwork(track);
  const path = net.main;
  const step = 2;
  const n = Math.floor(path.length / step);
  const pts = Array.from({ length: n }, (_, i) => ({ ...path.pointAt(i * step) }));
  const problems: string[] = [];
  const grade = (i: number) => (pts[(i + 1) % n]!.y - pts[i]!.y) / step;
  for (let i = 0; i < n; i++) {
    const g = grade(i);
    const change = Math.abs(grade((i + 5) % n) - g);
    if (Math.abs(g) > MAX_GRADE) problems.push(`grade ${(g * 100).toFixed(1)}% at s=${i * step}`);
    if (change > MAX_GRADE_CHANGE)
      problems.push(`grade changes ${(change * 100).toFixed(1)}% in 10 m at s=${i * step}`);
  }
  let stacked = 0;
  for (let i = 0; i < n; i++) {
    for (let j = i + 25; j < n; j++) {
      const a = pts[i]!;
      const b = pts[j]!;
      const apart = Math.min(j - i, n - j + i) * step;
      if (apart < 50 || Math.hypot(a.x - b.x, a.z - b.z) > 1.5 || Math.abs(a.y - b.y) < 4) continue;
      stacked++;
      for (const [p, s] of [[a, i * step], [b, j * step]] as const) {
        const on = path.project3(p.x, p.y + 0.5, p.z, { maxRise: MAX_RISE });
        const off = Math.abs(on.s - s);
        if (Math.min(off, path.length - off) > 5)
          problems.push(`a rider at s=${s} over a crossing is placed at s=${on.s.toFixed(0)}`);
      }
    }
  }
  return { problems, stacked };
}

const repo = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const root = join(repo, 'apps', 'client', 'public', 'assets', 'tracks');
const problems: string[] = [];
let count = 0;
for (const id of existsSync(root) ? readdirSync(root) : []) {
  const file = join(root, id, 'track.json');
  if (!existsSync(file)) continue;
  count++;
  try {
    const track = parseTrack(JSON.parse(readFileSync(file, 'utf8')));
    const r = track.render;
    const files = [
      ...r.chunks.map((c) => c.file),
      r.proxy,
      'materials.glb',
      r.lighting.environment.hdri,
      ...(r.lighting.lut ? [r.lighting.lut] : []),
      ...new Set(r.props.map((p) => `props/${p.model}.glb`)),
    ];
    for (const f of files) if (!existsSync(join(root, id, f))) problems.push(`${id}: missing ${f}`);
    for (const p of buildingsOnRoads(track)) problems.push(`${id}: ${p}`);
    const lv = levels(track);
    for (const p of lv.problems) problems.push(`${id}: ${p}`);
    console.log(
      `${id}: ${track.length.toFixed(0)} m, ${track.branches.length} branches, ${track.sideStreets.length} side streets, ` +
        `${track.junctions.length} junctions (${track.junctions.filter((j) => j.signal).length} with lights), ` +
        `${track.lanes.length} lanes, ${r.chunks.length} chunks, ${r.props.length} props, ` +
        `${track.collision.boxes.length} collision boxes, ${lv.stacked} stacked crossing samples`,
    );
  } catch (e) {
    problems.push(`${id}: ${(e as Error).message}`);
  }
}
if (problems.length) {
  console.error(`\n${problems.length} track problem(s):\n  ${problems.join('\n  ')}`);
  process.exit(1);
}
console.log(`all ${count} tracks valid`);
