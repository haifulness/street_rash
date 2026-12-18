import { computeStats, SIM_HZ } from '@street-rash/shared';
import type { TrackMeta, Vec3 } from '@street-rash/track-format';
import { junctionTrack } from '@street-rash/track-format/testing';
import { afterEach, describe, expect, it } from 'vitest';
import { AGENT, AGENT_KIND_SPECS, AGENT_STRIDE, SIGNAL, Signals, Sim } from '../src';

const PULSE = computeStats('pulse-200');
const CYCLE = { green: 6, amber: 2, allRed: 1, offset: 0 };

describe('traffic lights', () => {
  const signals = new Signals([
    { id: 'lit', position: [0, 0, 0], paths: ['route', 'side'], signal: CYCLE },
    { id: 'plain', position: [0, 0, 0], paths: ['route', 'side'] },
  ]);

  it('never shows green both ways, and runs green, amber, red on each', () => {
    const seen: string[] = [];
    for (let tick = 0; tick < 36 * SIM_HZ; tick++) {
      const a = signals.state(0, 0, tick);
      const b = signals.state(0, 1, tick);
      expect(a === SIGNAL.RED || b === SIGNAL.RED).toBe(true);
      const key = `${a}${b}`;
      if (seen.at(-1) !== key) seen.push(key);
    }
    // Group 0 green, amber, all red; group 1 green, amber, all red; and round again.
    const [G, A, R] = [SIGNAL.GREEN, SIGNAL.AMBER, SIGNAL.RED];
    expect(seen.slice(0, 7)).toEqual([
      `${G}${R}`,
      `${A}${R}`,
      `${R}${R}`,
      `${R}${G}`,
      `${R}${A}`,
      `${R}${R}`,
      `${G}${R}`,
    ]);
  });

  it('counts down to each change of colour', () => {
    // Group 0 at the start: 6 s of green left; 1 s later 5 s; in amber, the amber's rest.
    expect(signals.remaining(0, 0, 0)).toBeCloseTo(6);
    expect(signals.remaining(0, 0, SIM_HZ)).toBeCloseTo(5);
    expect(signals.remaining(0, 0, 7 * SIM_HZ)).toBeCloseTo(1);
    // Red runs through its all-red gap and group 1's whole phase: 9 + 9 s from the end of amber.
    expect(signals.remaining(0, 0, 8 * SIM_HZ)).toBeCloseTo(10);
    expect(signals.state(0, 0, 8 * SIM_HZ + 10 * SIM_HZ - 1)).toBe(SIGNAL.RED);
    expect(signals.state(0, 0, 18 * SIM_HZ)).toBe(SIGNAL.GREEN);
    expect(signals.remaining(1, 0, 0)).toBe(Infinity);
  });

  it('keeps green for the time given', () => {
    let green = 0;
    for (let tick = 0; tick < 36 * SIM_HZ; tick++)
      if (signals.state(0, 0, tick) === SIGNAL.GREEN) green++;
    expect(green / SIM_HZ).toBeCloseTo(2 * CYCLE.green, 1);
  });

  it('is always green at a junction without lights', () => {
    for (let tick = 0; tick < 18 * SIM_HZ; tick += 7) {
      expect(signals.state(1, 0, tick)).toBe(SIGNAL.GREEN);
      expect(signals.state(1, 1, tick)).toBe(SIGNAL.GREEN);
    }
  });
});

/**
 * The square track's first leg (the route, heading -Z on x = 0) crossed by a side street 50 m in,
 * with lights. Cars go round the route, and come down the side street (heading -X on z = -52) and
 * turn onto the route. The rider waits off the road nearby, so the traffic is awake.
 */
function signalTrack(): TrackMeta {
  const t = junctionTrack();
  t.junctions[0]!.signal = CYCLE;
  t.lanes = [
    { ...t.lanes[0]!, speedLimit: 8 },
    {
      id: 'side_in',
      direction: 1,
      points: [
        [90, 0, -52],
        [5, 0, -52],
      ],
      speedLimit: 8,
      closed: false,
      next: ['lane_01'],
    },
  ];
  t.spawns = t.spawns.map((s, k) => ({ position: [40 + k * 3, 0, -20] as Vec3, yaw: 0 }));
  t.agents = { ...t.agents, cars: 6 };
  return t;
}

const sims: Sim[] = [];
afterEach(() => sims.splice(0).forEach((s) => s.dispose()));

