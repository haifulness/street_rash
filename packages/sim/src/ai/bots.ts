import { getWeapon, NEUTRAL_INPUT, SIM_HZ, type InputCommand } from '@street-rash/shared';
import {
  MAIN_ROUTE,
  MAX_RISE,
  RouteNetwork,
  type Path,
  type Projection,
  type RoutePosition,
  type TrackMeta,
} from '@street-rash/track-format';
import { AGENT, AGENT_STRIDE, KIND } from '../ambient/kinds';
import { Rng } from '../rng';
import { SNAPSHOT, SNAPSHOT_STRIDE, type Sim, type SimSnapshot } from '../world';
import {
  personalityFor,
  POLICE_PERSONALITY,
  rubberBand,
  type Difficulty,
  type Personality,
} from './personalities';
import { BotLines, EDGE_STEP, takesBranch, within, type BotLine } from './route-choice';

/** Lateral offsets a bot considers when something is in the way, relative to its own line. */
const OFFSETS = [0, -1.5, 1.5, -3, 3, -4.5, 4.5, -6, 6];
/** Bots keep this far inside the kerb, metres. */
const KERB_MARGIN = 0.9;
/** Speed a bot plans to pass things at even when slow or stopped, m/s: so a stopped car still blocks. */
const PLAN_SPEED = 5;
/** Clearance kept around obstacles, metres (on top of their half width and the bike's). */
const CLEARANCE = 0.7;
const BIKE_HALF_WIDTH = 0.4;
/** Clearance kept from vehicles, metres. */
const VEHICLE_CLEARANCE = 1.1;
const BIKE_HALF_LENGTH = 1.0;
/** Speed a boxed-in bot edges along at while steering for a gap, m/s (below a crash). */
const CREEP_SPEED = 1.5;
/** Shortest pursuit look-ahead, metres. */
const MIN_LOOK = 5;
/** Closest an attacking bot rides to its target, centre to centre, metres. */
const ATTACK_MIN_GAP = 1.2;
/** Seconds of following distance kept behind slower traffic. */
const FOLLOW_HEADWAY_SEC = 0.5;
/** Speed oncoming traffic is assumed to come at when deciding how far ahead to look, m/s. */
const ONCOMING_SPEED = 12;
/** Obstacles that close on the bot within this many seconds are avoided. */
const HORIZON_SEC = 2.2;
/** Speed over a speed bump, m/s, at full skill. */
const BUMP_SPEED = 15;
/** How quickly the chosen offset moves, metres per second. */
const OFFSET_RATE = 2.5;
/** How far along its line from where it was a bot looks for itself first, metres either way. */
const TRACK_WINDOW = 40;
/** Further than this from its line, a bot looks along all of it (after a reset, say), metres. */
const LOST_DISTANCE = 15;

interface Obstacle {
  /** Free road between the bot's nose and the obstacle, along the course, metres (negative: overlapping). */
  gap: number;
  /** Right of the racing line, metres. */
  lateral: number;
  /** Half its width across the course, metres. */
  halfWidth: number;
  /** Speed along the course, m/s (negative: coming toward the bot). */
  speed: number;
  /** A vehicle driving the other way. */
  oncoming: boolean;
  /** A car, truck or scooter: given more room, since they can't be pushed aside. */
  vehicle: boolean;
}

/** A leaving police bike rolls along at this speed, m/s, at the road edge. */
const LEAVE_SPEED = 7;
/** A hunting cop fires nitro when its target is at least this far ahead, metres. */
const HUNT_NITRO_GAP = 8;
/** A hunting cop lines up beside its target from this far back, metres. */
const HUNT_LINE_UP = 25;
/** An attacking bot goes after a rider this far ahead or behind it, metres. */
const ATTACK_WINDOW = 7;
/**
 * Duels: an aggressive racer picks a rider within DUEL_RANGE on its way, rides up beside them (or
 * lets them come level) and holds there to fight, for DUEL_MIN_SEC to DUEL_MAX_SEC or until it lands
 * a blow, either of them goes down, or they get more than DUEL_BREAK apart. Checked every
 * DUEL_CHECK_TICKS; the chance per check is aggression × DUEL_CHANCE. A finished duel is followed by
 * a rest of DUEL_REST_MIN_SEC to DUEL_REST_MAX_SEC.
 */
