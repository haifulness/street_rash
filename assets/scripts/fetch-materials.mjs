// Download the CC0 PBR textures and HDRIs listed in assets/materials/manifest.json from Poly Haven.
// Files are cached under assets/materials/<name>/ (gitignored); SOURCES.md records origin and license.
// Usage: node assets/scripts/fetch-materials.mjs
import { createHash } from 'node:crypto';
import { existsSync } from 'node:fs';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', 'materials');
const manifest = JSON.parse(await readFile(join(root, 'manifest.json'), 'utf8'));
const API = 'https://api.polyhaven.com';
const USER_AGENT = 'street-rash-asset-fetch';
/** Poly Haven map name -> our file name. Normal maps are the OpenGL (glTF) convention. */
const TEXTURE_MAPS = {
  Diffuse: 'color',
  nor_gl: 'normal',
  Rough: 'roughness',
  AO: 'ao',
  Displacement: 'height',
};

async function json(url) {
  const res = await fetch(url, { headers: { 'User-Agent': USER_AGENT } });
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  return res.json();
}

async function download(file, dest) {
  if (existsSync(dest)) {
    const have = createHash('md5')
      .update(await readFile(dest))
      .digest('hex');
    if (have === file.md5) return false;
  }
  const res = await fetch(file.url, { headers: { 'User-Agent': USER_AGENT } });
  if (!res.ok) throw new Error(`${file.url}: HTTP ${res.status}`);
  const data = Buffer.from(await res.arrayBuffer());
  const got = createHash('md5').update(data).digest('hex');
  if (got !== file.md5) throw new Error(`${file.url}: checksum mismatch`);
  await mkdir(dirname(dest), { recursive: true });
  await writeFile(dest, data);
  return true;
}

const res = manifest.resolution;
const sources = [
  '# Material sources',
  '',
  'All from [Poly Haven](https://polyhaven.com), license **CC0**. Fetched by `assets/scripts/fetch-materials.mjs`.',
  '',
  '| Name | Asset | Authors |',
  '|---|---|---|',
];

for (const [name, id] of Object.entries(manifest.textures)) {
  const [files, info] = await Promise.all([json(`${API}/files/${id}`), json(`${API}/info/${id}`)]);
  for (const [map, out] of Object.entries(TEXTURE_MAPS)) {
    const file = files[map]?.[res]?.jpg ?? files[map]?.[res]?.png;
    if (!file) continue;
    const ext = file.url.split('.').pop();
    const fresh = await download(file, join(root, name, `${out}.${ext}`));
    console.log(`${fresh ? 'got ' : 'have'} ${name}/${out}.${ext}`);
  }
  sources.push(
    `| ${name} | [${info.name}](https://polyhaven.com/a/${id}) | ${Object.keys(info.authors ?? {}).join(', ')} |`,
  );
}

for (const [name, id] of Object.entries(manifest.hdris)) {
  const [files, info] = await Promise.all([json(`${API}/files/${id}`), json(`${API}/info/${id}`)]);
  const file = files.hdri?.[res]?.hdr;
  if (!file) throw new Error(`${id}: no ${res} .hdr`);
  const fresh = await download(file, join(root, 'hdri', `${name}.hdr`));
  console.log(`${fresh ? 'got ' : 'have'} hdri/${name}.hdr`);
  sources.push(
    `| hdri/${name} | [${info.name}](https://polyhaven.com/a/${id}) | ${Object.keys(info.authors ?? {}).join(', ')} |`,
  );
}

await writeFile(join(root, 'SOURCES.md'), sources.join('\n') + '\n');
