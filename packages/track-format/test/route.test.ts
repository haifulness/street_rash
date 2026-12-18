import { describe, expect, it } from 'vitest';
import { MAIN_ROUTE, Path, RouteNetwork, type RoutePosition } from '../src';
import { figureEightTrack, forkTrack, junctionTrack, squareTrack } from '../src/testing';

/** Ride a path from `s0` to `s1` in 1 m steps, `lift` metres up, locating each point from the last. */
function ride(
  net: RouteNetwork,
  path: Path,
  s0: number,
  s1: number,
  lift = 0.5,
  start?: RoutePosition,
) {
  const out: RoutePosition[] = [];
  let prev = start ?? null;
  for (let s = s0; s <= s1; s += 1) {
    const p = path.pointAt(s);
    prev = net.locate(p.x, p.y + lift, p.z, prev);
    out.push(prev);
  }
  return out;
}

describe('RouteNetwork', () => {
  it('places points on the main route of a track without branches', () => {
    const net = new RouteNetwork(squareTrack());
    expect(net.locate(1, 0, -30)).toMatchObject({ path: MAIN_ROUTE, mainS: 30, onRoad: true });
    expect(net.locate(1, 0, -30).lateral).toBeCloseTo(1);
  });

  describe('figure-8 with a bridge', () => {
    const track = figureEightTrack();
    const net = new RouteNetwork(track);
    const L = net.main.length;

    it('tells the ground road from the bridge over it by height', () => {
      expect(net.locate(0, 0.5, 0).s).toBeLessThan(1); // or wrapped just under L
      expect(net.locate(0, 6.5, 0).s).toBeCloseTo(L / 2, 0);
    });

    it('keeps a rider on the ground road as it passes under the bridge, and on the bridge over it', () => {
      const under = ride(net, net.main, L - 20, L + 20);
      for (const p of under) expect(net.main.delta(0, p.s)).toBeGreaterThan(-21);
      for (const p of under) expect(Math.abs(net.main.delta(0, p.s))).toBeLessThan(21);
      const over = ride(net, net.main, L / 2 - 20, L / 2 + 20, 0.5);
      for (const p of over) expect(Math.abs(p.s - L / 2)).toBeLessThan(21);
    });

    it('measures a whole lap as steady progress', () => {
      const lap = ride(net, net.main, 0, L);
      for (let i = 1; i < lap.length; i++) {
        const step = net.main.delta(lap[i - 1]!.mainS, lap[i]!.mainS);
        expect(step).toBeGreaterThan(0.5);
        expect(step).toBeLessThan(1.5);
      }
    });
  });

  describe('fork', () => {
    const net = new RouteNetwork(forkTrack());
    const alley = net.path('alley').path;

    it('maps the branch evenly onto the stretch of route it replaces', () => {
      expect(net.mainS('alley', 0)).toBeCloseTo(20);
      expect(net.mainS('alley', alley.length / 2)).toBeCloseTo(50);
      expect(net.mainS('alley', alley.length)).toBeCloseTo(80);
    });

    it('follows a rider down the branch and back onto the route with no jump in progress', () => {
      const start = net.locate(0, 0.5, -10);
      const route = ride(net, net.main, 10, 19, 0.5, start);
      const branch = ride(net, alley, 1, alley.length - 1, 0.5, route.at(-1));
      const after = ride(net, net.main, 80, 100, 0.5, branch.at(-1));
      expect(branch.slice(5, -5).every((p) => p.path === 'alley')).toBe(true);
      expect(after.slice(10).every((p) => p.path === MAIN_ROUTE)).toBe(true);
      const all = [...route, ...branch, ...after];
      for (let i = 1; i < all.length; i++) {
        const step = all[i]!.mainS - all[i - 1]!.mainS;
        expect(step).toBeGreaterThanOrEqual(-0.01);
        expect(step).toBeLessThan(5);
      }
    });

    it('keeps a rider on the route past the fork', () => {
      const route = ride(net, net.main, 0, 100);
      expect(route.every((p) => p.path === MAIN_ROUTE)).toBe(true);
    });

    it('does not flicker between paths for a rider sitting where they split', () => {
      const onAlley = net.locate(4, 0.5, -24, {
        path: 'alley',
        s: 5,
        mainS: 24,
        lateral: 0,
        distance: 0,
        onRoad: true,
      });
      const onRoute = net.locate(1, 0.5, -24, net.locate(1, 0.5, -22));
      let a = onAlley;
      let r = onRoute;
      for (let k = 0; k < 20; k++) {
        const jitter = k % 2 ? 0.3 : -0.3;
        a = net.locate(4 + jitter, 0.5, -24, a);
        r = net.locate(1 + jitter, 0.5, -24, r);
        expect(a.path).toBe('alley');
        expect(r.path).toBe(MAIN_ROUTE);
      }
    });
  });

  describe('side street', () => {
    const net = new RouteNetwork(junctionTrack());

    it('puts a rider down the side street at the route distance where it leaves', () => {
      expect(net.locate(40, 0.5, -50)).toMatchObject({ path: 'side', mainS: 50, onRoad: true });
    });

    it('counts the middle of the junction as the route', () => {
      expect(net.locate(0, 0.5, -50).path).toBe(MAIN_ROUTE);
    });
  });

  it('throws for an unknown path', () => {
    expect(() => new RouteNetwork(squareTrack()).path('nowhere')).toThrow(/nowhere/);
  });
});
