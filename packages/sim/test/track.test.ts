import { computeStats } from '@street-rash/shared';
import { squareTrack } from '@street-rash/track-format/testing';
import { afterEach, describe, expect, it } from 'vitest';
import { mapFromTrack, Sim } from '../src';
import { input, pose, run } from './helpers';

const sims: Sim[] = [];
afterEach(() => sims.splice(0).forEach((s) => s.dispose()));

async function trackSim(riders = 1, track = squareTrack()) {
  const pulse = computeStats('pulse-200');
  const sim = await Sim.create({
    seed: 3,
    bikes: Array.from({ length: riders }, () => pulse),
    track,
    race: false,
  });
  sims.push(sim);
  return sim;
}

describe('track maps', () => {
  it('builds trimeshes, walls and bumps from the track', () => {
    const track = squareTrack();
    track.collision.boxes.push({
      name: 'b',
      halfExtents: [2, 3, 2],
      position: [10, 3, -50],
      yaw: 0.5,
    });
    track.bumps.push({ position: [0, -0.175, -40], yaw: 0, halfLength: 4, radius: 0.25 });
    const map = mapFromTrack(track);
    expect(map.shapes.map((s) => s.kind)).toEqual(['trimesh', 'box', 'cylinderX']);
    expect(map.spawns).toHaveLength(8);
  });

  it('lines riders up on the track grid', async () => {
    const sim = await trackSim(4);
    run(sim, 1);
    const grid = squareTrack().spawns;
    for (let i = 0; i < 4; i++) {
      const p = pose(sim, i);
      expect(p.x).toBeCloseTo(grid[i]!.position[0], 1);
      expect(p.z).toBeCloseTo(grid[i]!.position[2], 1);
    }
  });

  it('rides on a trimesh road: wheels find the surface and the bike stays up', async () => {
    const sim = await trackSim();
    run(sim, 4, input({ throttle: 1 }));
    const p = pose(sim);
    expect(sim.riderStatus(0).grounded).toBe(true);
    expect(p.uprightness).toBeGreaterThan(0.95);
    expect(p.speed).toBeGreaterThan(15);
    expect(p.z).toBeLessThan(-20);
    expect(p.y).toBeGreaterThan(0.2);
    expect(p.y).toBeLessThan(1.2);
  });

  it('feels the speed bumps from the track', async () => {
    const track = squareTrack();
    track.bumps.push({ position: [-1.5, -0.175, -12], yaw: 0, halfLength: 4, radius: 0.25 });
    const sim = await trackSim(1, track);
    let peak = 0;
    run(sim, 4, input({ throttle: 0.6 }), () => {
      peak = Math.max(peak, pose(sim).compressionFront);
    });
    expect(peak).toBeGreaterThan(0.04);
    expect(pose(sim).z).toBeLessThan(-14);
  });
});
