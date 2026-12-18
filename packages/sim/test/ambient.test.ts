import { computeStats, type InputCommand } from '@street-rash/shared';
import type { TrackMeta, Vec3 } from '@street-rash/track-format';
import { squareTrack } from '@street-rash/track-format/testing';
import { afterEach, describe, expect, it } from 'vitest';
import {
  ACTIVE_RADIUS,
  AGENT,
  AGENT_KIND_SPECS,
  AGENT_STATE,
  AGENT_STRIDE,
  Sim,
  type SimEvent,
} from '../src';
import { input, ofType, pose } from './helpers';

const PULSE = computeStats('pulse-200');
const NONE = { cars: 0, scooters: 0, trucks: 0, pedestrians: 0, joggers: 0, dogs: 0, cows: 0 };

/** Flat ground tiled in 100 m triangles over [-x0, x1] × [z0, z1]. */
function ground(x0: number, x1: number, z0: number, z1: number) {
  const vertices: number[] = [];
  const indices: number[] = [];
  const nx = Math.round((x1 - x0) / 100);
  const nz = Math.round((z1 - z0) / 100);
  for (let j = 0; j <= nz; j++)
    for (let i = 0; i <= nx; i++) vertices.push(x0 + i * 100, 0, z0 + j * 100);
  for (let j = 0; j < nz; j++)
    for (let i = 0; i < nx; i++) {
      const a = j * (nx + 1) + i;
      indices.push(a, a + nx + 1, a + 1, a + 1, a + nx + 1, a + nx + 2);
    }
  return { name: 'ground_col', surface: 'asphalt' as const, vertices, indices };
}

/** A long thin loop: down -Z for 1.2 km on x = 0, back up on x = -8. Riders start near the origin. */
function longTrack(agents: Partial<TrackMeta['agents']>): TrackMeta {
  const t = squareTrack();
  const out: Vec3[] = [
    [0, 0, 0],
    [0, 0, -1200],
    [-8, 0, -1200],
    [-8, 0, 0],
  ];
  t.centerline = out;
  t.racingLine = out;
  t.lanes = [
    { id: 'lane_01', direction: 1, points: out, speedLimit: 9, closed: true, next: [] },
    {
      id: 'lane_02',
      direction: -1,
      points: out.map(([x, y, z]): Vec3 => [x + 4, y, z]).reverse(),
      speedLimit: 9,
      closed: true,
      next: [],
    },
  ];
  t.sidewalks = [
    { id: 'sidewalk_01', points: out.map(([x, y, z]): Vec3 => [x + 7, y, z]), closed: true },
  ];
  t.collision.trimeshes = [ground(-300, 300, -1500, 300)];
  t.agents = { ...NONE, ...agents };
  return t;
}

const sims: Sim[] = [];
afterEach(() => sims.splice(0).forEach((s) => s.dispose()));

async function make(track: TrackMeta, riders = 1, seed = 5) {
  const sim = await Sim.create({
    seed,
    bikes: Array.from({ length: riders }, () => PULSE),
    track,
    race: false,
  });
  sims.push(sim);
  return sim;
}

function agents(sim: Sim) {
  const a = sim.snapshot().agents;
  return sim.agentKinds.map((kind, i) => {
    const o = i * AGENT_STRIDE;
    return {
      kind,
      x: a[o + AGENT.POS]!,
      y: a[o + AGENT.POS + 1]!,
      z: a[o + AGENT.POS + 2]!,
      yaw: a[o + AGENT.YAW]!,
      speed: a[o + AGENT.SPEED]!,
      state: a[o + AGENT.STATE]!,
      active: a[o + AGENT.ACTIVE]! === 1,
      knocked: a[o + AGENT.KNOCKED]!,
    };
  });
}

function steps(sim: Sim, seconds: number, cmd: InputCommand[] = [], each?: () => void): SimEvent[] {
  const events: SimEvent[] = [];
  for (let i = 0; i < Math.round(seconds * 60); i++) {
    sim.step(cmd);
    events.push(...sim.drainEvents());
    each?.();
  }
  return events;
}

