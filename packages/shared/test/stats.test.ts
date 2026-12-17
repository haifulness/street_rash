import { describe, expect, it } from 'vitest';
import {
  BIKES,
  COMPONENTS,
  MAX_COMPONENT_LEVEL,
  SPEC_STATS,
  STOCK_LEVELS,
  computeStats,
  getBike,
  type ComponentLevels,
} from '../src';

const maxed = Object.fromEntries(
  COMPONENTS.map((c) => [c, MAX_COMPONENT_LEVEL]),
) as ComponentLevels;

describe('bike catalog', () => {
  it('has unique ids and one free starter', () => {
    expect(new Set(BIKES.map((b) => b.id)).size).toBe(BIKES.length);
    expect(BIKES.filter((b) => b.price === 0)).toHaveLength(1);
  });

  it('rejects unknown bikes', () => {
    expect(() => getBike('nope')).toThrow(RangeError);
  });
});

describe('computeStats', () => {
  it('produces positive, finite physics values for every bike', () => {
    for (const bike of BIKES) {
      for (const value of Object.values(computeStats(bike.id))) {
        expect(Number.isFinite(value) && value > 0).toBe(true);
      }
    }
  });

  it('ranks the superbike fastest and the starter slowest', () => {
    const speeds = BIKES.map((b) => computeStats(b.id).topSpeed);
    expect(computeStats('apex-1000').topSpeed).toBe(Math.max(...speeds));
    expect(computeStats('sparrow-110').topSpeed).toBe(Math.min(...speeds));
  });

  it('improves stats with upgrades', () => {
    const stock = computeStats('pulse-200');
    const up = computeStats('pulse-200', maxed);
    expect(up.topSpeed).toBeGreaterThan(stock.topSpeed);
    expect(up.accel).toBeGreaterThan(stock.accel);
    expect(up.brakeDecel).toBeGreaterThan(stock.brakeDecel);
    expect(up.grip).toBeGreaterThan(stock.grip);
    expect(up.maxHealth).toBeGreaterThan(stock.maxHealth);
    expect(up.nitroCooldownSec).toBeLessThan(stock.nitroCooldownSec);
    expect(up.suspensionDamping).toBeGreaterThan(stock.suspensionDamping);
  });

  it('still improves a top-rated stat when upgraded', () => {
    expect(computeStats('apex-1000', maxed).topSpeed).toBeGreaterThan(
      computeStats('apex-1000').topSpeed,
    );
  });

  it.each([4, -1, 1.5, Number.NaN])('rejects component level %s', (level) => {
    expect(() => computeStats('pulse-200', { ...STOCK_LEVELS, engine: level })).toThrow(RangeError);
  });

  it('accepts the maximum level of 3 on every component', () => {
    expect(() => computeStats('pulse-200', maxed)).not.toThrow();
  });
});

describe('SPEC_STATS', () => {
  it('sits within the roster range and cannot be modified', () => {
    const speeds = BIKES.map((b) => computeStats(b.id).topSpeed);
    expect(SPEC_STATS.topSpeed).toBeGreaterThan(Math.min(...speeds));
    expect(SPEC_STATS.topSpeed).toBeLessThan(Math.max(...speeds));
    expect(Object.isFrozen(SPEC_STATS)).toBe(true);
  });
});