const DUEL_RANGE = 30;
const DUEL_BREAK = 45;
const DUEL_MIN_SEC = 4;
const DUEL_MAX_SEC = 8;
const DUEL_CHECK_TICKS = 30;
const DUEL_CHANCE = 0.4;
const DUEL_MIN_AGGRESSION = 0.3;
const DUEL_REST_MIN_SEC = 5;
const DUEL_REST_MAX_SEC = 10;
/** A duel ends when its target slows below this (boxed in, crawling back to its line), m/s… */
const DUEL_MIN_TARGET_SPEED = 6;
/** …and a duelling racer waiting for its target never slows below this, m/s. */
const DUEL_WAIT_SPEED = 8;
/** The player counts as this much closer when a bot picks whom to duel. */
const DUEL_PLAYER_PULL = 0.5;

/**
 * What a bot is doing. Racers race; a police bike hunts one racer, then leaves; parked bikes do
 * nothing.
 */
export type BotMode =
  { kind: 'race' } | { kind: 'hunt'; target: number } | { kind: 'leave' } | { kind: 'off' };

/** How fast a bot can move across the road at `speed`, metres per second. */
const lateralRate = (speed: number): number => Math.max(OFFSET_RATE, speed * 0.3);

interface BotState {
  riderId: number;
  personality: Personality;
  /** This bot's own line: a fixed offset from the racing line, metres right. */
  lineOffset: number;
  /** Current offset, moving toward the chosen one. */
  offset: number;
  /** The branches it is taking this lap (a mask of fork bits), and the line through them. */
  taken: number;
  line: BotLine;
  /** Distance along `line` where it was last tick; NaN when it has to look along all of it. */
  s: number;
  /** Where it is on the street network. */
  pos: RoutePosition | null;
  /** Per fork: already decided on this approach to it. */
  decided: boolean[];
  rng: Rng;
  mode: BotMode;
  /** The rider this racer is fighting now: until which tick, and their health when it began. */
  duel: { target: number; until: number; health: number } | null;
  /** No new duel before this tick. */
  duelAfter: number;
  /** Last decision, for dev overlays and tuning. */
  debug: BotDebug;
}

export interface BotDebug {
  /** Speed the bot aimed for, m/s. */
  target: number;
  /** Offset from the racing line it steered for, metres right. */
  offset: number;
  /** Something blocked every offset and the bot slowed to follow it. */
  blocked: boolean;
  /** Closing in on a rider to swing. */
  attacking: boolean;
  /** The rider it is duelling, or -1. */
  duel: number;
}

export interface BotOptions {
  /** Riders driven by bots. */
  riders: readonly number[];
  /** The rider bots measure themselves against for rubber-banding (the player); none for police. */
  player?: number;
  /** These bots ride police bikes: one police personality, and they start parked. */
  police?: boolean;
  difficulty?: Difficulty;
  seed: number;
}

/**
 * Bot riders. Each tick they read the sim and produce an `InputCommand` per bot, exactly like the
 * player's keyboard: no special physics. They follow the racing line by pure pursuit at their own
 * offset, pick a speed from the bends and bumps ahead, swerve or slow for traffic, animals and other
 * riders, swing at riders alongside and fire nitro on straights. Before each fork in the street
 * network a racing bot picks a way (bolder, sharper bots favour shortcuts) and follows a line through
 * it; a hunting cop goes the way its target went. Deterministic from the seed.
 */
export class Bots {
  private readonly network: RouteNetwork;
  private readonly lines: BotLines;
  /** The line of the bot deciding now. */
  private cur: BotLine;
  private readonly bots: BotState[];
  private readonly player: number | undefined;
  private readonly rubber: number;
  private snap: SimSnapshot | undefined;
  private readonly obstacles: Obstacle[] = [];

  constructor(
    private readonly sim: Sim,
    track: TrackMeta,
    options: BotOptions,
  ) {
    const difficulty = options.difficulty ?? 'normal';
    this.network = new RouteNetwork(track);
    this.lines = new BotLines(this.network, track);
    this.cur = this.lines.line(0);
    this.player = options.player;
    this.rubber = rubberBand(difficulty);
    const rng = new Rng((options.seed ^ 0x5eed_b075) >>> 0);
    this.bots = options.riders.map((riderId, i) => {
      const lineOffset = rng.range(-1, 1);
      return {
        riderId,
        personality: options.police ? POLICE_PERSONALITY : personalityFor(i, difficulty),
        lineOffset,
        offset: lineOffset,
        taken: 0,
        line: this.cur,
        s: NaN,
        pos: null,
        decided: this.lines.forks.map(() => false),
        rng: new Rng(Math.floor(rng.next() * 2 ** 32)),
        mode: options.police ? { kind: 'off' as const } : { kind: 'race' as const },
        duel: null,
        duelAfter: 0,
        debug: { target: 0, offset: lineOffset, blocked: false, attacking: false, duel: -1 },
      };
    });
  }