describe('ambient agents', () => {
  it('fills the pools from the track counts', async () => {
    const sim = await make(
      longTrack({ cars: 6, scooters: 8, trucks: 2, pedestrians: 10, joggers: 3 }),
    );
    const count = (k: string) => sim.agentKinds.filter((x) => x === k).length;
    expect([
      count('car'),
      count('scooter'),
      count('truck'),
      count('pedestrian'),
      count('jogger'),
    ]).toEqual([6, 8, 2, 10, 3]);
  });

  it('never spawns inside the starting grid', async () => {
    const track = longTrack({ cars: 30, scooters: 40, trucks: 6, pedestrians: 60, joggers: 10 });
    const sim = await make(track);
    for (const a of agents(sim)) {
      for (const g of track.spawns) {
        const d = Math.hypot(a.x - g.position[0], a.z - g.position[2]);
        const extent = AGENT_KIND_SPECS[a.kind].half[2] + 1;
        expect(d, `${a.kind} at ${a.x.toFixed(1)},${a.z.toFixed(1)}`).toBeGreaterThan(extent);
      }
    }
  });

  it('only simulates agents within the activation radius of a rider', async () => {
    const sim = await make(longTrack({ cars: 10, pedestrians: 20 }));
    steps(sim, 2);
    const list = agents(sim);
    const p = pose(sim);
    expect(list.some((a) => a.active)).toBe(true);
    expect(list.some((a) => !a.active)).toBe(true);
    for (const a of list) {
      const d = Math.hypot(a.x - p.x, a.z - p.z);
      if (Math.abs(d - ACTIVE_RADIUS) > 25)
        expect(a.active, `agent at ${d.toFixed(0)} m`).toBe(d < ACTIVE_RADIUS);
    }
    // Frozen agents stay put.
    const frozen = list.filter((a) => !a.active);
    steps(sim, 1);
    const later = agents(sim);
    frozen.forEach((a) => {
      const b = later.find((x) => x.x === a.x && x.z === a.z);
      expect(b).toBeDefined();
    });
  });

  it('traffic keeps a gap to the vehicle ahead', async () => {
    const sim = await make(longTrack({ cars: 6, scooters: 6, trucks: 2 }));
    let minGap = Infinity;
    steps(sim, 20, [], () => {
      const list = agents(sim).filter((a) => a.active);
      for (const a of list)
        for (const b of list) {
          if (a === b || Math.abs(a.x - b.x) > 1.5) continue;
          const half = AGENT_KIND_SPECS[a.kind].half[2] + AGENT_KIND_SPECS[b.kind].half[2];
          minGap = Math.min(minGap, Math.abs(a.z - b.z) - half);
        }
    });
    expect(minGap).toBeGreaterThan(0.5);
  });

  it('traffic stops behind a rider standing in its lane', async () => {
    // One car on lane 1 behind... place the rider ahead of the car on the lane by spawning it there.
    const track = longTrack({ cars: 1 });
    track.spawns = track.spawns.map((s, i) => ({ ...s, position: [0, 0, -400 - i * 4] as Vec3 }));
    const sim = await make(track);
    let closest = Infinity;
    steps(sim, 90, [], () => {
      const car = agents(sim)[0]!;
      const p = pose(sim);
      if (car.active && car.z > p.z && Math.abs(car.x - p.x) < 2)
        closest = Math.min(closest, car.z - p.z);
    });
    expect(closest).toBeLessThan(30);
    expect(closest - AGENT_KIND_SPECS.car.half[2]).toBeGreaterThan(1);
    expect(agents(sim)[0]!.speed).toBeLessThan(0.5);
  });

  it('rides through a pedestrian, who is knocked over', async () => {
    const track = longTrack({ pedestrians: 1 });
    // A short sidewalk right across the pole rider's line (x = -1.5), 25 m ahead.
    track.sidewalks = [
      {
        id: 'sidewalk_01',
        points: [
          [-2.2, 0, -25],
          [-0.8, 0, -25],
        ],
        closed: false,
      },
    ];
    const sim = await make(track);
    let knocked = false;
    let progress = 0;
    let upAgain = false;
    const events = steps(sim, 6, [input({ throttle: 1 })], () => {
      const p = agents(sim)[0]!;
      knocked ||= p.state === AGENT_STATE.KNOCKED;
      if (p.state === AGENT_STATE.KNOCKED) progress = Math.max(progress, p.knocked);
      else upAgain ||= knocked;
    });
    const hits = ofType(events, 'agentHit');
    expect(hits.length).toBeGreaterThan(0);
    expect(hits[0]!.kind).toBe('pedestrian');
    expect(knocked).toBe(true);
    expect(ofType(events, 'crash')).toHaveLength(0);
    expect(sim.riderStatus(0).forwardSpeed).toBeGreaterThan(10);
    // They get back up: the knock runs through to the end, then they are on their way again.
    expect(progress).toBeGreaterThan(0.95);
    expect(upAgain).toBe(true);
  });

  it('a cow stops a slow bike and throws a fast rider', async () => {
    const track = longTrack({ cows: 1 });
    // A tiny zone right on the pole rider's line (x = -1.5).
    track.cowZones = [
      { id: 'cowzone_01', center: [-1.5, 0, -120], halfExtents: [0.2, 0.2], yaw: 0 },
    ];
    const slow = await make(track);
    const slowEvents: SimEvent[] = [];
    for (let i = 0; i < 60 * 60 && ofType(slowEvents, 'agentHit').length === 0; i++) {
      // Creep along at about 4 m/s.
      const v = slow.riderStatus(0).forwardSpeed;
      slow.step([input({ throttle: v < 4 ? 1 : 0 })]);
      slowEvents.push(...slow.drainEvents());
    }
    slowEvents.push(...steps(slow, 1));
    expect(ofType(slowEvents, 'agentHit')[0]?.kind).toBe('cow');
    expect(ofType(slowEvents, 'crash')).toHaveLength(0);
    expect(Math.abs(slow.riderStatus(0).forwardSpeed)).toBeLessThan(1);

    const fast = await make(track);
    const fastEvents = steps(fast, 15, [input({ throttle: 1 })]);
    // At speed the physics step stops the bike so hard that it counts as an impact first.
    expect(['agent', 'impact']).toContain(ofType(fastEvents, 'crash')[0]?.cause);
  });

  it('rides through a street table and knocks it over', async () => {
    const track = longTrack({});
    track.collision.boxes = [
      {
        name: 'prop_0001_colbox',
        halfExtents: [0.32, 0.22, 0.32],
        position: [-1.5, 0.22, -40],
        yaw: 0,
        knockable: true,
      },
    ];
    const sim = await make(track);
    let highest = 0;
    const events = steps(sim, 6, [input({ throttle: 1 })], () => {
      highest = Math.max(highest, pose(sim).y);
    });
    // The bike hops as it rides over the table.
    expect(highest).toBeGreaterThan(pose(sim).y + 0.15);
    expect(ofType(events, 'propKnocked')).toEqual([
      expect.objectContaining({ riderId: 0, prop: 0, x: -1.5, z: -40 }),
    ]);
    expect(ofType(events, 'crash')).toHaveLength(0);
    expect(sim.riderStatus(0).forwardSpeed).toBeGreaterThan(10);
  });

  it('pedestrians startled by a rider step aside or freeze', async () => {
    const track = longTrack({ pedestrians: 1 });
    track.sidewalks = [
      {
        id: 'sidewalk_01',
        points: [
          [0, 0, -30],
          [0, 0, -45],
        ],
        closed: false,
      },
    ];
    const sim = await make(track);
    let flinched = false;
    steps(sim, 6, [input({ throttle: 1 })], () => {
      if (agents(sim)[0]!.state === AGENT_STATE.FLINCH) flinched = true;
    });
    expect(flinched).toBe(true);
  });

  it('never takes weapon hits', async () => {
    const track = longTrack({ pedestrians: 3 });
    // A sidewalk just right of the pole rider's line (x = -1.5), where a swing to the right reaches.
    track.sidewalks = [
      {
        id: 'sidewalk_01',
        points: [
          [-0.4, 0, -20],
          [-0.4, 0, -60],
        ],
        closed: false,
      },
    ];
    const sim = await Sim.create({ seed: 5, bikes: [PULSE], track, race: false, weapons: ['bat'] });
    sims.push(sim);
    const events = steps(sim, 8, [], () => {});
    for (let i = 0; i < 60 * 10; i++) {
      // Roll slowly along the sidewalk, tapping Space twice a second.
      sim.step([input({ throttle: 0.25, swing: i % 30 === 0 })]);
      events.push(...sim.drainEvents());
    }
    expect(ofType(events, 'swing').length).toBeGreaterThan(5);
    expect(ofType(events, 'hit')).toHaveLength(0);
  });

  it('cows stay in their zone', async () => {
    const track = longTrack({ cows: 4 });
    track.cowZones = [{ id: 'cowzone_01', center: [20, 0, -30], halfExtents: [10, 20], yaw: 0 }];
    const sim = await make(track);
    steps(sim, 30, [], () => {
      for (const c of agents(sim)) {
        expect(Math.abs(c.x - 20)).toBeLessThan(10.5);
        expect(Math.abs(c.z + 30)).toBeLessThan(20.5);
      }
    });
  });

  it('a share of the pedestrians stroll round inside the plazas', async () => {
    const track = longTrack({ pedestrians: 8 });
    // A diamond-shaped plaza beside the start: corners 15 m from (30, -30).
    track.plazas = [
      {
        id: 'plaza_01',
        points: [
          [30, 0, -45],
          [45, 0, -30],
          [30, 0, -15],
          [15, 0, -30],
        ],
      },
    ];
    const sim = await make(track);
    const inPlaza = (p: { x: number; z: number }) => Math.abs(p.x - 30) + Math.abs(p.z + 30) <= 15.01;
    expect(agents(sim).filter(inPlaza)).toHaveLength(2);
    let moved = 0;
    const start = agents(sim).filter(inPlaza);
    steps(sim, 30, [], () => {
      const now = agents(sim).filter((a) => Math.abs(a.x - 30) < 20 && Math.abs(a.z + 30) < 20);
      expect(now).toHaveLength(2);
      for (const a of now) expect(inPlaza(a)).toBe(true);
    });
    for (const [i, a] of agents(sim).filter(inPlaza).entries())
      if (Math.hypot(a.x - start[i]!.x, a.z - start[i]!.z) > 1) moved++;
    expect(moved).toBeGreaterThan(0);
  });

  it('dogs chase a passing rider, then give up and go home', async () => {
    const track = longTrack({ dogs: 1 });
    track.dogSpots = [{ position: [6, 0, -60], yaw: 0 }];
    const sim = await make(track);
    let chased = false;
    steps(sim, 8, [input({ throttle: 1 })], () => {
      if (agents(sim)[0]!.state === AGENT_STATE.RUN) chased = true;
    });
    expect(chased).toBe(true);
    steps(sim, 20);
    const dog = agents(sim)[0]!;
    expect(Math.hypot(dog.x - 6, dog.z + 60)).toBeLessThan(4);
  });

  it('replays identically from the same seed', async () => {
    const track = longTrack({
      cars: 8,
      scooters: 8,
      pedestrians: 12,
      joggers: 3,
      dogs: 1,
      cows: 2,
    });
    track.dogSpots = [{ position: [6, 0, -60], yaw: 0 }];
    track.cowZones = [{ id: 'cowzone_01', center: [0, 0, -120], halfExtents: [8, 20], yaw: 0.3 }];
    const run = async () => {
      const sim = await make(track, 2, 11);
      steps(sim, 10, [input({ throttle: 1 }), input({ throttle: 0.7, steer: 0.1 })]);
      return Array.from(sim.snapshot().agents);
    };
    expect(await run()).toEqual(await run());
  });
});
