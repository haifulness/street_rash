import {
  MAX_RISE,
  Path,
  type NetworkPath,
  type RouteNetwork,
  type RoutePosition,
  type TrackMeta,
  type Vec3,
} from '@street-rash/track-format';
import type { Personality } from './personalities';
import type { Rng } from '../rng';

/** Spacing of the samples of where the road edges are along a bot line, metres. */
export const EDGE_STEP = 2;
/** A bump counts on a line that passes within this far of it, metres. */
const BUMP_REACH = 8;

/**
 * A closed line a bot follows round the whole lap: the track's racing line, with the racing line of
 * every branch the bot has chosen spliced in where the branch leaves and rejoins the route.
 */
export interface BotLine {
  path: Path;
  /** Distances along `path` of the speed bumps on it. */
  bumps: number[];
  /** The line's distance right of its road's centre, every EDGE_STEP metres. */
  fromCentre: Float32Array;
  /** Its road's kerb-to-centre distance, every EDGE_STEP metres. */
  halfWidth: Float32Array;
}

/** A branch a bot can take, and the stretch of route where it makes up its mind. */
export interface Fork {
  /** Bit for this branch in a line's set of branches taken. */
  bit: number;
  branch: NetworkPath;
  /** Main-route distance from which the bot decides, metres: well before the split. */
  decideFrom: number;
  /** Main-route distance by which it has decided (it must swap lines while they still coincide). */
  decideBy: number;
}

/** A bot makes up its mind about a fork this far before it, metres along the route... */
const DECIDE_FROM = 90;
/** ...and no later than this far before it, while its two lines still run together. */
const DECIDE_BY = 25;

/**
 * Every line a bot can follow, by the set of branches it takes (a bit mask over `forks`), built when
 * first asked for. Deterministic: the same track always gives the same lines.
 */
export class BotLines {
  readonly forks: readonly Fork[];
  private readonly racing: Path;
  /** Distance along the racing line of every racing-line point. */
  private readonly racingS: number[];
  private readonly lines = new Map<number, BotLine>();

  constructor(
    private readonly network: RouteNetwork,
    private readonly track: Pick<TrackMeta, 'racingLine' | 'bumps' | 'branches'>,
  ) {
    this.racing = new Path(track.racingLine, true);
    this.racingS = [0];
    const pts = track.racingLine;
    for (let k = 1; k < pts.length; k++) {
      const a = pts[k - 1]!;
      const b = pts[k]!;
      this.racingS.push(this.racingS[k - 1]! + Math.hypot(b[0] - a[0], b[2] - a[2]));
    }
    const main = network.main;
    this.forks = network.paths
      .filter((p) => p.role === 'branch')
      .map((branch, k) => ({
        bit: 1 << k,
        branch,
        decideFrom: main.wrap(branch.from - DECIDE_FROM),
        decideBy: main.wrap(branch.from - DECIDE_BY),
      }));
  }

  /** The line through the branches in `taken` (a mask of fork bits). */
  line(taken: number): BotLine {
    let line = this.lines.get(taken);
    if (!line) {
      line = this.build(taken);
      this.lines.set(taken, line);
    }
    return line;
  }

  private build(taken: number): BotLine {
    const path = new Path(this.splice(taken), true);
    // Where its road's edges are, from the network: the route's, or the branch's along a branch.
    const n = Math.ceil(path.length / EDGE_STEP);
    const fromCentre = new Float32Array(n);
    const halfWidth = new Float32Array(n);
    let at: RoutePosition | null = null;
    for (let k = 0; k < n; k++) {
      const p = path.pointAt(k * EDGE_STEP);
      at = this.network.locate(p.x, p.y, p.z, at);
      fromCentre[k] = at.lateral;
      halfWidth[k] = this.network.path(at.path).halfWidth;
    }
    const bumps: number[] = [];
    for (const b of this.track.bumps) {
      const [x, y, z] = b.position;
      const on = path.project3(x, y, z, { maxRise: MAX_RISE });
      if (on.distanceSq <= BUMP_REACH ** 2) bumps.push(on.s);
    }
    return { path, bumps, fromCentre, halfWidth };
  }

  /** The racing line's points with each taken branch's racing line in place of the stretch it skips. */
  private splice(taken: number): Vec3[] {
    const pts = this.track.racingLine;
    const L = this.racing.length;
    const cuts = this.forks
      .filter((f) => taken & f.bit)
      .map((f) => {
        const b = this.track.branches.find((x) => x.id === f.branch.id)!;
        const [a0, a1] = [b.racingLine[0]!, b.racingLine[b.racingLine.length - 1]!];
        const from = this.racing.project3(a0[0], a0[1], a0[2], { maxRise: MAX_RISE }).s;
        const to = this.racing.project3(a1[0], a1[1], a1[2], { maxRise: MAX_RISE }).s;
        return { from, span: this.racing.wrap(to - from), points: b.racingLine, done: false };
      });
    if (!cuts.length) return pts.slice();
    const cutAt = (s: number) => cuts.find((c) => this.racing.wrap(s - c.from) <= c.span);
    // Start from a point no branch replaces, and go once round.
    const start = this.racingS.findIndex((s) => !cutAt(s));
    const out: Vec3[] = [];
    for (let k = 0; k < pts.length; k++) {
      const i = (start + k) % pts.length;
      const cut = cutAt(this.racingS[i]! % L);
      if (!cut) {
        out.push(pts[i]!);
      } else if (!cut.done) {
        out.push(...cut.points);
        cut.done = true;
      }
    }
    return out;
  }
}

/**
 * Whether a racer takes a branch. Bolder, sharper riders favour alleys and cut-throughs; a plain
 * alternative street is a coin toss. Seeded, so a race replays the same.
 */
export function takesBranch(personality: Personality, branch: NetworkPath, rng: Rng): boolean {
  const lean =
    branch.kind === 'street' ? 0.5 : 0.25 + 0.3 * personality.skill + 0.25 * personality.aggression;
  return rng.next() < lean;
}

/** Whether main-route distance `s` is in the stretch from `from` to `to` (which may wrap). */
export function within(main: Path, s: number, from: number, to: number): boolean {
  return main.wrap(s - from) <= main.wrap(to - from);
}
