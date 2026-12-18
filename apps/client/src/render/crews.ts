import { CanvasTexture, SRGBColorSpace, type Texture } from 'three';

/** What a crew's emblem shows; each is drawn by a function below. */
type Emblem = 'flamingSkull' | 'cobra' | 'wingedSkull' | 'skullBones' | 'dagger' | 'hound' | 'thunder' | 'claws';

export interface Crew {
  name: string;
  /** Ring and accent colour, CSS. */
  color: string;
  emblem: Emblem;
}

/**
 * Street crews, one per racer: the player's first, then each opponent's in grid order. Every racer
 * wears their crew's badge on the back (a patch, or a tattoo on bare skin), on both sides of the
 * helmet and on the bike's tank, and the HUD names them by crew.
 */
export const CREWS: readonly Crew[] = [
  { name: 'PHANTOM 13', color: '#e0461c', emblem: 'flamingSkull' },
  { name: 'BLACK COBRAS', color: '#3fae2a', emblem: 'cobra' },
  { name: 'NIGHT WINGS', color: '#7d3fc4', emblem: 'wingedSkull' },
  { name: 'BONE YARD', color: '#b8331e', emblem: 'skullBones' },
  { name: 'STEEL DAGGERS', color: '#3d79c9', emblem: 'dagger' },
  { name: 'HELL HOUNDS', color: '#c81d1d', emblem: 'hound' },
  { name: 'THUNDER KINGS', color: '#d9a514', emblem: 'thunder' },
  { name: 'IRON CLAWS', color: '#e07b12', emblem: 'claws' },
];

export const crewOf = (racer: number): Crew => CREWS[racer % CREWS.length]!;

const SIZE = 512;
const BONE = '#ece6d6';
const INK = '#14161c';
const BLACK = '#0d0d0f';

const badges = new Map<string, Texture>();

/**
 * The crew's badge as a texture: `badge` is the round club patch (ring with the name, emblem inside),
 * `tattoo` the emblem alone in dark ink on transparent skin. One texture per crew and kind, shared.
 */
export function crewTexture(crew: Crew, kind: 'badge' | 'tattoo', flipY = false): Texture {
  const key = `${crew.name}/${kind}/${flipY}`;
  let tex = badges.get(key);
  if (!tex) {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = SIZE;
    const ctx = canvas.getContext('2d')!;
    if (kind === 'badge') drawBadge(ctx, crew);
    else drawEmblem(ctx, crew.emblem, { main: INK, accent: INK, hole: 'transparent' }, 0.82);
    tex = new CanvasTexture(canvas);
    tex.colorSpace = SRGBColorSpace;
    // The models' UVs come from Blender through glTF (v runs down the image): no flip. Decals made in
    // three.js have v running up, and ask for the flip.
    tex.flipY = flipY;
    tex.anisotropy = 4;
    badges.set(key, tex);
  }
  return tex;
}

/** The crew's badge as a small image URL, for the HUD and menus. */
export function crewBadgeUrl(crew: Crew): string {
  const tex = crewTexture(crew, 'badge');
  return (tex.image as HTMLCanvasElement).toDataURL('image/png');
}

interface Inks {
  /** The emblem's body (bone white on a badge). */
  main: string;
  /** Second colour: flames, eyes, blade edges. */
  accent: string;
  /** Eye sockets and other cut-outs. */
  hole: string;
}

