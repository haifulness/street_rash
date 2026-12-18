import { computeStats, SIM_HZ, type InputCommand } from '@street-rash/shared';
import { Path, type TrackMeta } from '@street-rash/track-format';
import {
  figureEightTrack,
  forkTrack,
  junctionTrack,
  ovalForkTrack,
  ovalTrack,
  squareTrack,
} from '@street-rash/track-format/testing';
import { afterEach, describe, expect, it } from 'vitest';
import {
  Bots,
  COUNTDOWN_SEC,
  FINISH_GRACE_SEC,
  RACE_PHASE,
  Race,
  Sim,
  type RaceEvent,
  type SimEvent,
} from '../src';
import type { RacerView, ResetRequest } from '../src/race/race';
import { input, ofType, pose } from './helpers';

/** Race events in the shape `ofType` reads. */
const raceEvents = (c: { events: RaceEvent[] }): SimEvent[] =>
  c.events.map((e) => ({ ...e, tick: 0 }));

const PULSE = computeStats('pulse-200');
const COUNTDOWN_TICKS = COUNTDOWN_SEC * SIM_HZ;

/** A point `d` metres along the square loop's centre line (which starts at the origin heading -Z). */
function along(d: number, lateral = 0): { x: number; z: number } {
  const s = ((d % 400) + 400) % 400;
  // Right of travel on each side: -Z → +X, -X → -Z, +Z → -X, +X → +Z.
  if (s < 100) return { x: lateral, z: -s };
  if (s < 200) return { x: -(s - 100), z: -100 - lateral };
  if (s < 300) return { x: -100 - lateral, z: -100 + (s - 200) };
  return { x: -100 + (s - 300), z: lateral };
}

/** Drive a bare `Race` with riders placed by distance along the loop (no physics). */
class Course {
  readonly race: Race;
  readonly events: RaceEvent[] = [];
  readonly resets: ResetRequest[] = [];
  private readonly views: RacerView[];

  constructor(riders: number, laps = 2) {
    const track = squareTrack();
    track.laps = laps;
    this.race = new Race(track, riders);
    this.views = Array.from({ length: riders }, () => ({
      x: 0,
      y: 0,
      z: 8,
      vx: 0,
      vz: 0,
      crashed: false,
    }));
  }

  /** Put rider `i` at distance `d` (negative: behind the start line), moving `speed` along the course. */
  place(i: number, d: number, speed = 10): void {
    const p = along(d);
    const q = along(d + 0.1);
    const v = this.views[i]!;
    v.x = p.x;
    v.z = p.z;
    v.vx = ((q.x - p.x) / 0.1) * speed;
    v.vz = ((q.z - p.z) / 0.1) * speed;
  }

  tick(): void {
    this.race.update(this.views, this.events, this.resets);
  }

  /** Run the countdown out with everyone on the grid. */
  start(): void {
    this.views.forEach((_, i) => this.place(i, -8, 0));
    while (!this.race.started) this.tick();
  }

  /** Move rider `i` from `from` to `to` metres in 1 m steps, one tick each. */
  ride(i: number, from: number, to: number): void {
    for (let d = from; d <= to; d += 1) {
      this.place(i, d);
      this.tick();
    }
  }
}

