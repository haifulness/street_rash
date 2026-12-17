// Write a track's colour grade as a 33^3 .cube LUT (display-referred: applied after AgX and the sRGB
// encode), and apply it to the track's Cycles reference render so browser and Blender compare like
// for like. The grade: a gentle S-curve, warm highlights, slightly cool shadows, a little saturation;
// the look of a late afternoon in a dusty street.
// Usage: node assets/scripts/make-lut.mjs <track-id>
import { existsSync } from 'node:fs';
import { mkdir, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';

const repo = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const id = process.argv[2];
if (!id) throw new Error('usage: make-lut.mjs <track-id>');
const N = 33;

const clamp = (x) => Math.min(1, Math.max(0, x));
const smooth = (a, b, x) => {
  const t = clamp((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};

/** The grade, on display values in [0, 1]. */
export function grade([r, g, b]) {
  // S-curve: darker quarter-tones, brighter three-quarter tones (at most 0.064), ends fixed.
  const s = (x) => x - (0.4 * Math.sin(2 * Math.PI * x)) / (2 * Math.PI);
  [r, g, b] = [s(r), s(g), s(b)];
  const luma = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  const hi = smooth(0.45, 1.0, luma);
  const lo = 1 - smooth(0.0, 0.4, luma);
  // Warm the highlights, cool the shadows.
  r += 0.045 * hi - 0.012 * lo;
  g += 0.012 * hi;
  b += -0.04 * hi + 0.02 * lo;
  // Saturation +8%.
  const l2 = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  return [r, g, b].map((c) => clamp(l2 + (c - l2) * 1.08));
}

const lines = [`TITLE "${id} grade"`, `LUT_3D_SIZE ${N}`, 'DOMAIN_MIN 0 0 0', 'DOMAIN_MAX 1 1 1'];
const table = new Float32Array(N * N * N * 3);
// .cube order: red changes fastest, then green, then blue.
for (let b = 0; b < N; b++)
  for (let g = 0; g < N; g++)
    for (let r = 0; r < N; r++) {
      const out = grade([r / (N - 1), g / (N - 1), b / (N - 1)]);
      table.set(out, ((b * N + g) * N + r) * 3);
      lines.push(out.map((v) => v.toFixed(6)).join(' '));
    }
const dir = join(repo, 'assets', 'build', 'tracks', id);
await mkdir(dir, { recursive: true });
await writeFile(join(dir, 'grade.cube'), `${lines.join('\n')}\n`);
console.log(`grade.cube for ${id}`);

/** Trilinear lookup, the same as the GPU's sampling of the 3D texture. */
function lookup(rgb) {
  const p = rgb.map((c) => c * (N - 1));
  const i0 = p.map((x) => Math.min(N - 2, Math.floor(x)));
  const f = p.map((x, k) => x - i0[k]);
  const out = [0, 0, 0];
  for (let dz = 0; dz < 2; dz++)
    for (let dy = 0; dy < 2; dy++)
      for (let dx = 0; dx < 2; dx++) {
        const w = (dx ? f[0] : 1 - f[0]) * (dy ? f[1] : 1 - f[1]) * (dz ? f[2] : 1 - f[2]);
        const o = (((i0[2] + dz) * N + i0[1] + dy) * N + i0[0] + dx) * 3;
        for (let k = 0; k < 3; k++) out[k] += w * table[o + k];
      }
  return out;
}

const ref = join(repo, 'assets', 'renders', `${id}_cycles.png`);
if (existsSync(ref)) {
  const { data, info } = await sharp(ref).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  for (let i = 0; i < data.length; i += 3) {
    const out = lookup([data[i] / 255, data[i + 1] / 255, data[i + 2] / 255]);
    for (let k = 0; k < 3; k++) data[i + k] = Math.round(out[k] * 255);
  }
  const graded = join(repo, 'assets', 'renders', `${id}_cycles_graded.png`);
  await sharp(data, { raw: info }).png().toFile(graded);
  console.log(`graded reference ${graded}`);
}
