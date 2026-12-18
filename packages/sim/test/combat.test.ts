import { computeStats, SIM_HZ, WEAPON_IDS, type WeaponId } from '@street-rash/shared';
import { afterEach, describe, expect, it } from 'vitest';
import type { Bike } from '../src/bike/controller';
import {
  MAX_HEALTH,
  Sim,
  SNAPSHOT,
  SNAPSHOT_STRIDE,
  swingSide,
  type SimEvent,
  type StaticMap,
} from '../src';
import { FLAT, input, ofType, withShapes } from './helpers';

const PULSE = computeStats('pulse-200');
const SWING = input({ swing: true });
const IDLE = input();

describe('swing side', () => {
  const me = { x: 0, z: 0 };
  // Heading -Z: right is +X.
  const right = { x: 1, z: 0 };

  it('swings toward an opponent on the left or right', () => {
    expect(swingSide(me, right, [{ x: 1.5, z: 0 }])).toBe(1);
    expect(swingSide(me, right, [{ x: -1.5, z: 0 }])).toBe(-1);
  });

  it('uses the closest opponent', () => {
    expect(
      swingSide(me, right, [
        { x: 5, z: 0 },
        { x: -1, z: 1 },
      ]),
    ).toBe(-1);
  });

  it('judges opponents behind and ahead by which side they are on', () => {
    expect(swingSide(me, right, [{ x: -0.5, z: 6 }])).toBe(-1);
    expect(swingSide(me, right, [{ x: 0.5, z: -6 }])).toBe(1);
  });

  it('swings right when an opponent is dead ahead or nobody is there', () => {
    expect(swingSide(me, right, [{ x: 0, z: -4 }])).toBe(1);
    expect(swingSide(me, right, [])).toBe(1);
  });

  it('follows the rider heading, not the world axes', () => {
    // Heading +X (yaw -π/2): right is +Z.
    expect(swingSide(me, { x: 0, z: 1 }, [{ x: 0, z: 2 }])).toBe(1);
    expect(swingSide(me, { x: 0, z: 1 }, [{ x: 0, z: -2 }])).toBe(-1);
  });
});

const sims: Sim[] = [];
afterEach(() => sims.splice(0).forEach((s) => s.dispose()));

/** Riders side by side, `gap` metres apart across the road, all facing -Z. */
async function sideBySide(weapons: WeaponId[], gap = 1.3, map: StaticMap = FLAT): Promise<Sim> {
  const spawns = weapons.map((_, i) => ({
    position: [i * gap, 0, 0] as [number, number, number],
    yaw: 0,
  }));
  const sim = await Sim.create({
    seed: 3,
    bikes: weapons.map(() => PULSE),
    weapons,
    map: { ...map, spawns },
  });
  sims.push(sim);
  // Let the bikes settle on their suspension.
  for (let i = 0; i < 90; i++) sim.step([]);
  sim.drainEvents();
  return sim;
}

/** Press Space for one tick, then let go and run until the swing and its cooldown are over. */
function swingOnce(sim: Sim, rider = 0): SimEvent[] {
  const events: SimEvent[] = [];
  const press = Array.from({ length: sim.riderCount }, (_, i) => (i === rider ? SWING : IDLE));
  sim.step(press);
  events.push(...sim.drainEvents());
  for (let i = 0; i < SIM_HZ * 1.5; i++) {
    sim.step([]);
    events.push(...sim.drainEvents());
  }
  return events;
}

const x = (sim: Sim, rider: number) =>
  sim.snapshot().riders[rider * SNAPSHOT_STRIDE + SNAPSHOT.POS]!;

