// Optimise raw exports (assets/build) into runtime files (apps/client/public/assets):
// KTX2 textures (ETC1S for colour, UASTC for normal/roughness data), then dedup + prune (keeping empty
// socket nodes and every vertex attribute) and meshopt geometry compression. Textures are resized to TEXTURE_SIZE. Needs `ktx` (KTX-Software 4.3+) on PATH
// or in .tools/ktx/bin (assets/scripts/setup-tools.sh).
// Usage: node assets/scripts/optimize.mjs [name ...]
import { copyFile, mkdir, readdir, stat, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Logger, NodeIO, PropertyType } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { dedup, meshopt, prune, resample, textureCompress } from '@gltf-transform/functions';
import { Mode, toktx } from '@gltf-transform/cli';
import { MeshoptDecoder, MeshoptEncoder } from 'meshoptimizer';
import sharp from 'sharp';

const repo = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const BUILD = join(repo, 'assets', 'build');
const OUT = join(repo, 'apps', 'client', 'public', 'assets');
const localKtx = join(repo, '.tools', 'ktx', 'bin');
if (existsSync(localKtx)) process.env.PATH = `${localKtx}:${process.env.PATH}`;

const only = process.argv.slice(2);
await MeshoptEncoder.ready;
await MeshoptDecoder.ready;
const io = new NodeIO()
  .setLogger(new Logger(process.env.DEBUG ? Logger.Verbosity.DEBUG : Logger.Verbosity.WARN))
  .registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({ 'meshopt.encoder': MeshoptEncoder, 'meshopt.decoder': MeshoptDecoder });

async function files(dir) {
  const out = [];
  for (const e of await readdir(dir, { withFileTypes: true })) {
    const p = join(dir, e.name);
    if (e.isDirectory()) out.push(...(await files(p)));
    else out.push(p);
  }
  return out;
}

// Tiling materials at 1k keep ~1 texel/mm at a 1 m repeat: enough at game camera distances.
const TEXTURE_SIZE = 1024;
const COLOR_SLOTS = /^(baseColorTexture|emissiveTexture)$/;
const DATA_SLOTS = /^(normalTexture|metallicRoughnessTexture|occlusionTexture)$/;

for (const src of await files(BUILD)) {
  const rel = relative(BUILD, src);
  const name = rel
    .split('/')
    .pop()
    .replace(/\.[^.]+$/, '');
  if (only.length && !only.includes(name) && !only.some((o) => rel.startsWith(o))) continue;
  const dest = join(OUT, rel);
  await mkdir(dirname(dest), { recursive: true });
  if (!rel.endsWith('.glb')) {
    if (rel.endsWith('catalog.json')) continue;
    await copyFile(src, dest);
    console.log(`copy     ${rel}`);
    continue;
  }
  const doc = await io.read(src);
  // Textures first, each step in its own pass (toktx only sees PNG/JPEG, so the resize must finish first).
  await doc.transform(textureCompress({ encoder: sharp, resize: [TEXTURE_SIZE, TEXTURE_SIZE] }));
  await doc.transform(
    toktx({ mode: Mode.ETC1S, slots: COLOR_SLOTS, quality: 192 }),
    toktx({ mode: Mode.UASTC, slots: DATA_SLOTS, level: 2, rdo: true, rdoLambda: 2, zstd: 18 }),
  );
  await doc.transform(
    // Materials are never merged: the client swaps them by name for the shared set in materials.glb,
    // so two that look alike here (untextured asphalt and grass in a proxy) must keep their names.
    dedup({ propertyTypes: [PropertyType.ACCESSOR, PropertyType.MESH, PropertyType.TEXTURE] }),
    prune({ keepLeaves: true, keepAttributes: true, keepIndices: true }),
    resample(),
    meshopt({ encoder: MeshoptEncoder, level: 'medium' }),
  );
  await io.write(dest, doc);
  const [a, b] = await Promise.all([stat(src), stat(dest)]);
  console.log(
    `optimise ${rel}  ${(a.size / 1024).toFixed(0)} KiB -> ${(b.size / 1024).toFixed(0)} KiB`,
  );
}

// manifest of runtime models, so the client only requests files that exist (a track's own files are
// listed by its track.json)
const runtime = (await files(OUT))
  .map((f) => relative(OUT, f))
  .filter((f) => f.endsWith('.glb') && !f.startsWith('lookdev/') && !/^tracks\/[^/]+\//.test(f))
  .sort();
await writeFile(join(OUT, 'manifest.json'), `${JSON.stringify({ models: runtime }, null, 2)}\n`);
console.log(`manifest ${runtime.length} models`);
