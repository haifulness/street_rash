import {
  MAIN_ROUTE,
  RouteNetwork,
  type NetworkPath,
  type RoutePosition,
  type StreetKind,
  type TrackMeta,
} from '@street-rash/track-format';

/** A fork is announced this many seconds before the rider reaches it… */
const HINT_LEAD_SEC = 2.5;
/** …but never closer or further than these, metres. */
const HINT_MIN = 25;
const HINT_MAX = 110;
/** How long the hint stays up, seconds. */
const HINT_SEC = 2;
/** How far into a branch its direction is measured, metres. */
const BRANCH_PROBE = 18;
/** Down a side street faster than this for this long, the rider is told to turn back. */
const OFF_ROUTE_SPEED = 3;
const OFF_ROUTE_SEC = 1;

const LABEL: Record<StreetKind, string> = {
  street: 'SHORTCUT',
  alley: 'ALLEY',
  plaza: 'ACROSS THE SQUARE',
  tunnel: 'UNDERPASS',
  bridge: 'OVERPASS',
};

/** A fork off the route: where it leaves, and which way it turns from the route's direction. */
export interface Fork {
  id: string;
  /** Main-route distance where the branch leaves the route, metres. */
  s: number;
  side: 'left' | 'right';
  label: string;
}

/** What the HUD should say about the way ahead. */
export interface Guidance {
  /** A fork coming up, e.g. "SHORTCUT ←", or null. */
  hint: string | null;
  /** The rider has ridden off the course down a side street. */
  offRoute: boolean;
}

/** The forks off the route, in route order, with the side each one turns off to. */
export function forksOf(network: RouteNetwork): Fork[] {
  const main = network.main;
  return network.paths
    .filter((p): p is NetworkPath => p.role === 'branch')
    .map((b) => {
      const at = main.pointAt(b.from);
      const yaw = main.yawAt(b.from);
      const ahead = b.path.pointAt(Math.min(BRANCH_PROBE, b.path.length));
      // Right of the course direction (-sin θ, -cos θ) is (cos θ, -sin θ).
      const right = (ahead.x - at.x) * Math.cos(yaw) - (ahead.z - at.z) * Math.sin(yaw);
      return { id: b.id, s: b.from, side: right >= 0 ? 'right' : 'left', label: LABEL[b.kind] } as const;
    })
    .sort((a, b) => a.s - b.s);
}

/** The hint text for a fork: its label and an arrow to its side. */
export function hintText(fork: Fork): string {
  return `${fork.label} ${fork.side === 'left' ? '←' : '→'}`;
}

/**
 * Tells the player about the way ahead: a short hint before each fork off the route, and whether
 * they have left the course down a side street (the sim's wrong-way rule doesn't cover side
 * streets, which aren't part of the course).
 */
export class RouteGuide {
  readonly network: RouteNetwork;
  readonly forks: Fork[];
  private pos: RoutePosition | null = null;
  /** The fork being announced and the seconds its hint has left. */
  private announced: string | null = null;
  private hintLeft = 0;
  private offRouteFor = 0;

  constructor(track: Pick<TrackMeta, 'centerline' | 'roadHalfWidth' | 'branches' | 'sideStreets'>) {
    this.network = new RouteNetwork(track);
    this.forks = forksOf(this.network);
  }

  /** Where the rider was found last. */
  get position(): RoutePosition | null {
    return this.pos;
  }

  /** The rider at (x, y, z) moving at `speed` m/s; `dt` seconds since the last call. */
  update(x: number, y: number, z: number, speed: number, dt: number): Guidance {
    const pos = this.network.locate(x, y, z, this.pos);
    this.pos = pos;
    const path = this.network.path(pos.path);

    this.offRouteFor = path.role === 'side' && Math.abs(speed) > OFF_ROUTE_SPEED ? this.offRouteFor + dt : 0;
    const offRoute = path.role === 'side' && this.offRouteFor >= OFF_ROUTE_SEC;

    this.hintLeft = Math.max(0, this.hintLeft - dt);
    if (pos.path === MAIN_ROUTE) {
      const reach = Math.min(HINT_MAX, Math.max(HINT_MIN, Math.abs(speed) * HINT_LEAD_SEC));
      const next = this.forks.find((f) => {
        const d = this.network.main.delta(pos.s, f.s);
        return d > 0 && d <= reach;
      });
      if (next && next.id !== this.announced) {
        this.announced = next.id;
        this.hintLeft = HINT_SEC;
      }
      // Passed (or turned back from) the fork: it may be announced again next lap.
      if (!next) this.announced = null;
    }
    const fork = this.forks.find((f) => f.id === this.announced);
    return { hint: this.hintLeft > 0 && fork ? hintText(fork) : null, offRoute };
  }
}
