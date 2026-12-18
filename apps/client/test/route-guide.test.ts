import { forkTrack, junctionTrack } from '@street-rash/track-format/testing';
import { describe, expect, it } from 'vitest';
import { RouteGuide } from '../src/ui/route-guide';

const DT = 1 / 60;

/** Ride up the first leg of the square (toward −Z) at `speed` from z0 to z1; the hints seen, in order. */
function ride(guide: RouteGuide, z0: number, z1: number, speed: number, x = 0) {
  const hints: (string | null)[] = [];
  let offRoute = false;
  for (let z = z0; z > z1; z -= speed * DT) {
    const g = guide.update(x, 0, z, speed, DT);
    if (hints.at(-1) !== g.hint) hints.push(g.hint);
    offRoute ||= g.offRoute;
  }
  return { hints, offRoute };
}

describe('RouteGuide', () => {
  it('finds which side each fork turns off to', () => {
    const guide = new RouteGuide(forkTrack());
    expect(guide.forks).toEqual([{ id: 'alley', s: 20, side: 'right', label: 'ALLEY' }]);
  });

  it('announces a fork for two seconds before it, once', () => {
    const guide = new RouteGuide(forkTrack());
    // From well before the fork: the loop's last leg runs into the start at the origin (+X to 0),
    // then the first leg on toward −Z past the fork, 20 m in.
    const seen: (string | null)[] = [];
    let shown = 0;
    for (let d = -100; d < 30; d += 10 * DT) {
      const g = d < 0 ? guide.update(d, 0, 0, 10, DT) : guide.update(0, 0, -d, 10, DT);
      if (g.hint) shown += DT;
      if (seen.at(-1) !== g.hint) seen.push(g.hint);
    }
    expect(seen).toEqual([null, 'ALLEY →', null]);
    expect(shown).toBeCloseTo(2, 1);
  });

  it('says nothing on a stretch without forks', () => {
    const guide = new RouteGuide(forkTrack());
    expect(ride(guide, -90, -99, 20).hints).toEqual([null]);
  });

  it('tells a rider down a side street to turn back, not one on the route', () => {
    const guide = new RouteGuide(junctionTrack());
    expect(ride(guide, -30, -49, 10).offRoute).toBe(false);
    // Down the side street (it runs +X from the route at z = −50).
    let off = false;
    for (let x = 6; x < 40; x += 10 * DT) off ||= guide.update(x, 0, -50, 10, DT).offRoute;
    expect(off).toBe(true);
  });
});
