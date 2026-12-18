import { computeStats } from '@street-rash/shared';
import { describe, expect, it } from 'vitest';
import { RIDER_STATE, Sim, SNAPSHOT, type SimEvent } from '../src';
import type { Bike } from '../src/bike/controller';
import { Recovery } from '../src/bike/recovery';
import { v3 } from '../src/vec';
import { input, makeSim, ofType, pose, PULSE, run, withShapes } from './helpers';

/** Let a fresh bike drop onto its suspension. */
async function settled(options: Parameters<typeof makeSim>[0] = {}): Promise<Sim> {
  const sim = await makeSim(options);
  run(sim, 1.5);
  return sim;
}

describe('suspension', () => {
  it('settles on both wheels with partial compression and no bounce', async () => {
    const sim = await settled();
    const a = pose(sim);
    run(sim, 0.5);
    const b = pose(sim);
    expect(sim.riderStatus(0).grounded).toBe(true);
    expect(b.compressionFront).toBeGreaterThan(0.02);
    expect(b.compressionFront).toBeLessThan(PULSE.suspensionTravel);
    expect(b.compressionRear).toBeGreaterThan(0.02);
    expect(Math.abs(b.y - a.y)).toBeLessThan(0.005);
    expect(b.uprightness).toBeGreaterThan(0.999);
  });

  it('kicks the bike up over a speed bump at town speed without crashing', async () => {
    const bump = {
      kind: 'cylinderX',
      radius: 0.25,
      halfLength: 4,
      position: [0, -0.175, -20],
    } as const;
    const sim = await settled({ map: withShapes(bump) });
    const baseline = pose(sim).y;
    let maxRise = 0;
    const events = run(sim, 4, input({ throttle: 1 }), () => {
      maxRise = Math.max(maxRise, pose(sim).y - baseline);
    });
    expect(pose(sim).z).toBeLessThan(-30);
    // Roughly the bump's height: a clear hop, not soaked up by the suspension.
    expect(maxRise).toBeGreaterThan(0.035);
    expect(ofType(events, 'crash')).toHaveLength(0);
  });
});

describe('ground contact', () => {
  it('keeps both wheels on flat ground every tick at rest and at full speed', async () => {
    const sim = await settled();
    let misses = 0;
    const check = () => {
      const p = pose(sim);
      if (p.compressionFront === 0 || p.compressionRear === 0) misses++;
    };
    run(sim, 3, input(), check);
    run(sim, 15, input({ throttle: 1 }), check);
    expect(misses).toBe(0);
  });

  it('rejects oversized map boxes', async () => {
    await expect(
      makeSim({
        map: {
          name: 'huge',
          shapes: [{ kind: 'box', halfExtents: [2000, 1, 10], position: [0, 0, 0] }],
        },
      }),
    ).rejects.toThrow(/split it into tiles/);
  });
});

describe('drive', () => {
  it('accelerates towards but never past top speed', async () => {
    const sim = await settled();
    let fastest = 0;
    run(sim, 25, input({ throttle: 1 }), () => {
      fastest = Math.max(fastest, sim.riderStatus(0).forwardSpeed);
    });
    expect(fastest).toBeLessThanOrEqual(PULSE.topSpeed);
    expect(fastest).toBeGreaterThan(PULSE.topSpeed * 0.85);
    expect(pose(sim).z).toBeLessThan(-300); // forward is -Z
  });

  it('a faster bike is faster', async () => {
    const sim = await settled({ bikes: [computeStats('sparrow-110')] });
    run(sim, 10, input({ throttle: 1 }));
    const fast = await settled({ bikes: [computeStats('apex-1000')] });
    run(fast, 10, input({ throttle: 1 }));
    expect(fast.riderStatus(0).forwardSpeed).toBeGreaterThan(sim.riderStatus(0).forwardSpeed + 10);
  });

  it('brakes to a stop, then reverses slowly while S is held', async () => {
    const sim = await settled();
    run(sim, 4, input({ throttle: 1 }));
    const speed = sim.riderStatus(0).forwardSpeed;
    const stopTime = speed / PULSE.brakeDecel;
    run(sim, stopTime + 0.3, input({ brake: 1 }));
    expect(Math.abs(sim.riderStatus(0).forwardSpeed)).toBeLessThan(1);
    run(sim, 3, input({ brake: 1 }));
    const reverse = sim.riderStatus(0).forwardSpeed;
    expect(reverse).toBeLessThan(-1);
    expect(reverse).toBeGreaterThanOrEqual(-4.01);
  });

  it('coasts to a stop on its own', async () => {
    const sim = await settled();
    run(sim, 2, input({ throttle: 1 }));
    run(sim, 30);
    expect(Math.abs(sim.riderStatus(0).forwardSpeed)).toBeLessThan(0.05);
  });
});