describe('race rules', () => {
  it('counts down before the start', () => {
    const c = new Course(1);
    expect(c.race.phase).toBe(RACE_PHASE.COUNTDOWN);
    expect(c.race.countdown).toBeCloseTo(COUNTDOWN_SEC);
    c.start();
    expect(c.race.phase).toBe(RACE_PHASE.RACING);
    expect(ofType(raceEvents(c), 'raceStart')).toHaveLength(1);
    expect(c.race.time).toBe(0);
  });

  it('counts laps only through every gate in order, and finishes after the last lap', () => {
    const c = new Course(1, 2);
    c.start();
    c.ride(0, -8, 2);
    expect(c.race.lap(0)).toBe(1);
    // Turn back before the second gate and cross the start line again: not a lap.
    c.ride(0, 2, 60);
    for (let d = 60; d >= -5; d--) {
      c.place(0, d, -10);
      c.tick();
    }
    c.ride(0, -5, 5);
    expect(ofType(raceEvents(c), 'lap')).toHaveLength(0);

    c.ride(0, 5, 402);
    expect(ofType(raceEvents(c), 'lap')).toEqual([expect.objectContaining({ riderId: 0, lap: 1 })]);
    expect(c.race.lap(0)).toBe(2);
    c.ride(0, 402, 802);
    expect(ofType(raceEvents(c), 'finish')).toEqual([
      expect.objectContaining({ riderId: 0, position: 1 }),
    ]);
    expect(c.race.phase).toBe(RACE_PHASE.OVER);
    const [result] = c.race.results();
    expect(result).toMatchObject({ riderId: 0, finished: true, laps: 2, cleanLaps: 2 });
    expect(result!.time).toBeGreaterThan(0);
    expect(result!.bestLap).toBeGreaterThan(0);
  });

  it('ranks riders the same as a brute-force count of distance covered', () => {
    const c = new Course(5, 3);
    c.start();
    // Riders cross the line and spread out to different distances, some a lap ahead.
    const targets = [530, 120, 410, 95, 260];
    targets.forEach((d, i) => c.ride(i, -8, d));
    const brute = targets
      .map((d, i) => ({ i, d }))
      .sort((a, b) => b.d - a.d)
      .map((r) => r.i);
    expect(c.race.order()).toEqual(brute);
    expect(c.race.positions()).toEqual([1, 4, 2, 5, 3]);
  });

  it('ranks finishers by finishing time ahead of riders still racing', () => {
    const c = new Course(3, 1);
    c.start();
    c.ride(1, -8, 402);
    c.ride(0, -8, 402);
    c.ride(2, -8, 300);
    expect(c.race.order()).toEqual([1, 0, 2]);
    expect(ofType(raceEvents(c), 'finish').map((e) => e.riderId)).toEqual([1, 0]);
  });

  it('calls the race a while after the first rider finishes', () => {
    const c = new Course(2, 1);
    c.start();
    c.ride(0, -8, 402);
    c.place(1, 50, 0);
    expect(c.race.phase).toBe(RACE_PHASE.RACING);
    for (let i = 0; i < (FINISH_GRACE_SEC - 1) * SIM_HZ; i++) c.tick();
    expect(c.race.phase).toBe(RACE_PHASE.RACING);
    for (let i = 0; i < 2 * SIM_HZ; i++) c.tick();
    expect(c.race.phase).toBe(RACE_PHASE.OVER);
    expect(c.race.results()[1]).toMatchObject({ riderId: 1, finished: false, time: null });
  });

  it('marks laps with a crash as not clean', () => {
    const c = new Course(1, 2);
    c.start();
    c.ride(0, -8, 100);
    c.race.crashed(0);
    c.ride(0, 100, 802);
    expect(c.race.results()[0]).toMatchObject({ crashes: 1, cleanLaps: 1 });
  });

  it('puts a rider who has gone nowhere for a while back on the course', () => {
    const c = new Course(1);
    c.start();
    c.ride(0, -8, 150);
    c.place(0, 150, 0);
    for (let i = 0; i < 6 * SIM_HZ + 1; i++) c.tick();
    expect(ofType(raceEvents(c), 'reset')).toEqual([
      expect.objectContaining({ riderId: 0, reason: 'stuck' }),
    ]);
    const r = c.resets[0]!;
    const expected = along(147);
    expect(r.x).toBeCloseTo(expected.x, 1);
    expect(r.z).toBeCloseTo(expected.z, 1);
    // Facing the course: on the second side that is -X, yaw +π/2.
    expect(r.yaw).toBeCloseTo(Math.PI / 2, 2);
  });

  it('leaves riders off their bike to crash recovery', () => {
    const c = new Course(1);
    c.start();
    c.ride(0, -8, 50);
    c.place(0, 50, 0);
    (c as unknown as { views: RacerView[] }).views[0]!.crashed = true;
    for (let i = 0; i < 8 * SIM_HZ; i++) c.tick();
    expect(ofType(raceEvents(c), 'reset')).toHaveLength(0);
  });

  it('flags a rider going the wrong way, then turns them round', () => {
    const c = new Course(1);
    c.start();
    c.ride(0, -8, 60);
    for (let k = 0; k < 2 * SIM_HZ; k++) {
      c.place(0, 60 - k * 0.15, -9);
      c.tick();
    }
    expect(c.race.wrongWay(0)).toBe(true);
    for (let k = 2 * SIM_HZ; k < 5 * SIM_HZ && ofType(raceEvents(c), 'reset').length === 0; k++) {
      c.place(0, 60 - k * 0.15, -9);
      c.tick();
    }
    expect(ofType(raceEvents(c), 'reset')).toEqual([
      expect.objectContaining({ reason: 'wrongWay' }),
    ]);
  });
});

