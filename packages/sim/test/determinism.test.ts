import { computeStats, type InputCommand } from '@street-rash/shared';
import { describe, expect, it } from 'vitest';
import { PROVING_GROUND, Rng } from '../src';
import { makeSim } from './helpers';

const BIKES = ['sparrow-110', 'pulse-200', 'apex-1000', 'boulevard-500'].flatMap((id) => [
  computeStats(id),
  computeStats(id),
]);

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
        nitro: rng.next() < 0.3,
      }));
    }
    log.push(current);
  }
  return log;
}

async function run(seed: number, log: InputCommand[][]) {
  const sim = await makeSim({ seed, bikes: BIKES, map: PROVING_GROUND });
  const events = [];
  for (const inputs of log) {
    sim.step(inputs);
    events.push(...sim.drainEvents());
  }
  expect(sim.tick).toBe(log.length);
  return { riders: Array.from(sim.snapshot().riders), events };
}

describe('determinism', () => {
  it('replays 8 bikes identically from the same seed and inputs over 1000 ticks', async () => {
    const log = inputLog(42, 1000, 8);
    const a = await run(7, log);
    const b = await run(7, log);
    expect(b.riders).toEqual(a.riders);
    expect(b.events).toEqual(a.events);
    expect(a.events.some((e) => e.type === 'nitroStart')).toBe(true);
  });

  it('diverges when the inputs differ', async () => {
    const a = await run(7, inputLog(1, 300, 8));
    const b = await run(7, inputLog(2, 300, 8));
    expect(b.riders).not.toEqual(a.riders);
  });
});