  debug(riderId: number): Readonly<BotDebug> | undefined {
    return this.bots.find((b) => b.riderId === riderId)?.debug;
  }

  personality(riderId: number): Personality | undefined {
    return this.bots.find((b) => b.riderId === riderId)?.personality;
  }

  /** Change what a bot is doing (police: hunt a racer, leave, park). */
  setMode(riderId: number, mode: BotMode): void {
    const bot = this.bots.find((b) => b.riderId === riderId);
    if (bot) bot.mode = mode;
  }

  /** Fill `inputs[riderId]` for every bot. Call once per tick before `sim.step(inputs)`. */
  drive(inputs: InputCommand[]): void {
    this.snap = this.sim.snapshot(this.snap);
    for (const bot of this.bots) inputs[bot.riderId] = this.decide(bot, this.snap);
  }

  private decide(bot: BotState, snap: SimSnapshot): InputCommand {
    const i = bot.riderId;
    const mode = bot.mode;
    if (mode.kind === 'off') return NEUTRAL_INPUT;
    const status = this.sim.riderStatus(i);
    if (status.crashed || this.sim.race?.started === false) return NEUTRAL_INPUT;
    const stats = this.sim.stats(i);
    const p = bot.personality;
    const r = snap.riders;
    const o = i * SNAPSHOT_STRIDE;
    const x = r[o + SNAPSHOT.POS]!;
    const y = r[o + SNAPSHOT.POS + 1]!;
    const z = r[o + SNAPSHOT.POS + 2]!;
    const speed = r[o + SNAPSHOT.SPEED]!;
    const heading = headingOf(r, o);
    this.chooseWay(bot, x, y, z, snap);
    this.cur = bot.line;
    const here = this.locate(bot, x, y, z);

    // Mild rubber-banding: a little bolder behind the player, a little more careful ahead. It moves
    // how hard the bot corners and brakes, never past what the bike can do.
    const race = this.sim.race;
    let skill = p.skill;
    if (race && mode.kind === 'race' && this.player !== undefined && i !== this.player) {
      const gap = race.progress(this.player) - race.progress(i);
      skill = clamp(skill + this.rubber * 2 * clamp(gap / 150, -1, 1), 0.3, 1);
    }

    // Speed the course allows: bends ahead (corner speed plus braking room) and bumps. Riding off
    // its own line tightens the bend, so it corners more carefully there.
    const offLine = Math.abs(bot.offset - bot.lineOffset);
    const lateralGrip = stats.grip * (0.45 + 0.3 * skill) * Math.max(0.6, 1 - 0.08 * offLine);
    const decel = stats.brakeDecel * (0.5 + 0.3 * skill);
    let target = this.cornerSpeed(here.s, speed, lateralGrip, decel, stats.topSpeed);
    for (const b of this.cur.bumps) {
      const d = this.line.delta(here.s, b);
      if (d < -2 || d > 40) continue;
      const over = BUMP_SPEED * (0.7 + 0.3 * skill);
      target = Math.min(target, Math.sqrt(over * over + 2 * decel * Math.max(0, d - 3)));
    }

    // A hunting cop, or a racer in a duel, catches up flat out, then holds station beside its
    // target (waiting for one that is behind); a leaving cop rolls along at the road edge.
    if (mode.kind === 'race') this.updateDuel(bot, here.s, snap);
    else bot.duel = null;
    const foe = mode.kind === 'hunt' ? mode.target : (bot.duel?.target ?? -1);
    let hunted: { ahead: number; lateral: number } | null = null;
    if (foe >= 0) {
      const to = foe * SNAPSHOT_STRIDE;
      const t = this.onLine(
        r[to + SNAPSHOT.POS]!,
        r[to + SNAPSHOT.POS + 1]!,
        r[to + SNAPSHOT.POS + 2]!,
      );
      hunted = { ahead: this.line.delta(here.s, t.s), lateral: t.lateral };
      // Close in on the target, then hold level with it.
      if (hunted.ahead < 6)
        target = Math.min(
          target,
          Math.max(
            mode.kind === 'hunt' ? 0 : DUEL_WAIT_SPEED,
            r[to + SNAPSHOT.SPEED]! + clamp(hunted.ahead * 1.5, -4, 3),
          ),
        );
    } else if (mode.kind === 'leave') {
      target = Math.min(target, LEAVE_SPEED);
    }

    // Things in the way: the nearest clear offset, else brake to stop short of the blocker.
    // A cop doesn't queue behind the racer it hunts: it rides up beside it (huntOffset).
    this.gather(
      i,
      x,
      z,
      here.s,
      here.lateral,
      speed,
      snap,
      foe,
    );
    const choice = this.chooseOffset(bot, speed, here.s, here.lateral, decel, target);
    if (choice.blockedSpeed !== null) target = Math.min(target, choice.blockedSpeed);
    const reach = getWeapon(status.weapon).reach;
    // Only go after a rider when nothing else is in the way.
    const [lo, hi] = this.offsetRange(here.s);
    const attack =
      choice.blockedSpeed !== null
        ? null
        : mode.kind === 'leave'
          ? hi - 0.5
          : hunted
            ? this.huntOffset(hunted, here.lateral, reach, lo, hi)
            : this.attackOffset(bot, i, reach, here.s, here.lateral, x, z, snap);
    const want = attack ?? choice.offset;
    const step = lateralRate(speed) / 60;
    bot.offset += Math.max(-step, Math.min(step, want - bot.offset));

    // Pure pursuit on the offset line.
    const [tx, tz] = this.pursuitPoint(here.s, bot.offset, x, z, 6 + speed * 0.5);
    const fx = -Math.sin(heading);
    const fz = -Math.cos(heading);
    const dx = tx - x;
    const dz = tz - z;
    const angle = Math.atan2(fx * dz - fz * dx, fx * dx + fz * dz);
    const steer = clamp(angle * (1.8 + 0.6 * p.skill), -1, 1);

    bot.debug.target = target;
    bot.debug.offset = bot.offset;
    bot.debug.blocked = choice.blockedSpeed !== null;
    bot.debug.attacking = attack !== null;
    bot.debug.duel = bot.duel?.target ?? -1;
    const throttle = speed < target - 0.3 ? 1 : speed < target ? 0.4 : 0;
    const brake = speed > target + 1.2 ? clamp((speed - target) / 6, 0.2, 1) : 0;

    return {
      throttle,
      brake,
      steer,
      swing:
        status.swingReady &&
        mode.kind !== 'leave' &&
        this.wantsSwing(
          bot,
          i,
          reach,
          x,
          z,
          heading,
          snap,
          foe >= 0 ? foe : null,
          mode.kind === 'hunt' ? 0.25 : 0.12 + p.aggression * 0.15,
        ),
      nitro:
        status.nitro.phase === 'ready' &&
        brake === 0 &&
        (hunted
          ? hunted.ahead > HUNT_NITRO_GAP
          : mode.kind === 'race' &&
            this.straightAhead(here.s, 120) &&
            bot.rng.next() < p.nitroHabit * 0.02),
    };
  }