/** A bare `Race` on any track, with riders moved along a path in 3D (no physics). */
class NetCourse {
  readonly race: Race;
  readonly events: RaceEvent[] = [];
  readonly resets: ResetRequest[] = [];
  readonly views: RacerView[];

  constructor(track: TrackMeta, riders: number) {
    this.race = new Race(track, riders);
    const g = track.spawns[0]!;
    this.views = Array.from({ length: riders }, () => ({
      x: g.position[0],
      y: g.position[1],
      z: g.position[2],
      vx: 0,
      vz: 0,
      crashed: false,
    }));
    while (!this.race.started) this.race.update(this.views, this.events, this.resets);
  }

  /** Put rider `i` at `s` along `path`, moving forward along it at `speed`, `lateral` m to the right. */
  place(i: number, path: Path, s: number, speed = 10, lateral = 0): void {
    const p = path.pointAt(s);
    const yaw = path.yawAt(s);
    const v = this.views[i]!;
    v.x = p.x + Math.cos(yaw) * lateral;
    v.y = p.y + 0.5;
    v.z = p.z - Math.sin(yaw) * lateral;
    v.vx = -Math.sin(yaw) * speed;
    v.vz = -Math.cos(yaw) * speed;
  }

  tick(): void {
    this.race.update(this.views, this.events, this.resets);
  }

  /** `place`, then one tick. */
  step(i: number, path: Path, s: number, speed = 10, lateral = 0): void {
    this.place(i, path, s, speed, lateral);
    this.tick();
  }
}