describe('steering', () => {
  it('turns right on D and left on A, leaning into the turn', async () => {
    for (const steer of [1, -1]) {
      const sim = await settled();
      run(sim, 2, input({ throttle: 1 }));
      const start = pose(sim);
      run(sim, 1.5, input({ throttle: 0.6, steer }));
      const end = pose(sim);
      expect(Math.sign(end.x - start.x)).toBe(steer);
      expect(Math.abs(end.x - start.x)).toBeGreaterThan(2);
      expect(Math.sign(end.lean)).toBe(steer);
    }
  });

  it('does not turn on the spot', async () => {
    const sim = await settled();
    const yaw = () => sim.snapshot().riders[4]!; // quaternion y ≈ sin(yaw / 2)
    const start = yaw();
    run(sim, 2, input({ steer: 1 }));
    expect(yaw()).toBeCloseTo(start, 3);
  });

  it('stays upright through 30 s of hard slaloms and circles', async () => {
    const sim = await settled();
    let worst = 1;
    const events = [];
    for (let i = 0; i < 30; i++) {
      const steer = [1, -1, 1, 0.5, -0.3][i % 5]!;
      events.push(
        ...run(sim, 1, input({ throttle: 1, steer, nitro: i % 7 === 0 }), () => {
          worst = Math.min(worst, pose(sim).uprightness);
        }),
      );
    }
    expect(ofType(events, 'crash')).toHaveLength(0);
    expect(worst).toBeGreaterThan(0.95);
  });
});

describe('nitro', () => {
  it('boosts speed beyond the normal top speed, then cools down', async () => {
    const sim = await settled();
    run(sim, 20, input({ throttle: 1 }));
    const cruising = sim.riderStatus(0).forwardSpeed;
    const events = run(sim, 0.1, input({ throttle: 1, nitro: true }));
    expect(ofType(events, 'nitroStart')).toHaveLength(1);
    run(sim, PULSE.nitroDurationSec - 0.2, input({ throttle: 1 }));
    expect(sim.riderStatus(0).forwardSpeed).toBeGreaterThan(cruising + 3);

    const after = run(sim, 0.5, input({ throttle: 1 }));
    expect(ofType(after, 'nitroEnd')).toHaveLength(1);
    expect(sim.riderStatus(0).nitro.phase).toBe('cooldown');
  });

  it('ignores Enter during cooldown and is ready again after it', async () => {
    const sim = await settled();
    run(sim, 0.05, input({ nitro: true }));
    run(sim, PULSE.nitroDurationSec + 0.1);
    let starts = 0;
    for (let i = 0; i < 10; i++) {
      starts += ofType(run(sim, 0.05, input({ nitro: true })), 'nitroStart').length;
      run(sim, 0.05);
    }
    expect(starts).toBe(0);
    const events = run(sim, PULSE.nitroCooldownSec);
    expect(ofType(events, 'nitroReady')).toHaveLength(1);
    expect(ofType(run(sim, 0.05, input({ nitro: true })), 'nitroStart')).toHaveLength(1);
  });
});