  /**
   * The point to steer at: `look` metres down the line at `offset`, kept on the road there. In a
   * bend the straight path to a far point cuts across the inside kerb, so the look-ahead is shortened
   * until the middle of that path is on the road too.
   */
  private pursuitPoint(
    s: number,
    offset: number,
    x: number,
    z: number,
    look: number,
  ): [number, number] {
    for (let d = look; ; d *= 0.75) {
      const ts = s + Math.max(d, MIN_LOOK);
      const [lo, hi] = this.offsetRange(ts);
      const o = clamp(offset, lo, hi);
      const tp = this.line.pointAt(ts);
      const ty = this.line.yawAt(ts);
      const tx = tp.x + Math.cos(ty) * o;
      const tz = tp.z - Math.sin(ty) * o;
      if (d <= MIN_LOOK) return [tx, tz];
      // Only near the bot, or on a figure-8 the line crossing overhead would match too.
      const mid = this.line.project3((x + tx) / 2, 0, (z + tz) / 2, { from: s - 5, to: ts + 5 });
      const [mlo, mhi] = this.offsetRange(mid.s);
      if (mid.lateral >= mlo && mid.lateral <= mhi) return [tx, tz];
    }
  }

  /** Offsets from the racing line at `s` that keep the bike on the road. */
  private edgeIndex(s: number): number {
    return Math.floor(this.line.wrap(s) / EDGE_STEP) % this.cur.fromCentre.length;
  }

  private offsetRange(s: number): [number, number] {
    const k = this.edgeIndex(s);
    const fromCentre = this.cur.fromCentre[k]!;
    const half = this.cur.halfWidth[k]! - KERB_MARGIN;
    return [-half - fromCentre, half - fromCentre];
  }