describe('traffic at a junction with lights', () => {
  it('stops at the line on red, goes on green, and turns from the side street onto the route', async () => {
    const sim = await Sim.create({ seed: 4, bikes: [PULSE], track: signalTrack(), race: false });
    sims.push(sim);
    const half = AGENT_KIND_SPECS.car.half[2];
    // Stop lines 1.5 m short of the road crossed: on the route, 3 m (the side street's half width)
    // + 1.5 m before the junction centre; on the side street, 1.5 m before the route's 4 m kerb.
    const routeLine = -50 + 3 + 1.5;
    const sideLine = 4 + 1.5;
    const n = sim.agentKinds.length;
    let prev = sim.snapshot();
    const onSide = (a: Float32Array, i: number) =>
      Math.abs(a[i * AGENT_STRIDE + AGENT.POS + 2]! + 52) < 1.5 &&
      a[i * AGENT_STRIDE + AGENT.POS]! > 3;
    const startedOnSide = [...Array(n).keys()].filter((i) => onSide(prev.agents, i));
    let violations = 0;
    let stoppedAtRed = 0;
    let movedOnGreen = 0;
    for (let t = 0; t < 40 * SIM_HZ; t++) {
      sim.step([]);
      const snap = sim.snapshot();
      const [routeLight, sideLight] = [snap.signals[0]!, snap.signals[1]!];
      for (let i = 0; i < n; i++) {
        const o = i * AGENT_STRIDE;
        const [x0, z0] = [prev.agents[o + AGENT.POS]!, prev.agents[o + AGENT.POS + 2]!];
        const [x1, z1] = [snap.agents[o + AGENT.POS]!, snap.agents[o + AGENT.POS + 2]!];
        const speed = snap.agents[o + AGENT.SPEED]!;
        // Down the side street, the nose (heading -X) crossing x = sideLine, or waiting at most a
        // following gap short of it.
        if (Math.abs(z1 + 52) < 1.5) {
          const crossed = x0 - half >= sideLine && x1 - half < sideLine;
          if (crossed && sideLight === SIGNAL.RED) violations++;
          if (
            sideLight === SIGNAL.RED &&
            speed < 0.1 &&
            x1 - half > sideLine - 0.1 &&
            x1 - half < sideLine + 3
          )
            stoppedAtRed++;
        }
        // Along the route (heading -Z near x = 0), the nose crossing z = routeLine.
        if (Math.abs(x1) < 3) {
          const crossed = z0 - half >= routeLine && z1 - half < routeLine;
          if (crossed && routeLight === SIGNAL.RED) violations++;
          if (crossed && routeLight === SIGNAL.GREEN) movedOnGreen++;
        }
      }
      prev = snap;
    }
    expect(violations).toBe(0);
    expect(stoppedAtRed).toBeGreaterThan(0);
    expect(movedOnGreen).toBeGreaterThan(0);
    // The side street's cars have all turned onto the route by now: none left on it.
    expect(startedOnSide.length).toBeGreaterThan(0);
    expect([...Array(n).keys()].filter((i) => onSide(prev.agents, i))).toEqual([]);
  }, 60_000);
});

describe('joining traffic', () => {
  it('gives way to traffic on a roundabout, and every car gets on without running into another', async () => {
    const t = junctionTrack();
    const ring: Vec3[] = [];
    for (let k = 0; k < 32; k++) {
      const a = (k / 32) * 2 * Math.PI;
      ring.push([20 * Math.cos(a), 0, -60 - 20 * Math.sin(a)]);
    }
    t.lanes = [
      { id: 'ring', direction: 1, points: ring, speedLimit: 7, closed: true, next: [] },
      {
        id: 'east',
        direction: 1,
        points: [
          [90, 0, -60],
          [21, 0, -60],
        ],
        speedLimit: 8,
        closed: false,
        next: ['ring'],
      },
      {
        id: 'south',
        direction: 1,
        points: [
          [0, 0, 20],
          [0, 0, -39],
        ],
        speedLimit: 8,
        closed: false,
        next: ['ring'],
      },
    ];
    t.junctions = [];
    t.spawns = t.spawns.map((_, k) => ({ position: [60 + k * 3, 0, -20] as Vec3, yaw: 0 }));
    // Two per lane: a ring of six cars keeps gaps a joining car can take.
    t.agents = { ...t.agents, cars: 6 };
    const sim = await Sim.create({ seed: 8, bikes: [PULSE], track: t, race: false });
    sims.push(sim);
    const n = sim.agentKinds.length;
    const length = 2 * AGENT_KIND_SPECS.car.half[2];
    let closest = Infinity;
    for (let tick = 0; tick < 120 * SIM_HZ; tick++) {
      sim.step([]);
      const a = sim.snapshot().agents;
      for (let i = 0; i < n; i++)
        for (let j = i + 1; j < n; j++) {
          const d = Math.hypot(
            a[i * AGENT_STRIDE + AGENT.POS]! - a[j * AGENT_STRIDE + AGENT.POS]!,
            a[i * AGENT_STRIDE + AGENT.POS + 2]! - a[j * AGENT_STRIDE + AGENT.POS + 2]!,
          );
          closest = Math.min(closest, d);
        }
    }
    const a = sim.snapshot().agents;
    const onRing = [...Array(n).keys()].filter((i) => {
      const r = Math.hypot(
        a[i * AGENT_STRIDE + AGENT.POS]!,
        a[i * AGENT_STRIDE + AGENT.POS + 2]! + 60,
      );
      return Math.abs(r - 20) < 3;
    });
    expect(onRing).toHaveLength(n);
    expect(closest).toBeGreaterThan(length * 0.9);
  }, 120_000);
});