describe('races on a street network', () => {
  it('ranks a rider down a branch against one on the route by the stretch each has covered', () => {
    const c = new NetCourse(forkTrack(), 2);
    const route = c.race.network.main;
    const alley = c.race.network.path('alley').path;
    // Both from the start to the fork, then A along the route and B through the alley, B always a
    // few metres further through its way than A through the route's 60 m.
    for (let s = 0; s < 20; s += 1) {
      c.place(0, route, s);
      c.place(1, route, s + 0.5);
      c.tick();
    }
    for (let f = 0.02; f < 0.98; f += 0.02) {
      c.place(0, route, 20 + 60 * f);
      c.place(1, alley, Math.min(alley.length, alley.length * (f + 0.05)));
      c.tick();
      expect(c.race.order()).toEqual([1, 0]);
    }
  });

  it('counts laps through a branch the same as round the route', () => {
    const track = forkTrack();
    track.laps = 2;
    const c = new NetCourse(track, 1);
    const route = c.race.network.main;
    const alley = c.race.network.path('alley').path;
    for (let lap = 0; lap < 2; lap++) {
      for (let s = 0; s <= 19; s += 1) c.step(0, route, s);
      for (let s = 0; s <= alley.length; s += 1) c.step(0, alley, s);
      for (let s = 81; s <= 401; s += 1) c.step(0, route, s);
    }
    expect(ofType(raceEvents(c), 'lap')).toHaveLength(2);
    expect(ofType(raceEvents(c), 'finish')).toHaveLength(1);
  });

  it('counts exactly the laps ridden on a figure-8 that crosses over itself', () => {
    const track = figureEightTrack();
    track.laps = 3;
    const c = new NetCourse(track, 1);
    const route = c.race.network.main;
    let last = -Infinity;
    for (let s = 0; s <= 3 * route.length + 1; s += 1) {
      c.place(0, route, s);
      c.tick();
      if (s > 2 && s < 3 * route.length - 2) {
        // Progress rises steadily, under the bridge and over it.
        expect(c.race.progress(0) - last).toBeGreaterThan(0.5);
        expect(c.race.progress(0) - last).toBeLessThan(1.5);
      }
      last = c.race.progress(0);
    }
    expect(ofType(raceEvents(c), 'lap')).toHaveLength(3);
  });

  it('puts a rider stuck in a branch back on that branch', () => {
    const c = new NetCourse(forkTrack(), 1);
    const route = c.race.network.main;
    const alley = c.race.network.path('alley').path;
    for (let s = 0; s <= 19; s += 1) c.step(0, route, s);
    for (let s = 0; s <= 30; s += 1) c.step(0, alley, s);
    c.place(0, alley, 30, 0);
    for (let k = 0; k < 6 * SIM_HZ + 1; k++) c.tick();
    expect(ofType(raceEvents(c), 'reset')).toEqual([expect.objectContaining({ reason: 'stuck' })]);
    const r = c.resets[0]!;
    const want = alley.pointAt(27);
    expect(Math.hypot(r.x - want.x, r.z - want.z)).toBeLessThan(1.5);
    expect(r.yaw).toBeCloseTo(alley.yawAt(27), 2);
  });

  it('never calls riding down a side street the wrong way, and puts a rider left there back on the route', () => {
    const c = new NetCourse(junctionTrack(), 1);
    const route = c.race.network.main;
    const side = c.race.network.path('side').path;
    for (let s = 0; s <= 50; s += 1) c.step(0, route, s);
    // Down the side street and back out toward the route, slowly.
    for (let k = 0; k < 3 * SIM_HZ; k++) c.step(0, side, 2 + k * 0.2, 12);
    for (let k = 0; k < 3 * SIM_HZ; k++) c.step(0, side, 38 - k * 0.2, -12);
    expect(c.race.wrongWay(0)).toBe(false);
    expect(ofType(raceEvents(c), 'reset')).toEqual([expect.objectContaining({ reason: 'stuck' })]);
    const r = c.resets[0]!;
    expect(Math.abs(r.x)).toBeLessThan(2.5);
    expect(r.z).toBeCloseTo(-47, 0);
  });
});

const sims: Sim[] = [];
afterEach(() => sims.splice(0).forEach((s) => s.dispose()));

async function race(seed: number, riders: number, laps: number, agents = false, make = ovalTrack) {
  const track = make();
  track.laps = laps;
  if (agents) Object.assign(track.agents, { cars: 3, scooters: 3, pedestrians: 6, dogs: 0 });
  const sim = await Sim.create({
    seed,
    bikes: Array.from({ length: riders }, () => PULSE),
    track,
    weapons: Array.from({ length: riders }, (_, i) => (['hand', 'bottle', 'bat'] as const)[i % 3]!),
  });
  sims.push(sim);
  const bots = new Bots(sim, track, { riders: [...Array(riders).keys()], player: 0, seed });
  return { sim, bots };
}

function runRace(sim: Sim, bots: Bots, maxSec: number): SimEvent[] {
  const inputs: InputCommand[] = [];
  const events: SimEvent[] = [];
  for (let t = 0; t < maxSec * SIM_HZ && sim.race!.phase !== RACE_PHASE.OVER; t++) {
    bots.drive(inputs);
    sim.step(inputs);
    events.push(...sim.drainEvents());
  }
  return events;
}