  /** The line of the bot deciding now. */
  private get line(): Path {
    return this.cur.path;
  }

  /**
   * Before each fork, pick a way and switch to the line through it while the two lines still run
   * together. A racer goes by its personality, a hunting cop the way its target went, any other
   * police bike stays on the route. Each fork is decided once per approach.
   */
  private chooseWay(bot: BotState, x: number, y: number, z: number, snap: SimSnapshot): void {
    const forks = this.lines.forks;
    if (!forks.length) return;
    bot.pos = this.network.locate(x, y, z, bot.pos);
    const main = this.network.main;
    let taken = bot.taken;
    forks.forEach((f, k) => {
      if (!within(main, bot.pos!.mainS, f.decideFrom, f.branch.to)) {
        bot.decided[k] = false;
        return;
      }
      if (bot.decided[k] || bot.pos!.path !== MAIN_ROUTE) return;
      if (!within(main, bot.pos!.mainS, f.decideFrom, f.decideBy)) return;
      bot.decided[k] = true;
      let take = false;
      if (bot.mode.kind === 'race') take = takesBranch(bot.personality, f.branch, bot.rng);
      else if (bot.mode.kind === 'hunt') {
        const o = bot.mode.target * SNAPSHOT_STRIDE;
        const r = snap.riders;
        const at = this.network.locate(
          r[o + SNAPSHOT.POS]!,
          r[o + SNAPSHOT.POS + 1]!,
          r[o + SNAPSHOT.POS + 2]!,
        );
        take = at.path === f.branch.id;
      }
      taken = take ? taken | f.bit : taken & ~f.bit;
    });
    if (taken !== bot.taken) {
      bot.taken = taken;
      bot.line = this.lines.line(taken);
      bot.s = NaN;
    }
  }

  /** Where the bot is on its line: near where it was, at its height. */
  private locate(bot: BotState, x: number, y: number, z: number): Projection {
    let here: Projection | null = Number.isNaN(bot.s)
      ? null
      : this.line.project3(x, y, z, {
          maxRise: MAX_RISE,
          from: bot.s - TRACK_WINDOW,
          to: bot.s + TRACK_WINDOW,
        });
    if (!here || here.distanceSq > LOST_DISTANCE ** 2) here = this.onLine(x, y, z);
    bot.s = here.s;
    return here;
  }

  /** The closest point of the current line to (x, y, z), at that height if any of it is. */
  private onLine(x: number, y: number, z: number): Projection {
    const at = this.line.project3(x, y, z, { maxRise: MAX_RISE });
    return Number.isFinite(at.distanceSq) ? at : this.line.project(x, z);
  }

  /** Fastest speed now that still makes every bend in the next stretch. */
  private cornerSpeed(s: number, speed: number, grip: number, decel: number, top: number): number {
    let target = top;
    const reach = 20 + (speed * speed) / (2 * decel);
    for (let d = 4; d <= reach; d += 4) {
      const a = this.line.yawAt(s + d);
      const b = this.line.yawAt(s + d + 8);
      const curvature = Math.abs(Math.atan2(Math.sin(b - a), Math.cos(b - a))) / 8;
      if (curvature < 1e-3) continue;
      const corner = Math.sqrt(grip / curvature);
      target = Math.min(target, Math.sqrt(corner * corner + 2 * decel * Math.max(0, d - 4)));
    }
    return target;
  }

  private straightAhead(s: number, distance: number): boolean {
    const a = this.line.yawAt(s);
    for (let d = 10; d <= distance; d += 10) {
      const b = this.line.yawAt(s + d);
      if (Math.abs(Math.atan2(Math.sin(b - a), Math.cos(b - a))) > 0.12) return false;
    }
    return true;
  }