describe('swings', () => {
  it('starts on the press of Space, not while it is held', async () => {
    const sim = await sideBySide(['hand', 'hand'], 6);
    const events: SimEvent[] = [];
    for (let i = 0; i < SIM_HZ * 2; i++) {
      sim.step([SWING]);
      events.push(...sim.drainEvents());
    }
    expect(ofType(events, 'swing')).toHaveLength(1);
  });

  it('ignores Space until the last swing and its cooldown are over', async () => {
    const sim = await sideBySide(['bat', 'hand'], 6);
    const events: SimEvent[] = [];
    // Tap Space every 8 ticks for 0.8 s: a swing plus its cooldown takes about 1 s.
    for (let i = 0; i < SIM_HZ * 0.8; i++) {
      sim.step([i % 8 === 0 ? SWING : IDLE]);
      events.push(...sim.drainEvents());
    }
    expect(ofType(events, 'swing')).toHaveLength(1);
    expect(sim.riderStatus(0).swingReady).toBe(false);
    for (let i = 0; i < SIM_HZ; i++) sim.step([]);
    expect(sim.riderStatus(0).swingReady).toBe(true);
  });

  it('swings toward the opponent beside the rider', async () => {
    const sim = await sideBySide(['hand', 'hand'], 6);
    expect(ofType(swingOnce(sim, 0), 'swing')[0]!.side).toBe(1);
    expect(ofType(swingOnce(sim, 1), 'swing')[0]!.side).toBe(-1);
  });
});

describe('hits', () => {
  it('damages and shoves the rider beside, once per swing', async () => {
    const sim = await sideBySide(['bat', 'hand']);
    const before = x(sim, 1);
    const events = swingOnce(sim);
    const hits = ofType(events, 'hit');
    expect(hits).toHaveLength(1);
    expect(hits[0]).toMatchObject({ riderId: 0, targetId: 1, weapon: 'bat', side: 1, damage: 25 });
    expect(sim.riderStatus(1).health).toBe(MAX_HEALTH - 25);
    // Shoved away from the attacker, but not knocked off.
    expect(x(sim, 1)).toBeGreaterThan(before + 0.2);
    expect(sim.riderStatus(1).crashed).toBe(false);
    expect(sim.riderStatus(0).health).toBe(MAX_HEALTH);
  });

  it("a landed hit takes some of the striker's nitro cooldown off", async () => {
    const sim = await sideBySide(['bat', 'hand']);
    const nitro = (sim as unknown as { bikes: Bike[] }).bikes[0]!.nitro;
    nitro.update(true, true);
    nitro.cancel();
    const before = nitro.fraction;
    expect(ofType(swingOnce(sim), 'hit')).toHaveLength(1);
    // A third of the cooldown for the hit, on top of the time the swing took.
    const elapsed = 1 + SIM_HZ * 1.5;
    const plain = before + elapsed / (PULSE.nitroCooldownSec * SIM_HZ);
    expect(nitro.fraction).toBeGreaterThan(plain + 0.3);
  });

  it('misses a rider out of reach', async () => {
    const sim = await sideBySide(['hand', 'hand'], 3);
    expect(ofType(swingOnce(sim), 'hit')).toHaveLength(0);
  });

  it('never wears a weapon out', async () => {
    const sim = await sideBySide(['bottle', 'hand']);
    const events: SimEvent[] = [];
    for (let i = 0; i < 8 && !sim.riderStatus(1).crashed; i++) {
      events.push(...swingOnce(sim));
      regroup(sim);
    }
    expect(ofType(events, 'hit').length).toBeGreaterThan(3);
    expect(sim.riderStatus(0).weapon).toBe('bottle');
  });

  it('knocks a rider off at zero health and takes a better weapon', async () => {
    const sim = await sideBySide(['hand', 'bat']);
    const events: SimEvent[] = [];
    // The target drifts after each shove, so pull the bikes back together between swings.
    for (let i = 0; i < 8 && !sim.riderStatus(1).crashed; i++) {
      events.push(...swingOnce(sim));
      regroup(sim);
    }
    const knock = ofType(events, 'crash').find((e) => e.riderId === 1);
    expect(knock?.cause).toBe('hit');
    expect(ofType(events, 'hit').filter((e) => e.targetId === 1)).toHaveLength(4);
    expect(sim.riderStatus(1).health).toBe(0);
    expect(ofType(events, 'weaponSwap')).toEqual([
      expect.objectContaining({ riderId: 0, targetId: 1, weapon: 'bat', gave: 'hand' }),
    ]);
    expect(sim.riderStatus(0).weapon).toBe('bat');
    expect(sim.riderStatus(1).weapon).toBe('hand');
  });

  it('keeps weapons when the knocked-down rider had a worse one', async () => {
    const sim = await sideBySide(['bat', 'hand']);
    const events: SimEvent[] = [];
    for (let i = 0; i < 4 && !sim.riderStatus(1).crashed; i++) {
      events.push(...swingOnce(sim));
      regroup(sim);
    }
    expect(sim.riderStatus(1).crashed).toBe(true);
    expect(ofType(events, 'weaponSwap')).toHaveLength(0);
    expect(sim.riderStatus(0).weapon).toBe('bat');
  });

  it('cannot hit a rider who is already down', async () => {
    const sim = await sideBySide(['bat', 'hand']);
    for (let i = 0; i < 4 && !sim.riderStatus(1).crashed; i++) {
      swingOnce(sim);
      regroup(sim);
    }
    expect(sim.riderStatus(1).crashed).toBe(true);
    expect(ofType(swingOnce(sim), 'hit')).toHaveLength(0);
  });
});

