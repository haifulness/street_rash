import { Path } from './path';
import type { StreetKind, TrackMeta } from './schema';

/** The main route's id among the network's paths. */
export const MAIN_ROUTE = 'route';

/** What a path is to the race: the lap itself, another way round part of it, or a street off it. */
export type PathRole = 'route' | 'branch' | 'side';

export interface NetworkPath {
  id: string;
  role: PathRole;
  kind: StreetKind;
  path: Path;
  /** Kerb-to-centre distance, metres. */
  halfWidth: number;
  /** Main-route distance where a branch leaves the route (the start of a side street's for a side street). */
  from: number;
  /** Main-route distance where a branch rejoins the route (equal to `from` for a side street). */
  to: number;
}

/** Where a point is on the network. */
export interface RoutePosition {
  /** Id of the path it is on: MAIN_ROUTE, a branch id or a side-street id. */
  path: string;
  /** Distance along that path, metres. */
  s: number;
  /**
   * The equivalent distance along the main route, metres: on a branch it runs evenly from the
   * branch's `from` to its `to`, so a lap measures the same whichever way a rider goes.
   */
  mainS: number;
  /** Signed distance to the right of the path's driving direction, metres. */
  lateral: number;
  /** Horizontal distance from the path's centre, metres. */
  distance: number;
  /** Within the path's kerbs. */
  onRoad: boolean;
}

/** How far above or below a road a point may be and still be on it, metres: under a 6 m bridge is not on it. */
export const MAX_RISE = 2.5;
/** How far past its kerb a point may be and still be counted on a path, metres. */
const KERB_SLACK = 3;
/** How far along the path from the last position the projector looks first, metres either way. */
const WINDOW = 40;
/** Distance from an open path's end within which a point counts as having reached it, metres. */
const END_SLACK = 0.05;
/** Preference order where paths overlap equally (at a fork, the route wins). */
const ROLE_ORDER: Record<PathRole, number> = { route: 0, branch: 1, side: 2 };

type NetworkSource = Pick<TrackMeta, 'centerline' | 'roadHalfWidth' | 'branches' | 'sideStreets'>;

/**
 * The street network of a track: the main route (the lap), branches that leave and rejoin it, and
 * side streets off it. `locate` finds where a point is, aware of height, so a road under a bridge is
 * never mistaken for the bridge, and of where the point was last, so a rider at a fork or junction
 * stays on the way they took instead of flickering between paths. Pure and deterministic.
 */
export class RouteNetwork {
  readonly main: Path;
  readonly paths: readonly NetworkPath[];
  private readonly byId: Map<string, NetworkPath>;

  constructor(track: NetworkSource) {
    this.main = new Path(track.centerline, true);
    const main: NetworkPath = {
      id: MAIN_ROUTE,
      role: 'route',
      kind: 'street',
      path: this.main,
      halfWidth: track.roadHalfWidth ?? 4,
      from: 0,
      to: this.main.length,
    };
    const branches = track.branches.map((b): NetworkPath => ({
      id: b.id,
      role: 'branch',
      kind: b.kind,
      path: new Path(b.points, false),
      halfWidth: b.halfWidth,
      from: this.main.wrap(b.from),
      to: this.main.wrap(b.to),
    }));
    const sides = track.sideStreets.map((x): NetworkPath => {
      const [px, py, pz] = x.points[0]!;
      const at = this.main.project3(px, py, pz, { maxRise: MAX_RISE });
      const s = Number.isFinite(at.distanceSq) ? at.s : this.main.project(px, pz).s;
      return {
        id: x.id,
        role: 'side',
        kind: x.kind,
        path: new Path(x.points, false),
        halfWidth: x.halfWidth,
        from: s,
        to: s,
      };
    });
    this.paths = [main, ...branches, ...sides];
    this.byId = new Map(this.paths.map((p) => [p.id, p]));
  }

  /** The path with this id; throws for an unknown id. */
  path(id: string): NetworkPath {
    const p = this.byId.get(id);
    if (!p) throw new RangeError(`no path "${id}" in the network`);
    return p;
  }