  /** Agents and other riders near the bot's path, in course coordinates. */
  private gather(
    self: number,
    x: number,
    z: number,
    s: number,
    lateral: number,
    speed: number,
    snap: SimSnapshot,
    /** A rider not to treat as an obstacle. */
    ignore: number,
  ): void {
    this.obstacles.length = 0;
    const yaw = this.line.yawAt(s);
    const fx = -Math.sin(yaw);
    const fz = -Math.cos(yaw);
    // Far enough to see oncoming traffic in time too.
    const range = 10 + (speed + ONCOMING_SPEED) * HORIZON_SEC;
    const add = (
      ox: number,
      oz: number,
      oyaw: number,
      ospeed: number,
      halfWidth: number,
      halfLength: number,
      vehicle: boolean,
    ): void => {
      const dx = ox - x;
      const dz = oz - z;
      const ahead = dx * fx + dz * fz;
      if (ahead < -halfLength - 2 || ahead > range) return;
      // Right of travel is (cos θ, -sin θ) = (-fz, fx).
      const side = dx * -fz + dz * fx;
      const c = Math.cos(oyaw - yaw);
      const sn = Math.abs(Math.sin(oyaw - yaw));
      this.obstacles.push({
        gap: ahead - (Math.abs(c) * halfLength + sn * halfWidth) - BIKE_HALF_LENGTH,
        lateral: lateral + side,
        halfWidth: sn * halfLength + Math.abs(c) * halfWidth,
        speed: ospeed * c,
        oncoming: vehicle && c < -0.5,
        vehicle,
      });
    };
    const kinds = this.sim.agentKinds;
    const a = snap.agents;
    for (let k = 0; k < kinds.length; k++) {
      const b = k * AGENT_STRIDE;
      if (a[b + AGENT.ACTIVE]! < 0.5) continue;
      const kind = kinds[k]!;
      const half = KIND[kind].half;
      const vehicle = kind === 'car' || kind === 'truck' || kind === 'scooter';
      add(
        a[b + AGENT.POS]!,
        a[b + AGENT.POS + 2]!,
        a[b + AGENT.YAW]!,
        a[b + AGENT.SPEED]!,
        half[0],
        half[2],
        vehicle,
      );
    }
    const r = snap.riders;
    for (let j = 0; j < this.sim.riderCount; j++) {
      if (j === self || j === ignore) continue;
      const o = j * SNAPSHOT_STRIDE;
      if (r[o + SNAPSHOT.PRESENT]! < 0.5) continue;
      const down = r[o + SNAPSHOT.RIDER_STATE]! !== 0;
      add(
        r[o + SNAPSHOT.POS]!,
        r[o + SNAPSHOT.POS + 2]!,
        headingOf(r, o),
        // A fallen bike is lying still, whatever its last speed reads.
        down ? 0 : r[o + SNAPSHOT.SPEED]!,
        BIKE_HALF_WIDTH,
        BIKE_HALF_LENGTH,
        false,
      );
    }
  }

  /**
   * Choose where to ride. Each offset the bot could steer for is scored: how far it moves, how much
   * speed it would have to give up to stop short of whatever it can't get round in time, time in the
   * oncoming lane while traffic comes the other way, and a heavy penalty for meeting an oncoming
   * vehicle (braking can't avoid a head-on). Vehicles alongside rule out moving toward or across them.
   */
  private chooseOffset(
    bot: BotState,
    speed: number,
    s: number,
    /** Where the bike really is, metres right of the racing line (it lags the offset it steers for). */
    lateral: number,
    decel: number,
    /** Speed the course allows here. */
    course: number,
  ): { offset: number; blockedSpeed: number | null } {
    const [lo, hi] = this.offsetRange(s);
    const fromCentre = this.cur.fromCentre[this.edgeIndex(s)]!;
    const rate = lateralRate(speed);
    const oncoming = this.obstacles.some((ob) => ob.oncoming && ob.gap > 0);
    let best = bot.offset;
    let bestLimit = Infinity;
    let bestScore = Infinity;
    for (const rel of OFFSETS) {
      const offset = bot.lineOffset + rel;
      if (offset < lo || offset > hi) continue;
      let limit = Infinity;
      let headOn = false;
      let alongside = false;
      for (const ob of this.obstacles) {
        const band = ob.halfWidth + BIKE_HALF_WIDTH + (ob.vehicle ? VEHICLE_CLEARANCE : CLEARANCE);
        const touching = Math.abs(ob.lateral - lateral) < ob.halfWidth + BIKE_HALF_WIDTH;
        if (ob.gap < 0 && !touching) {
          // Alongside: braking doesn't help, but don't move toward or across it.
          const across = Math.sign(offset - ob.lateral) !== Math.sign(lateral - ob.lateral);
          if (across || Math.abs(offset - ob.lateral) < band) alongside = true;
          continue;
        }
        const closing = Math.max(speed, PLAN_SPEED) - ob.speed;
        if (closing <= 0.3) continue;
        const t = Math.max(0, ob.gap) / closing;
        if (t > HORIZON_SEC) continue;
        const move = Math.max(-rate * t, Math.min(rate * t, offset - lateral));
        if (Math.abs(ob.lateral - (lateral + move)) >= band) continue;
        if (ob.oncoming && ob.speed < -1) headOn = true;
        // Keep a following distance that grows with the blocker's speed.
        const room = Math.max(0, ob.gap - 2 - Math.max(0, ob.speed) * FOLLOW_HEADWAY_SEC);
        limit = Math.min(limit, Math.sqrt(Math.max(0, ob.speed) ** 2 + 2 * decel * room));
      }
      if (alongside) continue;
      let score = Math.abs(offset - bot.offset) * 0.6 + Math.abs(rel) * 0.4;
      score += 0.15 * Math.max(0, Math.min(course, speed + 5) - limit);
      // Left of the road centre is the oncoming lane.
      if (oncoming) score += 1.5 * Math.max(0, -(offset + fromCentre));
      if (headOn) score += 50;
      if (score < bestScore) {
        bestScore = score;
        best = offset;
        bestLimit = limit;
      }
    }
    if (bestLimit === Infinity) return { offset: best, blockedSpeed: null };
    // Boxed in: still edge toward the gap rather than waiting on traffic that waits for us.
    const creep = Math.abs(best - lateral) > 0.3 ? CREEP_SPEED : 0;
    return { offset: best, blockedSpeed: Math.max(bestLimit, creep) };
  }