describe('crashes', () => {
  const wall = { kind: 'box', halfExtents: [10, 1.5, 0.5], position: [0, 1.5, -80] } as const;

  it('knocks the rider off at a wall; they get up, walk back, stand the bike up and ride on', async () => {
    const sim = await settled({ map: withShapes(wall) });
    const events: SimEvent[] = [];
    const states: number[] = [];
    let riderAwayFromBike = 0;
    // Full throttle until the crash, then hands off so the recovered bike doesn't ride in again.
    for (let i = 0; i < 900; i++) {
      const crashed = events.some((e) => e.type === 'crash');
      events.push(...run(sim, 1 / 60, input({ throttle: crashed ? 0 : 1 })));
      const r = sim.snapshot().riders;
      const state = r[SNAPSHOT.RIDER_STATE]!;
      if (states.at(-1) !== state) states.push(state);
      if (state === RIDER_STATE.DOWN) {
        const d = Math.hypot(r[SNAPSHOT.RIDER_POS]! - r[0]!, r[SNAPSHOT.RIDER_POS + 2]! - r[2]!);
        riderAwayFromBike = Math.max(riderAwayFromBike, d);
      }
    }
    const crashes = ofType(events, 'crash');
    expect(crashes).toHaveLength(1);
    expect(crashes[0]!.cause).toBe('impact');
    // Every step of the recovery, in order, then riding again.
    expect(states).toEqual([
      RIDER_STATE.RIDING,
      RIDER_STATE.THROWN,
      RIDER_STATE.DOWN,
      RIDER_STATE.GETTING_UP,
      RIDER_STATE.WALKING,
      RIDER_STATE.LIFTING,
      RIDER_STATE.MOUNTING,
      RIDER_STATE.RIDING,
    ]);
    // The rider lands apart from the bike: the two are separate.
    expect(riderAwayFromBike).toBeGreaterThan(0.5);
    const remounts = ofType(events, 'remount');
    expect(remounts).toHaveLength(1);
    const seconds = (remounts[0]!.tick - crashes[0]!.tick) / 60;
    expect(seconds).toBeGreaterThan(3);
    expect(seconds).toBeLessThan(9);
    run(sim, 1);
    expect(sim.riderStatus(0).crashed).toBe(false);
    expect(pose(sim).uprightness).toBeGreaterThan(0.99);
    // Back on the bike where it came to rest by the wall, not sent back to an earlier spot.
    expect(pose(sim).z).toBeGreaterThan(-80);
    expect(pose(sim).z).toBeLessThan(-60);
  });

  it('lets the player walk the rider after a fall and stand the bike up with the swing button', async () => {
    const sim = await settled({ map: withShapes(wall) });
    sim.setWalkControl(0, true);
    const events: SimEvent[] = [];
    // Ride into the wall, then wait without input until the rider is on their feet.
    for (let i = 0; i < 600 && sim.riderStatus(0).riderState !== RIDER_STATE.WALKING; i++) {
      const crashed = events.some((e) => e.type === 'crash');
      events.push(...run(sim, 1 / 60, input({ throttle: crashed ? 0 : 1 })));
    }
    expect(sim.riderStatus(0).riderState).toBe(RIDER_STATE.WALKING);
    // Without input the rider just stands there: no walking back on their own.
    const feet = () => {
      const r = sim.snapshot().riders;
      return { x: r[SNAPSHOT.RIDER_POS]!, z: r[SNAPSHOT.RIDER_POS + 2]! };
    };
    const still = feet();
    run(sim, 6);
    expect(sim.riderStatus(0).riderState).toBe(RIDER_STATE.WALKING);
    expect(Math.hypot(feet().x - still.x, feet().z - still.z)).toBeLessThan(0.01);
    // The rider lands facing the wall they hit, so walking on is blocked; turn round (A/D), then walk (W).
    const blocked = feet();
    run(sim, 0.5, input({ throttle: 1 }));
    expect(Math.hypot(feet().x - blocked.x, feet().z - blocked.z)).toBeLessThan(0.3);
    run(sim, Math.PI / 3.2, input({ steer: 1 }));
    const before = feet();
    run(sim, 0.5, input({ throttle: 1 }));
    expect(Math.hypot(feet().x - before.x, feet().z - before.z)).toBeGreaterThan(1);
    // Walk to the bike: turn towards it and go, then press swing within reach.
    for (let i = 0; i < 900 && !sim.riderStatus(0).canLift; i++) {
      const r = sim.snapshot().riders;
      const yaw = r[SNAPSHOT.RIDER_YAW]!;
      const want = Math.atan2(
        -(r[0]! - r[SNAPSHOT.RIDER_POS]!),
        -(r[2]! - r[SNAPSHOT.RIDER_POS + 2]!),
      );
      const turn = Math.atan2(Math.sin(want - yaw), Math.cos(want - yaw));
      run(
        sim,
        1 / 60,
        input({
          throttle: Math.abs(turn) < 0.4 ? 1 : 0,
          steer: Math.max(-1, Math.min(1, -turn * 3)),
        }),
      );
    }
    expect(sim.riderStatus(0).canLift).toBe(true);
    const after = [...run(sim, 0.05, input({ swing: true })), ...run(sim, 3)];
    expect(ofType(after, 'remount')).toHaveLength(1);
    expect(sim.riderStatus(0).crashed).toBe(false);
  });

  it('brings back a bike that ended up inside a building', async () => {
    // A solid block beside the road, like a row of shophouses.
    const block = { kind: 'box', halfExtents: [3, 4, 20], position: [12, 4, -60] } as const;
    const sim = await settled({ map: withShapes(wall, block) });
    const events: SimEvent[] = [];
    for (let i = 0; i < 600 && sim.riderStatus(0).riderState !== RIDER_STATE.WALKING; i++) {
      const crashed = events.some((e) => e.type === 'crash');
      events.push(...run(sim, 1 / 60, input({ throttle: crashed ? 0 : 1 })));
    }
    expect(sim.riderStatus(0).riderState).toBe(RIDER_STATE.WALKING);
    // Shove the fallen bike into the middle of the block, as a hard tumble through its wall would.
    const body = (sim as unknown as { bikes: Bike[] }).bikes[0]!.body;
    body.setTranslation({ x: 12, y: 1, z: -60 }, true);
    run(sim, 1 / 60);
    const t = body.translation();
    expect(Math.abs(t.x - 12) > 3 || Math.abs(t.z + 60) > 20).toBe(true);
    // And the rider gets back on as usual.
    const after = run(sim, 15);
    expect(ofType(after, 'remount')).toHaveLength(1);
  });

  it('keeps the other riders racing while one is down', async () => {
    const sim = await settled({ map: withShapes(wall), bikes: [PULSE, PULSE] });
    let downTicks = 0;
    let other = 0;
    for (let i = 0; i < 600; i++) {
      sim.step([input({ throttle: 1 }), input({ throttle: 0.4 })]);
      if (!sim.riderStatus(0).crashed) continue;
      downTicks++;
      other = Math.max(other, sim.riderStatus(1).forwardSpeed);
    }
    expect(downTicks).toBeGreaterThan(60);
    expect(other).toBeGreaterThan(5);
  });

  it('ignores throttle and nitro while knocked off', async () => {
    const sim = await settled({ map: withShapes(wall) });
    // Drive into the wall until the crash happens.
    for (let i = 0; i < 600 && !sim.riderStatus(0).crashed; i++)
      run(sim, 1 / 60, input({ throttle: 1 }));
    run(sim, 1); // let it tumble and settle on the ground
    const before = pose(sim);
    const events = run(sim, 0.8, input({ throttle: 1, nitro: true }));
    expect(sim.riderStatus(0).crashed).toBe(true);
    expect(Math.hypot(pose(sim).x - before.x, pose(sim).z - before.z)).toBeLessThan(0.5);
    expect(ofType(events, 'nitroStart')).toHaveLength(0);
  });

  it('survives rolling gently into a wall', async () => {
    const sim = await settled({ map: withShapes({ ...wall, position: [0, 1.5, -6] }) });
    const events = run(sim, 4, input({ throttle: 0.15 }));
    expect(ofType(events, 'crash')).toHaveLength(0);
  });

  it('a tougher bike survives an impact that knocks a fragile one off', async () => {
    const speedInto = async (id: string) => {
      const sim = await settled({
        bikes: [computeStats(id)],
        map: withShapes({ ...wall, position: [0, 1.5, -10] }),
      });
      return ofType(run(sim, 4, input({ throttle: 1 })), 'crash').length;
    };
    expect(await speedInto('apex-1000')).toBe(1);
    expect(await speedInto('thumper-350')).toBe(0);
  });
});