  /** Main-route distance of the point `s` metres along path `id`. */
  mainS(id: string, s: number): number {
    const p = this.path(id);
    if (p.role === 'route') return this.main.wrap(s);
    if (p.role === 'side') return p.from;
    const span = this.main.wrap(p.to - p.from);
    const f = p.path.length > 0 ? Math.min(Math.max(s / p.path.length, 0), 1) : 0;
    return this.main.wrap(p.from + span * f);
  }

  /** Driving direction of path `id` at `s`, as a sim yaw. */
  yawAt(id: string, s: number): number {
    return this.path(id).path.yawAt(s);
  }

  /**
   * Where (x, y, z) is on the network. Pass the last position of the same rider or agent as `prev`:
   * the projector keeps it on that path while it is still on it, and searches every path only when it
   * has left it (over its kerb onto another road, well past its kerb, or off an open path's end).
   * Without `prev`, it searches every path.
   */
  locate(x: number, y: number, z: number, prev?: RoutePosition | null): RoutePosition {
    if (prev) {
      const kept = this.keep(prev, x, y, z);
      if (kept) return kept;
    }
    return (
      this.nearest(x, y, z, MAX_RISE, prev?.path) ??
      // Off every road at its height (flying off a ramp, fallen through): the nearest at any height.
      this.nearest(x, y, z, Infinity, prev?.path)!
    );
  }

  /** The position on `prev`'s path near its last place, if the point is still on that path. */
  private keep(prev: RoutePosition, x: number, y: number, z: number): RoutePosition | null {
    const p = this.byId.get(prev.path);
    if (!p) return null;
    const pr = p.path.project3(x, y, z, {
      maxRise: MAX_RISE,
      from: prev.s - WINDOW,
      to: prev.s + WINDOW,
    });
    if (!Number.isFinite(pr.distanceSq)) return null;
    const distance = Math.sqrt(pr.distanceSq);
    if (distance > p.halfWidth + KERB_SLACK) return null;
    // Past the end of a branch or side street: let the search hand over to the road it meets.
    if (!p.path.closed && (pr.s <= END_SLACK || pr.s >= p.path.length - END_SLACK)) return null;
    const here = this.position(p, pr.s, pr.lateral, distance);
    if (here.onRoad) return here;
    // Over the kerb: if that is onto another road (the way a fork splits off), take it.
    const other = this.nearest(x, y, z, MAX_RISE, p.id);
    return other && other.onRoad && other.path !== p.id ? other : here;
  }

  /** The best path for the point among those within `maxRise` of its height, or null if none. */
  private nearest(
    x: number,
    y: number,
    z: number,
    maxRise: number,
    last?: string,
  ): RoutePosition | null {
    let best: RoutePosition | null = null;
    let bestScore = Infinity;
    let bestRank = Infinity;
    for (const p of this.paths) {
      const pr = p.path.project3(x, y, z, { maxRise });
      if (!Number.isFinite(pr.distanceSq)) continue;
      const distance = Math.sqrt(pr.distanceSq);
      // How far outside its kerbs the point is (negative inside), so a wide road beats a narrow one
      // where both cover the point; on a tie, the path it was on, then the route, then branches.
      const score = distance - p.halfWidth;
      const rank = p.id === last ? -1 : ROLE_ORDER[p.role];
      const inside = score <= 0;
      const bestInside = bestScore <= 0;
      const better =
        best === null ||
        (inside && !bestInside) ||
        (inside === bestInside &&
          (inside
            ? rank < bestRank || (rank === bestRank && score < bestScore)
            : score < bestScore));
      if (better) {
        best = this.position(p, pr.s, pr.lateral, distance);
        bestScore = score;
        bestRank = rank;
      }
    }
    return best;
  }

  private position(p: NetworkPath, s: number, lateral: number, distance: number): RoutePosition {
    return {
      path: p.id,
      s,
      mainS: this.mainS(p.id, s),
      lateral,
      distance,
      onRoad: distance <= p.halfWidth,
    };
  }
}