describe('health', () => {
  // No weapon has an advantage: every one, and the kick, takes four hits.
  it.each(WEAPON_IDS.map((w) => [w, 4] as const))(
    'a %s knocks a rider off in %i hits',
    async (weapon, hits) => {
      const sim = await sideBySide([weapon, 'hand']);
      const events: SimEvent[] = [];
      for (let i = 0; i < 8 && !sim.riderStatus(1).crashed; i++) {
        events.push(...swingOnce(sim));
        regroup(sim);
      }
      expect(sim.riderStatus(1).crashed).toBe(true);
      expect(ofType(events, 'hit').filter((e) => e.targetId === 1)).toHaveLength(hits);
    },
  );

  it('crashes cost no health', async () => {
    const wall = { kind: 'box', halfExtents: [10, 1.5, 0.5], position: [0, 1.5, -80] } as const;
    const sim = await sideBySide(['hand'], 0, withShapes(wall));
    const events: SimEvent[] = [];
    for (let i = 0; i < SIM_HZ * 15 && ofType(events, 'remount').length === 0; i++) {
      const crashed = events.some((e) => e.type === 'crash');
      sim.step([input({ throttle: crashed ? 0 : 1 })]);
      events.push(...sim.drainEvents());
      expect(sim.riderStatus(0).health).toBe(MAX_HEALTH);
    }
    expect(ofType(events, 'crash')[0]?.cause).toBe('impact');
    expect(ofType(events, 'remount')).toHaveLength(1);
  });

  it('gets back on with full health after a knockdown', async () => {
    const sim = await sideBySide(['bat', 'hand']);
    for (let i = 0; i < 4 && !sim.riderStatus(1).crashed; i++) {
      swingOnce(sim);
      regroup(sim);
    }
    expect(sim.riderStatus(1).health).toBe(0);
    const events: SimEvent[] = [];
    for (let i = 0; i < SIM_HZ * 15 && ofType(events, 'remount').length === 0; i++) {
      sim.step([]);
      events.push(...sim.drainEvents());
    }
    expect(ofType(events, 'remount')).toHaveLength(1);
    expect(sim.riderStatus(1).health).toBe(MAX_HEALTH);
  });
});

/** Put rider 1 back beside rider 0 (shoves push it away), upright and still. */
function regroup(sim: Sim): void {
  const bikes = (sim as unknown as { bikes: Bike[] }).bikes;
  const [a, b] = [bikes[0]!, bikes[1]!];
  if (a.crashed || b.crashed) return;
  const p = a.body.translation();
  b.body.setTranslation({ x: p.x + 1.3, y: p.y, z: p.z }, true);
  b.body.setRotation(a.body.rotation(), true);
  b.body.setLinvel({ x: 0, y: 0, z: 0 }, true);
  b.body.setAngvel({ x: 0, y: 0, z: 0 }, true);
  for (let i = 0; i < 30; i++) sim.step([]);
}
