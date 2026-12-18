import { describe, expect, it } from 'vitest';
import { racePayout } from '../src';

describe('race payout', () => {
  it('pays for place, knockdowns and clean laps', () => {
    expect(racePayout({ position: 1, finished: true, knockdowns: 2, cleanLaps: 3 })).toEqual({
      place: 1200,
      knockdowns: 100,
      cleanLaps: 300,
      total: 1600,
    });
  });

  it('pays no place money to riders who did not finish', () => {
    expect(racePayout({ position: 3, finished: false, knockdowns: 1, cleanLaps: 1 }).total).toBe(
      150,
    );
  });
});