function drawBadge(ctx: CanvasRenderingContext2D, crew: Crew): void {
  const c = SIZE / 2;
  // Black rim, crew-colour ring, black field.
  disc(ctx, c, c, c - 2, BLACK);
  disc(ctx, c, c, c - 14, crew.color);
  disc(ctx, c, c, c - 92, BLACK);
  ctx.lineWidth = 5;
  ctx.strokeStyle = BONE;
  ring(ctx, c, c, c - 20);
  ring(ctx, c, c, c - 86);
  // Name over the top, the city under the bottom, stars between.
  arcText(ctx, crew.name, c, c, c - 53, -Math.PI / 2, 52, true);
  arcText(ctx, 'SÀI GÒN', c, c, c - 53, Math.PI / 2, 44, false);
  for (const a of [Math.PI * 0.03, Math.PI * 0.97]) star(ctx, c + Math.cos(a) * (c - 53), c + Math.sin(a) * (c - 53), 13);
  ctx.save();
  ctx.beginPath();
  ctx.arc(c, c, c - 92, 0, Math.PI * 2);
  ctx.clip();
  drawEmblem(ctx, crew.emblem, { main: BONE, accent: crew.color, hole: BLACK }, 0.5);
  ctx.restore();
}

/** The emblem centred on the canvas, `scale` of its width across. */
function drawEmblem(ctx: CanvasRenderingContext2D, emblem: Emblem, ink: Inks, scale: number): void {
  ctx.save();
  ctx.translate(SIZE / 2, SIZE / 2);
  // Emblems are drawn in a 200-unit box centred on the origin.
  ctx.scale((SIZE * scale) / 200, (SIZE * scale) / 200);
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  EMBLEMS[emblem](ctx, ink);
  ctx.restore();
}

const EMBLEMS: Record<Emblem, (ctx: CanvasRenderingContext2D, ink: Inks) => void> = {
  flamingSkull(ctx, ink) {
    flames(ctx, ink.accent, 0, -10, 1.15);
    skull(ctx, ink, 0, 12, 0.85);
  },
  cobra(ctx, ink) {
    // Coiled tail, then the raised body and the spread hood.
    ctx.strokeStyle = ink.main;
    ctx.lineWidth = 16;
    ctx.beginPath();
    ctx.moveTo(-70, 80);
    ctx.bezierCurveTo(-20, 95, 60, 90, 50, 55);
    ctx.bezierCurveTo(40, 25, -30, 40, -10, 5);
    ctx.stroke();
    path(ctx, ink.main, [
      [0, -95], [38, -70], [52, -25], [30, 15], [8, 25], [-8, 25], [-30, 15], [-52, -25], [-38, -70],
    ]);
    // Hood markings, eyes, fangs.
    ctx.strokeStyle = ink.hole;
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.moveTo(-28, -30);
    ctx.quadraticCurveTo(0, -5, 28, -30);
    ctx.stroke();
    slantEye(ctx, ink.accent, -14, -62, 1);
    slantEye(ctx, ink.accent, 14, -62, -1);
    path(ctx, ink.main, [[-8, 20], [-4, 44], [0, 20]]);
    path(ctx, ink.main, [[0, 20], [4, 44], [8, 20]]);
  },
  wingedSkull(ctx, ink) {
    for (const s of [-1, 1]) {
      // Five feathers fanning out and down from behind the skull.
      for (let k = 0; k < 5; k++) {
        const a = (-0.35 + k * 0.22) * s;
        const len = 95 - k * 9;
        ctx.save();
        ctx.translate(s * 28, -10);
        ctx.rotate(a + (s > 0 ? 0 : Math.PI));
        path(ctx, k % 2 ? ink.accent : ink.main, [[0, -9], [len, -14], [len + 12, 0], [len, 9], [0, 9]]);
        ctx.restore();
      }
    }
    skull(ctx, ink, 0, 0, 0.62);
  },
  skullBones(ctx, ink) {
    for (const s of [-1, 1]) bone(ctx, ink.main, ink.hole, s * Math.PI * 0.25);
    skull(ctx, ink, 0, -6, 0.78);
  },
  dagger(ctx, ink) {
    // Blade down through a flame ring; the edge picked out in the crew colour.
    flames(ctx, ink.accent, 0, 40, 0.8);
    path(ctx, ink.main, [[0, 98], [-16, 0], [-14, -30], [14, -30], [16, 0]]);
    path(ctx, ink.accent, [[0, 98], [0, -30], [14, -30], [16, 0]]);
    path(ctx, ink.main, [[-52, -34], [52, -34], [46, -48], [-46, -48]]);
    path(ctx, ink.main, [[-10, -48], [10, -48], [12, -88], [-12, -88]]);
    disc(ctx, 0, -96, 13, ink.main);
    disc(ctx, 0, -96, 5, ink.accent);
  },
  hound(ctx, ink) {
    // A snarling hound's head from the front: ears, brow, muzzle and long fangs.
    path(ctx, ink.main, [
      [-62, -95], [-30, -45], [30, -45], [62, -95], [70, -20], [48, 40], [22, 70], [-22, 70], [-48, 40], [-70, -20],
    ]);
    slantEye(ctx, ink.accent, -26, -10, 1);
    slantEye(ctx, ink.accent, 26, -10, -1);
    path(ctx, ink.hole, [[-14, 18], [14, 18], [0, 30]]);
    path(ctx, ink.hole, [[-30, 42], [30, 42], [18, 66], [-18, 66]]);
    for (const s of [-1, 1]) path(ctx, ink.main, [[s * 24, 42], [s * 14, 42], [s * 19, 82]]);
    for (const x of [-6, 4]) path(ctx, ink.main, [[x, 42], [x + 4, 54], [x + 8, 42]]);
  },
  thunder(ctx, ink) {
    // A crown over a lightning bolt.
    path(ctx, ink.main, [[-60, -40], [-70, -92], [-35, -62], [0, -100], [35, -62], [70, -92], [60, -40]]);
    for (const x of [-40, 0, 40]) disc(ctx, x, -55, 7, ink.accent);
    path(ctx, ink.accent, [[18, -28], [-40, 30], [-4, 30], [-26, 98], [44, 14], [6, 14], [30, -28]]);
    ctx.strokeStyle = ink.main;
    ctx.lineWidth = 5;
    ctx.beginPath();
    for (const [x, y] of [[18, -28], [-40, 30], [-4, 30], [-26, 98], [44, 14], [6, 14], [30, -28]] as const) ctx.lineTo(x, y);
    ctx.closePath();
    ctx.stroke();
  },
  claws(ctx, ink) {
    // Three claw slashes torn through a skull.
    skull(ctx, ink, 0, 0, 0.8);
    for (const dx of [-38, 0, 38]) {
      ctx.save();
      ctx.translate(dx, 0);
      ctx.rotate(0.45);
      path(ctx, ink.accent, [[0, -100], [10, -40], [7, 60], [0, 100], [-7, 60], [-10, -40]]);
      ctx.restore();
    }
  },
};

