import type { Vec3 } from './schema';

export interface PathPoint {
  x: number;
  y: number;
  z: number;
}

export interface Projection {
  /** Distance along the path, metres. */
  s: number;
  /** Signed distance to the right of the path's direction (seen from above), metres. */
  lateral: number;
  /** Squared horizontal distance to the path. */
  distanceSq: number;
  /** Height of the point above the path at the closest point, metres. */
  rise: number;
}

/** Where `project3` looks: an arc-length window and how far above or below the path a point may be. */
export interface ProjectOptions {
  /** Only points within this height of the path count (a road under a bridge is not the bridge). */
  maxRise?: number;
  /** Look only between these distances along the path; on a closed path the window may wrap. */
  from?: number;
  to?: number;
}

/**
 * A polyline measured by arc length. Closed paths wrap: `s` beyond the length continues from
 * the start. Distances are measured on the ground plane; `project3` can also skip parts of the path
 * at another height, for roads that cross over each other.
 */
export class Path {
  readonly length: number;
  private readonly xs: Float64Array;
  private readonly ys: Float64Array;
  private readonly zs: Float64Array;
  /** Arc length at each point; one extra entry for the closing segment of a closed path. */
  private readonly cum: Float64Array;

  constructor(
    points: readonly Vec3[],
    readonly closed: boolean,
  ) {
    if (points.length < 2) throw new RangeError('a path needs 2 or more points');
    const n = points.length;
    this.xs = new Float64Array(points.map((p) => p[0]));
    this.ys = new Float64Array(points.map((p) => p[1]));
    this.zs = new Float64Array(points.map((p) => p[2]));
    const segments = closed ? n : n - 1;
    this.cum = new Float64Array(segments + 1);
    for (let i = 0; i < segments; i++) {
      const j = (i + 1) % n;
      this.cum[i + 1] =
        this.cum[i]! + Math.hypot(this.xs[j]! - this.xs[i]!, this.zs[j]! - this.zs[i]!);
    }
    this.length = this.cum[segments]!;
  }

  get pointCount(): number {
    return this.xs.length;
  }

  /** `s` brought into [0, length] (wrapped on a closed path, clamped on an open one). */
  wrap(s: number): number {
    if (!this.closed) return Math.min(Math.max(s, 0), this.length);
    const r = s % this.length;
    return r < 0 ? r + this.length : r;
  }

  /** Signed shortest distance from `from` to `to` along a closed path (plain difference if open). */
  delta(from: number, to: number): number {
    const d = to - from;
    if (!this.closed) return d;
    const L = this.length;
    return ((((d + L / 2) % L) + L) % L) - L / 2;
  }

  /** Point at distance `s`. Writes into and returns `out`. */
  pointAt(s: number, out: PathPoint = { x: 0, y: 0, z: 0 }): PathPoint {
    const [i, t] = this.locate(s);
    const j = (i + 1) % this.xs.length;
    out.x = this.xs[i]! + (this.xs[j]! - this.xs[i]!) * t;
    out.y = this.ys[i]! + (this.ys[j]! - this.ys[i]!) * t;
    out.z = this.zs[i]! + (this.zs[j]! - this.zs[i]!) * t;
    return out;
  }

  /** Heading at `s` as a yaw (0 faces -Z, positive turns left), from the segment under `s`. */
  yawAt(s: number): number {
    const [i] = this.locate(s);
    const j = (i + 1) % this.xs.length;
    return Math.atan2(-(this.xs[j]! - this.xs[i]!), -(this.zs[j]! - this.zs[i]!));
  }

  /** Closest point on the path to (x, z), at any height. Linear in the point count. */
  project(x: number, z: number): Projection {
    return this.project3(x, 0, z);
  }

  /**
   * Closest point on the path to (x, y, z), measured on the ground plane, among the parts of the path
   * that pass within `maxRise` of the point's height and lie in the [`from`, `to`] window. With no
   * such part, `distanceSq` is Infinity. Linear in the number of segments searched.
   */
  project3(x: number, y: number, z: number, options: ProjectOptions = {}): Projection {
    const maxRise = options.maxRise ?? Infinity;
    let best = { s: 0, lateral: 0, distanceSq: Infinity, rise: 0 };
    const n = this.xs.length;
    const segments = this.cum.length - 1;
    let first = 0;
    let count = segments;
    if (options.from !== undefined && options.to !== undefined) {
      // A window over half the path searches all of it: simpler, and it can't wrap the wrong way.
      const from = this.closed ? options.from : Math.min(options.from, options.to);
      const span = this.closed
        ? this.wrap(options.to - options.from)
        : Math.abs(options.to - options.from);
      if (span < this.length / 2) {
        first = this.locate(from)[0];
        const last = this.locate(from + span)[0];
        count = ((last - first + segments) % segments) + 1;
      }
    }
    for (let k = 0; k < count; k++) {
      const i = (first + k) % segments;
      const j = (i + 1) % n;
      const ax = this.xs[i]!;
      const az = this.zs[i]!;
      const dx = this.xs[j]! - ax;
      const dz = this.zs[j]! - az;
      const len2 = dx * dx + dz * dz || 1e-12;
      const t = Math.min(1, Math.max(0, ((x - ax) * dx + (z - az) * dz) / len2));
      const px = ax + dx * t;
      const pz = az + dz * t;
      const d2 = (x - px) ** 2 + (z - pz) ** 2;
      if (d2 < best.distanceSq) {
        const rise = y - (this.ys[i]! + (this.ys[j]! - this.ys[i]!) * t);
        if (Math.abs(rise) > maxRise) continue;
        // Right of travel direction (dx, dz) seen from above (+Y up) is (-dz, dx).
        const lateral = ((x - px) * -dz + (z - pz) * dx) / Math.sqrt(len2);
        best = { s: this.cum[i]! + Math.sqrt(len2) * t, lateral, distanceSq: d2, rise };
      }
    }
    return best;
  }

  /** Segment index and fraction for distance `s`. */
  private locate(s: number): [number, number] {
    const w = this.wrap(s);
    let lo = 0;
    let hi = this.cum.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (this.cum[mid]! <= w) lo = mid;
      else hi = mid;
    }
    const seg = this.cum[lo + 1]! - this.cum[lo]!;
    return [lo, seg > 0 ? (w - this.cum[lo]!) / seg : 0];
  }
}
