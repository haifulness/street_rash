import { NEUTRAL_INPUT, SIM_DT } from '@street-rash/shared';
import { afterEach, describe, expect, it } from 'vitest';
import { RIDER_HALF_EXTENTS, SNAPSHOT_STRIDE, Sim } from '../src';

const sims: Sim[] = [];
afterEach(() => sims.splice(0).forEach((s) => s.dispose()));

async function makeSim(riderCount = 1): Promise<Sim> {
  const sim = await Sim.create({ seed: 1, riderCount });
  sims.push(sim);
  return sim;
}

const position = (sim: Sim, rider = 0) => {
  const r = sim.snapshot().riders;
  const o = rider * SNAPSHOT_STRIDE;
  return { x: r[o]!, y: r[o + 1]!, z: r[o + 2]! };
};

const runFor = (sim: Sim, seconds: number, input = NEUTRAL_INPUT) => {
  for (let i = 0; i < Math.round(seconds / SIM_DT); i++) sim.step([input]);
};

describe('Sim', () => {
  it('rejects an invalid rider count', async () => {
    await expect(Sim.create({ seed: 1, riderCount: 0 })).rejects.toThrow(/riderCount/);
  });

  it('spawns every rider on a two-wide grid and reports it', async () => {
    const sim = await makeSim(8);
    expect(sim.riderCount).toBe(8);
    expect(sim.snapshot().riders.length).toBe(8 * SNAPSHOT_STRIDE);
    expect(position(sim, 0).x).toBeLessThan(0);
    expect(position(sim, 1).x).toBeGreaterThan(0);
    expect(position(sim, 2).z).toBeGreaterThan(position(sim, 0).z);
    const spawned = sim.drainEvents().filter((e) => e.type === 'riderSpawned');
    expect(spawned.map((e) => e.riderId)).toEqual([0, 1, 2, 3, 4, 5, 6, 7]);
    expect(sim.drainEvents()).toEqual([]);
  });

  it('drops a rider onto the ground where it comes to rest', async () => {
    const sim = await makeSim();
    runFor(sim, 2);
    expect(position(sim).y).toBeCloseTo(RIDER_HALF_EXTENTS.y, 1);
  });

  it('moves forward (-Z) on throttle and stops when braking', async () => {
    const sim = await makeSim();
    runFor(sim, 1);
    const start = position(sim);
    runFor(sim, 2, { ...NEUTRAL_INPUT, throttle: 1 });
    const moved = position(sim);
    expect(moved.z).toBeLessThan(start.z - 5);
    expect(Math.abs(moved.x - start.x)).toBeLessThan(0.1);

    runFor(sim, 3, { ...NEUTRAL_INPUT, brake: 1 });
    const a = position(sim);
    runFor(sim, 0.5);
    const b = position(sim);
    expect(Math.abs(b.z - a.z)).toBeLessThan(0.05);
  });

  it('turns right on positive steer', async () => {
    const sim = await makeSim();
    runFor(sim, 1);
    const start = position(sim);
    runFor(sim, 1.5, { ...NEUTRAL_INPUT, throttle: 1, steer: 1 });
    expect(position(sim).x).toBeGreaterThan(start.x + 1);
  });

  it('treats a missing or malformed input as neutral', async () => {
    const sim = await makeSim();
    runFor(sim, 1);
    const start = position(sim);
    sim.step([]);
    sim.step([{ ...NEUTRAL_INPUT, throttle: Number.NaN }]);
    expect(position(sim).z).toBeCloseTo(start.z, 3);
  });
});
