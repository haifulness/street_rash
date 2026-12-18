import { computeStats } from '@street-rash/shared';
import { squareTrack } from '@street-rash/track-format/testing';
import { afterEach, describe, expect, it } from 'vitest';
import { mapFromTrack, Sim } from '../src';
import { input, pose, run } from './helpers';

const sims: Sim[] = [];
afterEach(() => sims.splice(0).forEach((s) => s.dispose()));

/** The town's ramp profile: grade eases in over CURVE metres, holds at GRADE, eases out again. */
const GRADE = 0.07;
const CURVE = 35;

/** Height of a road raised by `rise` over `flat` metres centred `centre` metres down -Z. */
function profile(rise: number, flat: number, centre: number) {
  const h = Math.abs(rise);
  const straight = Math.max(0, (h - GRADE * CURVE) / GRADE);
  const ramp = 2 * CURVE + straight;
  const drop = (v: number) => {
    if (v <= 0) return 0;
    if (v < CURVE) return (GRADE * v * v) / (2 * CURVE);
    if (v < CURVE + straight) return (GRADE * CURVE) / 2 + GRADE * (v - CURVE);
    if (v < ramp) return h - (GRADE * (ramp - v) ** 2) / (2 * CURVE);
    return h;
  };
  return (z: number) => Math.sign(rise) * (h - drop(Math.abs(-z - centre) - flat / 2));
}

/** A straight 12 m road down -Z following `height`, in 1 m rows. */
function rampTrack(height: (z: number) => number, length: number) {
  const track = squareTrack();
  const vertices: number[] = [];
  const indices: number[] = [];
  for (let k = 0; k <= length; k++) {
    const z = 20 - k;
    vertices.push(-6, height(z), z, 6, height(z), z);
    if (k > 0) {
      const a = 2 * (k - 1);
      indices.push(a, a + 1, a + 3, a, a + 3, a + 2);
    }
  }
  track.collision.trimeshes = [{ name: 'road_col', surface: 'asphalt', vertices, indices }];
  track.spawns = [{ position: [0, height(0) + 0.6, 0], yaw: 0 }];
  return track;
}

/** Ride the fastest bike flat out with nitro held; the rider's height over the road and air time. */
async function rideOver(rise: number) {
  const height = profile(rise, rise > 0 ? 30 : 60, 260);
  const sim = await Sim.create({
    seed: 3,
    bikes: [computeStats('apex-1000')],
    map: mapFromTrack(rampTrack(height, 600)), // collision only: no traffic or walkers in the way
    race: false,
  });
  sims.push(sim);
  run(sim, 1);
  const rest = pose(sim).y - height(pose(sim).z);
  let lift = 0;
  let air = 0;
  let longestAir = 0;
  let topSpeed = 0;
  run(sim, 14, input({ throttle: 1, nitro: true }), () => {
    const p = pose(sim);
    if (p.z > -60 || p.z < -500) return; // the stretch round the ramps
    lift = Math.max(lift, p.y - height(p.z) - rest);
    air = sim.riderStatus(0).grounded ? 0 : air + 1;
    longestAir = Math.max(longestAir, air);
    topSpeed = Math.max(topSpeed, p.speed);
  });
  return { lift, longestAir, topSpeed, upright: pose(sim).uprightness, z: pose(sim).z };
}

describe('raised and sunk roads', () => {
  it('no crest of the overpass launches a bike flat out on nitro', async () => {
    const r = await rideOver(6.5);
    expect(r.z).toBeLessThan(-500); // rode the whole way over
    expect(r.topSpeed).toBeGreaterThan(40);
    expect(r.lift).toBeLessThan(0.4);
    expect(r.longestAir).toBeLessThanOrEqual(18); // wheels back down within 0.3 s
    expect(r.upright).toBeGreaterThan(0.9);
  });

  it('nor does the lip at the bottom of the underpass ramps', async () => {
    const r = await rideOver(-6);
    expect(r.z).toBeLessThan(-500);
    expect(r.lift).toBeLessThan(0.4);
    expect(r.longestAir).toBeLessThanOrEqual(18);
    expect(r.upright).toBeGreaterThan(0.9);
  });
});
