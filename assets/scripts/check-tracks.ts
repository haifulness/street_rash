// Validate every runtime track (apps/client/public/assets/tracks/<id>/track.json) with the
// track-format parser and check that the files it names exist. Exits 1 on any problem.
// Usage: tsx assets/scripts/check-tracks.ts
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseTrack } from '@street-rash/track-format';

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
    console.log(
      `${id}: ${track.length.toFixed(0)} m, ${r.chunks.length} chunks, ${r.props.length} props, ` +
        `${track.collision.boxes.length} collision boxes`,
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