describe('races in the sim', () => {
  it('holds everyone on the grid until the countdown ends', async () => {
    const { sim } = await race(1, 2, 1);
    const start = pose(sim, 0).z;
    for (let i = 0; i < COUNTDOWN_TICKS - 1; i++) sim.step([input({ throttle: 1, nitro: true })]);
    expect(Math.abs(pose(sim, 0).z - start)).toBeLessThan(0.05);
    expect(sim.riderStatus(0).nitro.phase).toBe('ready');
    for (let i = 0; i < SIM_HZ; i++) sim.step([input({ throttle: 1 })]);
    expect(pose(sim, 0).z).toBeLessThan(start - 1);
    expect(sim.riderStatus(0).race).toMatchObject({
      lap: 1,
      laps: 1,
      position: expect.any(Number),
    });
  });

  it('runs a full race of eight bots to the finish, every seed', async () => {
    for (const seed of [1, 2, 3, 4, 5]) {
      const { sim, bots } = await race(seed, 8, 2);
      const events = runRace(sim, bots, 240);
      expect(sim.race!.phase, `seed ${seed}`).toBe(RACE_PHASE.OVER);
      const results = sim.race!.results();
      expect(
        results.every((r) => r.finished),
        `seed ${seed}`,
      ).toBe(true);
      expect(ofType(events, 'finish')).toHaveLength(8);
      // Nobody waits out the stuck timer often: riders keep moving.
      expect(ofType(events, 'reset').length, `seed ${seed}`).toBeLessThanOrEqual(4);
      sim.dispose();
      sims.length = 0;
    }
  }, 120_000);

  it('races eight bots round a track with a fork, every seed, using both ways, and they fight', async () => {
    const ways = new Set<string>();
    let hits = 0;
    for (const seed of [1, 2, 3, 4, 5]) {
      const { sim, bots } = await race(seed, 8, 2, false, ovalForkTrack);
      const inputs: InputCommand[] = [];
      const events: SimEvent[] = [];
      for (let t = 0; t < 240 * SIM_HZ && sim.race!.phase !== RACE_PHASE.OVER; t++) {
        bots.drive(inputs);
        sim.step(inputs);
        events.push(...sim.drainEvents());
        for (let i = 0; i < 8; i++) {
          const at = sim.race!.racer(i).pos;
          if (at && !sim.riderStatus(i).crashed) ways.add(at.path);
        }
      }
      expect(
        sim.race!.results().every((r) => r.finished),
        `seed ${seed}`,
      ).toBe(true);
      expect(ofType(events, 'reset').length, `seed ${seed}`).toBeLessThanOrEqual(4);
      hits += ofType(events, 'hit').length;
      sim.dispose();
      sims.length = 0;
    }
    expect([...ways].sort()).toEqual(['alley', 'route']);
    // Racers duel: about 20 blows a two-lap race (about 10 without duels).
    expect(hits).toBeGreaterThanOrEqual(75);
  }, 180_000);

  it('gets round with traffic and pedestrians about', async () => {
    const { sim, bots } = await race(7, 4, 1, true);
    runRace(sim, bots, 180);
    expect(sim.race!.results().every((r) => r.finished)).toBe(true);
  }, 60_000);

  it('replays the same race from the same seed', async () => {
    const a = await race(9, 4, 1);
    const b = await race(9, 4, 1);
    runRace(a.sim, a.bots, 120);
    runRace(b.sim, b.bots, 120);
    expect(a.sim.race!.results()).toEqual(b.sim.race!.results());
    expect(a.sim.snapshot().riders).toEqual(b.sim.snapshot().riders);
  }, 60_000);

  it('replays the same race on a track with a fork from the same seed', async () => {
    const a = await race(11, 6, 1, false, ovalForkTrack);
    const b = await race(11, 6, 1, false, ovalForkTrack);
    runRace(a.sim, a.bots, 120);
    runRace(b.sim, b.bots, 120);
    expect(a.sim.race!.results()).toEqual(b.sim.race!.results());
    expect(a.sim.snapshot().riders).toEqual(b.sim.snapshot().riders);
  }, 60_000);

  it('bots swing at riders alongside', async () => {
    const { sim, bots } = await race(4, 8, 2);
    const events = runRace(sim, bots, 240);
    expect(ofType(events, 'swing').length).toBeGreaterThan(0);
    expect(ofType(events, 'hit').length).toBeGreaterThan(0);
  }, 60_000);

  it('credits knockdowns to the rider who landed the hit', async () => {
    const { sim, bots } = await race(4, 8, 2);
    const events = runRace(sim, bots, 240);
    const knocks = ofType(events, 'crash').filter((e) => e.cause === 'hit');
    const credited = sim.race!.results().reduce((n, r) => n + r.knockdowns, 0);
    expect(credited).toBe(knocks.length);
  }, 60_000);
});