/** A skull centred at (x, y), about 150 units wide at scale 1. */
function skull(ctx: CanvasRenderingContext2D, ink: Inks, x: number, y: number, k: number): void {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(k, k);
  ctx.fillStyle = ink.main;
  ctx.beginPath();
  ctx.ellipse(0, -20, 72, 70, 0, Math.PI * 0.82, Math.PI * 0.18);
  ctx.lineTo(40, 40);
  ctx.lineTo(40, 78);
  ctx.lineTo(-40, 78);
  ctx.lineTo(-40, 40);
  ctx.closePath();
  ctx.fill();
  // Eye sockets with a glint, nose, teeth.
  for (const s of [-1, 1]) {
    ctx.fillStyle = ink.hole;
    ctx.beginPath();
    ctx.ellipse(s * 28, 4, 22, 19, s * 0.25, 0, Math.PI * 2);
    ctx.fill();
    disc(ctx, s * 26, 6, 6, ink.accent);
  }
  path(ctx, ink.hole, [[0, 22], [-11, 42], [11, 42]]);
  ctx.fillStyle = ink.hole;
  ctx.fillRect(-34, 54, 68, 5);
  for (let t = -24; t <= 24; t += 12) ctx.fillRect(t - 2, 54, 4, 24);
  ctx.restore();
}

