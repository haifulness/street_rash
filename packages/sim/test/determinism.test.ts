import type { InputCommand } from '@street-rash/shared';
import { afterEach, describe, expect, it } from 'vitest';
import { Rng, Sim } from '../src';

const sims: Sim[] = [];
afterEach(() => sims.splice(0).forEach((s) => s.dispose()));

async function makeSim(seed: number, riderCount = 8): Promise<Sim> {
  const sim = await Sim.create({ seed, riderCount });
  sims.push(sim);
  return sim;
}

/** A varied, reproducible input log: each rider changes its controls every 30 ticks. */
function inputLog(seed: number, ticks: number, riders: number): InputCommand[][] {
  const rng = new Rng(seed);
  const log: InputCommand[][] = [];
  let current: InputCommand[] = [];
  for (let t = 0; t < ticks; t++) {
    if (t % 30 === 0) {
      current = Array.from({ length: riders }, () => ({
        throttle: rng.next(),
        brake: rng.next() < 0.2 ? rng.next() : 0,
        steer: rng.range(-1, 1),
        swing: rng.next() < 0.1,
        nitro: rng.next() < 0.05,
      }));
    }
    log.push(current);
  }
  return log;
}

async function run(seed: number, log: InputCommand[][]): Promise<Float64Array> {
  const sim = await makeSim(seed);
  for (const inputs of log) sim.step(inputs);
  expect(sim.tick).toBe(log.length);
  return sim.snapshot().riders.slice();
}

describe('determinism', () => {
  it('replays identically from the same seed and inputs over 1000 ticks', async () => {
    const log = inputLog(42, 1000, 8);
    const a = await run(7, log);
    const b = await run(7, log);
    expect(Array.from(b)).toEqual(Array.from(a));
  });

  it('diverges when the inputs differ', async () => {
    const a = await run(7, inputLog(1, 300, 8));
    const b = await run(7, inputLog(2, 300, 8));
    expect(Array.from(b)).not.toEqual(Array.from(a));
  });
});
