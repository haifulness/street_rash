import { computeStats, SIM_HZ, type InputCommand } from '@street-rash/shared';
import { ovalTrack } from '@street-rash/track-format/testing';
import { afterEach, describe, expect, it } from 'vitest';
import { Bots, POLICE, SNAPSHOT, SNAPSHOT_STRIDE, Sim, type SimEvent } from '../src';

const PULSE = computeStats('pulse-200');
const sims: Sim[] = [];
afterEach(() => sims.splice(0).forEach((s) => s.dispose()));

async function patrolled(seed: number, racers: number) {
  const track = ovalTrack();
  track.laps = 20;
  const sim = await Sim.create({
    seed,
    bikes: Array.from({ length: racers }, () => PULSE),
    track,
    police: { count: 1, bike: PULSE },
  });
  sims.push(sim);
  const bots = new Bots(sim, track, { riders: [...Array(racers).keys()], player: 0, seed });
  return { sim, bots };
}

function run(sim: Sim, bots: Bots, seconds: number, events: SimEvent[]): void {
  const inputs: InputCommand[] = [];
  for (let t = 0; t < seconds * SIM_HZ; t++) {
    bots.drive(inputs);
    sim.step(inputs);
    events.push(...sim.drainEvents());
  }
}

const present = (sim: Sim, id: number): number =>
  sim.snapshot().riders[id * SNAPSHOT_STRIDE + SNAPSHOT.PRESENT]!;

describe('police', () => {
  it('rides parked and out of the race until it comes on duty', async () => {
    const { sim, bots } = await patrolled(3, 3);
    expect(sim.riderCount).toBe(4);
    expect(sim.racerCount).toBe(3);
    expect(sim.isPolice(3)).toBe(true);
    expect(present(sim, 3)).toBe(0);
    const events: SimEvent[] = [];
    run(sim, bots, POLICE.FIRST_SEC - 5, events);
    expect(present(sim, 3)).toBe(0);
    expect(events.some((e) => e.type === 'policeArrived')).toBe(false);
    // Standings are the racers only.
    expect(sim.race!.positions()).toHaveLength(3);
    expect(sim.riderStatus(3).race).toBeUndefined();
  });

  it('arrives behind a racer, hunts it with a baton, then leaves and is parked again', async () => {
    const { sim, bots } = await patrolled(7, 3);
    const events: SimEvent[] = [];
    run(sim, bots, POLICE.FIRST_SEC + 5, events);
    const arrived = events.find((e) => e.type === 'policeArrived');
    expect(arrived).toBeDefined();
    expect(present(sim, 3)).toBe(1);
    expect(sim.riderStatus(3).weapon).toBe('baton');

    run(sim, bots, POLICE.DUTY_MAX_SEC + POLICE.LEAVE_MAX_SEC + 5, events);
    const swings = events.filter((e) => e.type === 'swing' && e.riderId === 3);
    expect(swings.length).toBeGreaterThan(0);
    expect(events.some((e) => e.type === 'policeLeaving' && e.riderId === 3)).toBe(true);
    expect(events.some((e) => e.type === 'policeGone' && e.riderId === 3)).toBe(true);
  }, 60_000);

  it('repeats the same patrols from the same seed', async () => {
    const timeline = async () => {
      const { sim, bots } = await patrolled(11, 3);
      const events: SimEvent[] = [];
      run(sim, bots, POLICE.FIRST_SEC + 20, events);
      return events
        .filter((e) => e.type.startsWith('police') || (e.type === 'hit' && e.riderId === 3))
        .map((e) => `${e.tick}:${e.type}`);
    };
    const a = await timeline();
    expect(a.length).toBeGreaterThan(0);
    expect(await timeline()).toEqual(a);
  }, 60_000);
});
