// Write the bike catalog as JSON for the Blender generators, so models use the same dimensions as the physics.
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { BIKES } from '../../packages/shared/src/catalog/bikes';

const out = join(dirname(fileURLToPath(import.meta.url)), '..', 'build', 'catalog.json');
mkdirSync(dirname(out), { recursive: true });
writeFileSync(out, JSON.stringify({ bikes: BIKES }, null, 2));
console.log(`wrote ${out}`);