  /**
   * An aggressive bot alongside another rider on a straight closes to swinging distance: just inside
   * its reach, never closer than a bike's width. Measured from where the bike really is.
   */
  private attackOffset(
    bot: BotState,
    self: number,
    reach: number,
    s: number,
    lateral: number,
    x: number,
    z: number,
    snap: SimSnapshot,
  ): number | null {
    if (bot.personality.aggression < 0.45 || !this.straightAhead(s, 40)) return null;
    const r = snap.riders;
    const yaw = this.line.yawAt(s);
    let best: number | null = null;
    let bestD = Infinity;
    for (let j = 0; j < this.sim.riderCount; j++) {
      if (j === self || r[j * SNAPSHOT_STRIDE + SNAPSHOT.RIDER_STATE]! !== 0) continue;
      const o = j * SNAPSHOT_STRIDE;
      if (r[o + SNAPSHOT.PRESENT]! < 0.5) continue;
      const dx = r[o + SNAPSHOT.POS]! - x;
      const dz = r[o + SNAPSHOT.POS + 2]! - z;
      const ahead = dx * -Math.sin(yaw) + dz * -Math.cos(yaw);
      const side = dx * Math.cos(yaw) - dz * Math.sin(yaw);
      if (Math.abs(ahead) > ATTACK_WINDOW || Math.abs(side) > 5 || Math.abs(side) < 0.6) continue;
      const d = Math.hypot(ahead, side);
      if (d < bestD) {
        bestD = d;
        const standoff = clamp(0.4 + reach * 0.7, ATTACK_MIN_GAP, reach + 0.3);
        best = lateral + side - Math.sign(side) * standoff;
      }
    }
    if (best === null) return null;
    const [lo, hi] = this.offsetRange(s);
    return clamp(best, lo, hi);
  }

  /**
   * Start, keep or end the bot's duel (see DUEL_RANGE). Deterministic: the draws come from the
   * bot's own generator.
   */
  private updateDuel(bot: BotState, s: number, snap: SimSnapshot): void {
    const r = snap.riders;
    const tick = snap.tick;
    const self = bot.riderId;
    const race = this.sim.race;
    const riding = (j: number): boolean => {
      const o = j * SNAPSHOT_STRIDE;
      return (
        r[o + SNAPSHOT.RIDER_STATE]! === 0 &&
        r[o + SNAPSHOT.PRESENT]! >= 0.5 &&
        race?.racer(j).finishTick == null
      );
    };
    /** Distance along the bot's line to rider j (positive ahead), or null when not on its way. */
    const along = (j: number): number | null => {
      const o = j * SNAPSHOT_STRIDE;
      const t = this.onLine(r[o + SNAPSHOT.POS]!, r[o + SNAPSHOT.POS + 1]!, r[o + SNAPSHOT.POS + 2]!);
      const [lo, hi] = this.offsetRange(t.s);
      if (t.lateral < lo - 2 || t.lateral > hi + 2) return null;
      return this.line.delta(s, t.s);
    };
    const rest = (): void => {
      bot.duel = null;
      bot.duelAfter = tick + Math.round(bot.rng.range(DUEL_REST_MIN_SEC, DUEL_REST_MAX_SEC) * SIM_HZ);
    };

    const duel = bot.duel;
    if (duel) {
      const o = duel.target * SNAPSHOT_STRIDE;
      const landed = r[o + SNAPSHOT.HEALTH]! < duel.health;
      const slow = Math.abs(r[o + SNAPSHOT.SPEED]!) < DUEL_MIN_TARGET_SPEED;
      const gap = riding(duel.target) ? along(duel.target) : null;
      if (landed || slow || gap === null || Math.abs(gap) > DUEL_BREAK || tick >= duel.until) rest();
      return;
    }
    if (tick < bot.duelAfter || (tick + self) % DUEL_CHECK_TICKS !== 0) return;
    const aggression = bot.personality.aggression;
    if (aggression < DUEL_MIN_AGGRESSION) return;
    let pick = -1;
    let best = Infinity;
    for (let j = 0; j < this.sim.racerCount; j++) {
      if (j === self || !riding(j)) continue;
      if (Math.abs(r[j * SNAPSHOT_STRIDE + SNAPSHOT.SPEED]!) < DUEL_MIN_TARGET_SPEED) continue;
      const gap = along(j);
      if (gap === null || Math.abs(gap) > DUEL_RANGE) continue;
      const score = Math.abs(gap) * (j === this.player ? DUEL_PLAYER_PULL : 1);
      if (score < best) {
        best = score;
        pick = j;
      }
    }
    if (pick < 0 || bot.rng.next() >= aggression * DUEL_CHANCE) return;
    bot.duel = {
      target: pick,
      until: tick + Math.round(bot.rng.range(DUEL_MIN_SEC, DUEL_MAX_SEC) * SIM_HZ),
      health: r[pick * SNAPSHOT_STRIDE + SNAPSHOT.HEALTH]!,
    };
  }

