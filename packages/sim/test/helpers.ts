import {
  computeStats,
  NEUTRAL_INPUT,
  SIM_DT,
  type BikeStats,
  type InputCommand,
} from '@street-rash/shared';
import { afterEach } from 'vitest';
import {
  SNAPSHOT,
  SNAPSHOT_STRIDE,
  Sim,
  type SimEvent,
  type StaticMap,
  type StaticShape,
} from '../src';

/** Flat ground: a 400 m wide strip running 2 km down -Z, tiled to stay under the box size limit. */
export const FLAT: StaticMap = {
  name: 'flat',
  shapes: [0, 1, 2, 3, 4].map((i): StaticShape => ({
    kind: 'box',
    halfExtents: [200, 0.5, 200],
    position: [0, -0.5, 200 - i * 400],
  })),
};

export const withShapes = (...shapes: StaticShape[]): StaticMap => ({
  name: 'test',
  shapes: [...FLAT.shapes, ...shapes],
});

export const PULSE = computeStats('pulse-200');

const sims: Sim[] = [];
afterEach(() => sims.splice(0).forEach((s) => s.dispose()));

export async function makeSim(
  options: { map?: StaticMap; bikes?: BikeStats[]; seed?: number } = {},
): Promise<Sim> {
  const sim = await Sim.create({
    seed: options.seed ?? 1,
    bikes: options.bikes ?? [PULSE],
    map: options.map ?? FLAT,
  });
  sims.push(sim);
  return sim;
}

export const input = (partial: Partial<InputCommand> = {}): InputCommand => ({
  ...NEUTRAL_INPUT,
  ...partial,
});

/** Run for `seconds`, collecting events and calling `each` after every tick. */
export function run(
  sim: Sim,
  seconds: number,
  cmd: InputCommand = NEUTRAL_INPUT,
  each?: () => void,
): SimEvent[] {
  const events: SimEvent[] = [];
  for (let i = 0; i < Math.round(seconds / SIM_DT); i++) {
    sim.step([cmd]);
    events.push(...sim.drainEvents());
    each?.();
  }
  return events;
}

export function pose(sim: Sim, rider = 0) {
  const r = sim.snapshot().riders;
  const o = rider * SNAPSHOT_STRIDE;
  const qx = r[o + SNAPSHOT.ROT]!;
  const qz = r[o + SNAPSHOT.ROT + 2]!;
  return {
    x: r[o + SNAPSHOT.POS]!,
    y: r[o + SNAPSHOT.POS + 1]!,
    z: r[o + SNAPSHOT.POS + 2]!,
    /** Y component of the body's up axis: 1 = perfectly upright. */
    uprightness: 1 - 2 * (qx * qx + qz * qz),
    lean: r[o + SNAPSHOT.LEAN]!,
    speed: r[o + SNAPSHOT.SPEED]!,
    compressionFront: r[o + SNAPSHOT.COMPRESSION_FRONT]!,
    compressionRear: r[o + SNAPSHOT.COMPRESSION_REAR]!,
  };
}

export const ofType = <T extends SimEvent['type']>(events: SimEvent[], type: T) =>
  events.filter((e): e is Extract<SimEvent, { type: T }> => e.type === type);
