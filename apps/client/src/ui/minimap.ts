import type { TrackMeta, Vec3 } from '@street-rash/track-format';

/** Diameter on screen, CSS pixels. */
const SIZE = 184;
/** Metres from the centre to the rim. */
const RANGE = 240;
/** Stroke widths in CSS pixels. */
const ROUTE_PX = 7;
const BRANCH_PX = 5;
const SIDE_PX = 3;

/** A rider to mark on the map. */
export interface MapDot {
  x: number;
  z: number;
  police: boolean;
}

/**
 * The world-to-map transform for a map of `size` pixels around (cx, cz) turned so heading `yaw`
 * (0 faces −Z) points up, `scale` pixels per metre, as canvas `setTransform` arguments
 * [a, b, c, d, e, f]: screen x = a·x + c·z + e, screen y = b·x + d·z + f.
 */
export function mapTransform(
  cx: number,
  cz: number,
  yaw: number,
  scale: number,
  size: number,
): [number, number, number, number, number, number] {
  // Course forward is (−sin θ, −cos θ) and right (cos θ, −sin θ): right goes to +x, forward to −y.
  const a = scale * Math.cos(yaw);
  const c = -scale * Math.sin(yaw);
  const b = scale * Math.sin(yaw);
  const d = scale * Math.cos(yaw);
  return [a, b, c, d, size / 2 - (a * cx + c * cz), size / 2 - (b * cx + d * cz)];
}

/** A world point (x, z) on the map, in pixels from its top-left corner. */
export function toMap(m: readonly number[], x: number, z: number): [number, number] {
  return [m[0]! * x + m[2]! * z + m[4]!, m[1]! * x + m[3]! * z + m[5]!];
}

function polyline(points: readonly Vec3[], closed: boolean): Path2D {
  const p = new Path2D();
  points.forEach(([x, , z], i) => (i === 0 ? p.moveTo(x, z) : p.lineTo(x, z)));
  if (closed) p.closePath();
  return p;
}

/**
 * Round map in the corner: the route, its branches and the side streets around the player, turned
 * so the player's heading is up, with racers and police as dots.
 */
export class Minimap {
  private readonly canvas: HTMLCanvasElement;
  private readonly g: CanvasRenderingContext2D;
  private readonly route: Path2D;
  private readonly branches: Path2D[];
  private readonly sides: Path2D[];
  private readonly ratio: number;
  private time = 0;

  constructor(root: HTMLElement, track: Pick<TrackMeta, 'centerline' | 'branches' | 'sideStreets'>) {
    this.canvas = document.createElement('canvas');
    this.canvas.className = 'hud-minimap';
    this.ratio = Math.min(2, window.devicePixelRatio || 1);
    this.canvas.width = this.canvas.height = Math.round(SIZE * this.ratio);
    this.canvas.style.width = this.canvas.style.height = `${SIZE}px`;
    root.append(this.canvas);
    this.g = this.canvas.getContext('2d')!;
    this.route = polyline(track.centerline, true);
    this.branches = track.branches.map((b) => polyline(b.points, false));
    this.sides = track.sideStreets.map((s) => polyline(s.points, false));
  }

  /** Draw the map around the player at (x, z) facing `yaw`, with the other riders. */
  update(x: number, z: number, yaw: number, dots: readonly MapDot[], dt: number): void {
    this.time += dt;
    const { g, ratio } = this;
    const size = SIZE * ratio;
    const scale = size / 2 / RANGE;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, size, size);
    g.save();
    g.beginPath();
    g.arc(size / 2, size / 2, size / 2 - ratio, 0, Math.PI * 2);
    g.fillStyle = 'rgba(12, 12, 16, 0.66)';
    g.fill();
    g.clip();

    const m = mapTransform(x, z, yaw, scale, size);
    g.setTransform(...m);
    g.lineCap = 'round';
    g.lineJoin = 'round';
    const stroke = (p: Path2D, px: number, color: string) => {
      g.lineWidth = (px * ratio) / scale;
      g.strokeStyle = color;
      g.stroke(p);
    };
    for (const p of this.sides) stroke(p, SIDE_PX, 'rgba(160, 160, 170, 0.55)');
    for (const p of this.branches) stroke(p, BRANCH_PX, 'rgba(253, 230, 138, 0.75)');
    stroke(this.route, ROUTE_PX, '#fde68a');

    g.setTransform(1, 0, 0, 1, 0, 0);
    const blink = Math.floor(this.time * 4) % 2 === 0;
    for (const d of dots) {
      const [sx, sy] = toMap(m, d.x, d.z);
      g.beginPath();
      g.arc(sx, sy, (d.police ? 4.5 : 4) * ratio, 0, Math.PI * 2);
      g.fillStyle = d.police ? (blink ? '#ef4444' : '#3b82f6') : '#f8fafc';
      g.fill();
      g.lineWidth = 1.5 * ratio;
      g.strokeStyle = '#111';
      g.stroke();
    }
    // The player: an arrow at the centre, always pointing up.
    const c = size / 2;
    const r = 9 * ratio;
    g.beginPath();
    g.moveTo(c, c - r);
    g.lineTo(c + r * 0.7, c + r * 0.7);
    g.lineTo(c, c + r * 0.3);
    g.lineTo(c - r * 0.7, c + r * 0.7);
    g.closePath();
    g.fillStyle = '#facc15';
    g.fill();
    g.lineWidth = 2 * ratio;
    g.strokeStyle = '#111';
    g.stroke();
    g.restore();
    g.beginPath();
    g.arc(size / 2, size / 2, size / 2 - ratio, 0, Math.PI * 2);
    g.lineWidth = 2 * ratio;
    g.strokeStyle = 'rgba(255, 255, 255, 0.25)';
    g.stroke();
  }
}