describe('jumps', () => {
  it('flies off a ramp and lands without crashing', async () => {
    const ramp = {
      kind: 'box',
      halfExtents: [3, 0.1, 4],
      position: [0, 0.55, -100],
      rotation: [0.15, 0, 0],
    } as const;
    const sim = await settled({ map: withShapes(ramp) });
    let airborneTicks = 0;
    let peak = 0;
    const events = run(sim, 9, input({ throttle: 1 }), () => {
      if (!sim.riderStatus(0).grounded) airborneTicks++;
      peak = Math.max(peak, pose(sim).y);
    });
    expect(airborneTicks).toBeGreaterThan(20);
    expect(peak).toBeGreaterThan(1.5);
    expect(ofType(events, 'crash')).toHaveLength(0);
    expect(pose(sim).uprightness).toBeGreaterThan(0.98);
  });
});

describe('stats', () => {
  it('can be swapped at runtime', async () => {
    const sim = await settled();
    sim.setStats(0, { ...PULSE, topSpeed: 10 });
    run(sim, 10, input({ throttle: 1 }));
    expect(sim.riderStatus(0).forwardSpeed).toBeLessThanOrEqual(10);
    expect(sim.stats(0).topSpeed).toBe(10);
    expect(() => sim.stats(5)).toThrow(RangeError);
  });
});

describe('riders on foot', () => {
  it('a bike knocks a walking rider down again, but leaves one lying or lifting the bike', () => {
    const r = new Recovery();
    r.start(v3(0, 1, 0), v3(10, 0, 0), 0);
    r.state = RIDER_STATE.WALKING;
    expect(r.knock(v3(8, 0, 0))).toBe(true);
    expect(r.state).toBe(RIDER_STATE.THROWN);
    r.state = RIDER_STATE.DOWN;
    expect(r.knock(v3(8, 0, 0))).toBe(false);
    r.state = RIDER_STATE.LIFTING;
    expect(r.knock(v3(8, 0, 0))).toBe(false);
  });
});