  /** Where a hunting cop rides: lined up just inside swinging reach on its side of the target. */
  private huntOffset(
    hunted: { ahead: number; lateral: number },
    lateral: number,
    reach: number,
    lo: number,
    hi: number,
  ): number | null {
    if (hunted.ahead > HUNT_LINE_UP || hunted.ahead < -6) return null;
    const side = Math.sign(lateral - hunted.lateral) || 1;
    const standoff = clamp(0.4 + reach * 0.7, ATTACK_MIN_GAP, reach + 0.3);
    const want = hunted.lateral + side * standoff;
    // No room on this side: go round to the other.
    if (want < lo || want > hi) return clamp(hunted.lateral - side * standoff, lo, hi);
    return want;
  }

  private wantsSwing(
    bot: BotState,
    self: number,
    reach: number,
    x: number,
    z: number,
    heading: number,
    snap: SimSnapshot,
    /** A cop (or a duelling racer) swings only at the rider it is after, and more eagerly. */
    only: number | null,
    /** Chance per tick of swinging at `only` once it is in reach. */
    eager = 0.25,
  ): boolean {
    const r = snap.riders;
    for (let j = 0; j < this.sim.riderCount; j++) {
      if (j === self || r[j * SNAPSHOT_STRIDE + SNAPSHOT.RIDER_STATE]! !== 0) continue;
      if (r[j * SNAPSHOT_STRIDE + SNAPSHOT.PRESENT]! < 0.5 || (only !== null && j !== only))
        continue;
      const o = j * SNAPSHOT_STRIDE;
      const dx = r[o + SNAPSHOT.POS]! - x;
      const dz = r[o + SNAPSHOT.POS + 2]! - z;
      const ahead = dx * -Math.sin(heading) + dz * -Math.cos(heading);
      const side = Math.abs(dx * Math.cos(heading) - dz * Math.sin(heading));
      // In the swing box: alongside and within reach (skill makes the read sharper).
      const slack = 0.4 * (1 - bot.personality.skill);
      if (Math.abs(ahead) < 1.2 - slack && side > 0.5 && side < 0.3 + reach + 0.2 - slack) {
        return bot.rng.next() < (only !== null ? eager : 0.03 + bot.personality.aggression * 0.12);
      }
    }
    return false;
  }
}

/** Heading of the rider at snapshot offset `o`, from its rotation (yaw of the -Z axis). */
function headingOf(r: ArrayLike<number>, o: number): number {
  const qx = r[o + SNAPSHOT.ROT]!;
  const qy = r[o + SNAPSHOT.ROT + 1]!;
  const qz = r[o + SNAPSHOT.ROT + 2]!;
  const qw = r[o + SNAPSHOT.ROT + 3]!;
  const fx = -2 * (qx * qz + qw * qy);
  const fz = -(1 - 2 * (qx * qx + qy * qy));
  return Math.atan2(-fx, -fz);
}

const clamp = (v: number, min: number, max: number): number => Math.min(max, Math.max(min, v));
