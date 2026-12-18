import { describe, expect, it } from 'vitest';
import { Nitro } from '../src';

const tickUntil = (n: Nitro, pressed: boolean, ticks: number) => {
  const changes = [];
  for (let i = 0; i < ticks; i++) changes.push(n.update(pressed, true));
  return changes.filter(Boolean);
};

describe('Nitro', () => {
  it('runs ready → active → cooldown → ready', () => {
    const n = new Nitro(3, 5);
    expect(n.update(true, true)).toBe('started');
    expect(n.phase).toBe('active');
    expect(tickUntil(n, false, 3)).toEqual(['ended']);
    expect(n.phase).toBe('cooldown');
    expect(tickUntil(n, false, 5)).toEqual(['ready']);
    expect(n.phase).toBe('ready');
  });

  it('a recharge cuts the cooldown, and a full one readies it', () => {
    const n = new Nitro(1, 100);
    n.update(true, true);
    n.cancel();
    expect(n.recharge(0.35)).toBe(false);
    expect(n.fraction).toBeCloseTo(0.35);
    expect(n.recharge(1)).toBe(true);
    expect(n.phase).toBe('ready');
    // Nothing to recharge while ready or boosting.
    expect(n.recharge(1)).toBe(false);
    n.update(false, true);
    n.update(true, true);
    expect(n.recharge(1)).toBe(false);
    expect(n.phase).toBe('active');
  });

  it('cannot fire during cooldown', () => {
    const n = new Nitro(1, 30);
    n.update(true, true);
    n.update(false, true); // ends → cooldown
    for (let i = 0; i < 5; i++) {
      expect(n.update(true, true)).not.toBe('started');
      n.update(false, true);
    }
    expect(n.phase).toBe('cooldown');
  });

  it('does not auto-fire when Enter is held through the cooldown', () => {
    const n = new Nitro(1, 3);
    const changes = tickUntil(n, true, 20);
    expect(changes.filter((c) => c === 'started')).toHaveLength(1);
    expect(n.phase).toBe('ready');
    expect(n.update(false, true)).toBeNull();
    expect(n.update(true, true)).toBe('started');
  });

  it('does not fire when not allowed', () => {
    const n = new Nitro(1, 1);
    expect(n.update(true, false)).toBeNull();
    expect(n.phase).toBe('ready');
  });

  it('reports progress as a fraction', () => {
    const n = new Nitro(4, 4);
    expect(n.fraction).toBe(1);
    n.update(true, true);
    expect(n.fraction).toBe(1);
    n.update(false, true);
    expect(n.fraction).toBe(0.75);
  });

  it('cancel moves an active boost into cooldown', () => {
    const n = new Nitro(10, 4);
    expect(n.cancel()).toBe(false);
    n.update(true, true);
    expect(n.cancel()).toBe(true);
    expect(n.phase).toBe('cooldown');
  });
});
