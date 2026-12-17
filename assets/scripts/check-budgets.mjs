// Check runtime assets (apps/client/public/assets) against assets/budgets.json.
// Every root node with an `asset_type` extra is one asset. LOD0 counts meshes named *_lod0 plus meshes
// without a LOD suffix, except upgrade_* parts (shown one level at a time). Texture size is the largest
// image dimension in the file. Exits 1 on any breach. Usage: node assets/scripts/check-budgets.mjs
import { readFile, readdir } from 'node:fs/promises';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { MeshoptDecoder } from 'meshoptimizer';
import { read as readKtx } from 'ktx-parse';

const repo = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const ROOT = join(repo, 'apps', 'client', 'public', 'assets');
const budgets = JSON.parse(await readFile(join(repo, 'assets', 'budgets.json'), 'utf8'));

await MeshoptDecoder.ready;
const io = new NodeIO()
  .registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({ 'meshopt.decoder': MeshoptDecoder });

async function glbs(dir) {
  const out = [];
  for (const e of await readdir(dir, { withFileTypes: true }).catch(() => [])) {
    const p = join(dir, e.name);
    if (e.isDirectory()) out.push(...(await glbs(p)));
    else if (e.name.endsWith('.glb')) out.push(p);
  }
  return out;
}

function triangles(mesh) {
  let n = 0;
  for (const prim of mesh.listPrimitives()) {
    if (prim.getMode() !== 4) continue;
    const idx = prim.getIndices();
    n += (idx ? idx.getCount() : prim.getAttribute('POSITION').getCount()) / 3;
  }
  return n;
}

function lodCounts(root) {
  const counts = { lod0: 0, lod1: 0, lod2: 0 };
  const walk = (node) => {
    const mesh = node.getMesh();
    const name = node.getName();
    if (mesh && !name.startsWith('upgrade_')) {
      const m = /_lod([0-9])/.exec(name) ?? /_lod([0-9])/.exec(mesh.getName());
      counts[`lod${m ? m[1] : 0}`] += triangles(mesh);
    } else if (mesh && /_1$/.test(name)) {
      counts.lod0 += triangles(mesh);
    }
    node.listChildren().forEach(walk);
  };
  walk(root);
  return counts;
}

function textureSize(texture) {
  if (texture.getMimeType() === 'image/ktx2') {
    const k = readKtx(texture.getImage());
    return Math.max(k.pixelWidth, k.pixelHeight);
  }
  const size = texture.getSize();
  return size ? Math.max(...size) : 0;
}

const failures = [];
const rows = [];
for (const file of await glbs(ROOT)) {
  const rel = relative(ROOT, file);
  const doc = await io.read(file);
  const maxTexture = Math.max(0, ...doc.getRoot().listTextures().map(textureSize));
  const scene = doc.getRoot().getDefaultScene() ?? doc.getRoot().listScenes()[0];
  let roots = scene.listChildren().filter((n) => n.getExtras()?.asset_type);
  const isLookdev = rel.startsWith('lookdev/');
  if (isLookdev) roots = scene.listChildren();
  for (const root of roots) {
    const extras = root.getExtras() ?? {};
    const key = isLookdev
      ? 'lookdev'
      : budgets[root.getName()]
        ? root.getName()
        : extras.asset_type;
    const budget = budgets[key];
    const counts = lodCounts(root);
    if (!budget) {
      failures.push(`${rel} ${root.getName()}: no budget for "${key}"`);
      continue;
    }
    for (const level of ['lod0', 'lod1', 'lod2']) {
      if (budget[level] !== undefined && counts[level] > budget[level]) {
        failures.push(`${rel} ${root.getName()}: ${level} ${counts[level]} > ${budget[level]}`);
      }
    }
    if (budget.texture && maxTexture > budget.texture) {
      failures.push(`${rel} ${root.getName()}: texture ${maxTexture}px > ${budget.texture}px`);
    }
    rows.push([rel, root.getName(), key, counts.lod0, counts.lod1, counts.lod2, maxTexture]);
  }
}

const pad = (v, n) => String(v).padEnd(n);
console.log(
  pad('file', 30) +
    pad('root', 28) +
    pad('budget', 12) +
    pad('lod0', 9) +
    pad('lod1', 8) +
    pad('lod2', 8) +
    'tex',
);
for (const r of rows)
  console.log(
    pad(r[0], 30) +
      pad(r[1], 28) +
      pad(r[2], 12) +
      pad(r[3], 9) +
      pad(r[4], 8) +
      pad(r[5], 8) +
      r[6],
  );
if (failures.length) {
  console.error(`\n${failures.length} budget breach(es):\n  ${failures.join('\n  ')}`);
  process.exit(1);
}
console.log(`\nall ${rows.length} assets within budget`);