/** A crossed bone, rotated by `a` about the centre. */
function bone(ctx: CanvasRenderingContext2D, color: string, outline: string, a: number): void {
  ctx.save();
  ctx.rotate(a);
  ctx.fillStyle = color;
  ctx.strokeStyle = outline;
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.roundRect(-92, -10, 184, 20, 8);
  ctx.fill();
  ctx.stroke();
  for (const x of [-92, 92]) for (const y of [-12, 12]) {
    ctx.beginPath();
    ctx.arc(x, y, 15, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }
  ctx.restore();
}

/** A burst of flame tongues rising from (x, y). */
function flames(ctx: CanvasRenderingContext2D, color: string, x: number, y: number, k: number): void {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(k, k);
  ctx.fillStyle = color;
  const tongues = [-70, -42, -14, 14, 42, 70];
  for (let i = 0; i < tongues.length; i++) {
    const tx = tongues[i]!;
    const h = 70 + (i % 2) * 25 + (i === 2 || i === 3 ? 20 : 0);
    ctx.beginPath();
    ctx.moveTo(tx - 22, 40);
    ctx.bezierCurveTo(tx - 30, -h * 0.4, tx + 10 * Math.sign(tx || 1), -h * 0.6, tx + 4, -h);
    ctx.bezierCurveTo(tx + 20, -h * 0.5, tx + 30, -h * 0.1, tx + 22, 40);
    ctx.closePath();
    ctx.fill();
  }
  ctx.restore();
}

function slantEye(ctx: CanvasRenderingContext2D, color: string, x: number, y: number, s: number): void {
  path(ctx, color, [[x - 12 * s, y - 6], [x + 12 * s, y + 2], [x - 6 * s, y + 6]]);
}

function path(ctx: CanvasRenderingContext2D, color: string, pts: readonly (readonly [number, number])[]): void {
  ctx.fillStyle = color;
  ctx.beginPath();
  for (const [x, y] of pts) ctx.lineTo(x, y);
  ctx.closePath();
  ctx.fill();
}

function disc(ctx: CanvasRenderingContext2D, x: number, y: number, r: number, color: string): void {
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
}

function ring(ctx: CanvasRenderingContext2D, x: number, y: number, r: number): void {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.stroke();
}

function star(ctx: CanvasRenderingContext2D, x: number, y: number, r: number): void {
  const pts: [number, number][] = [];
  for (let i = 0; i < 10; i++) {
    const a = -Math.PI / 2 + (i * Math.PI) / 5;
    const rr = i % 2 ? r * 0.45 : r;
    pts.push([x + Math.cos(a) * rr, y + Math.sin(a) * rr]);
  }
  path(ctx, BONE, pts);
}

/**
 * Text set along a circle of radius r, centred on angle `at`: over the top reads clockwise, under the
 * bottom anticlockwise, so both read left to right the right way up.
 */
function arcText(
  ctx: CanvasRenderingContext2D,
  text: string,
  cx: number,
  cy: number,
  r: number,
  at: number,
  px: number,
  top: boolean,
): void {
  ctx.save();
  ctx.font = `900 ${px}px "Arial Black", Impact, system-ui, sans-serif`;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = BONE;
  const spacing = px * 0.12;
  const widths = [...text].map((ch) => ctx.measureText(ch).width + spacing);
  const total = widths.reduce((a, b) => a + b, 0) - spacing;
  // Shrink to fit within ~150° of arc.
  const maxArc = Math.PI * 0.83;
  const k = Math.min(1, (maxArc * r) / total);
  let angle = at - ((top ? 1 : -1) * (total * k)) / (2 * r);
  [...text].forEach((ch, i) => {
    const w = widths[i]! * k;
    const mid = angle + ((top ? 1 : -1) * (w - spacing * k)) / (2 * r);
    ctx.save();
    ctx.translate(cx + Math.cos(mid) * r, cy + Math.sin(mid) * r);
    ctx.rotate(mid + (top ? Math.PI / 2 : -Math.PI / 2));
    ctx.scale(k, 1);
    ctx.fillText(ch, 0, 0);
    ctx.restore();
    angle += ((top ? 1 : -1) * w) / r;
  });
  ctx.restore();
}
