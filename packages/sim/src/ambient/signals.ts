import { SIM_HZ } from '@street-rash/shared';
import type { TrackJunction } from '@street-rash/track-format';

/** A traffic light's colour. */
export const SIGNAL = { GREEN: 0, AMBER: 1, RED: 2 } as const;
export type Signal = (typeof SIGNAL)[keyof typeof SIGNAL];

/**
 * Traffic lights at the track's junctions, on a fixed cycle from the race tick, so they replay
 * exactly. Each junction has two groups of approaches: the first road listed at the junction (group
 * 0), and every other road meeting there (group 1). Group 0 gets green first; after its amber and an
 * all-red gap, group 1 gets the same. A junction without a signal is always green. Lights are for
 * traffic: racers may run a red, and the danger is the cross traffic.
 */
export class Signals {
  private readonly cycles: ({
    green: number;
    amber: number;
    allRed: number;
    offset: number;
  } | null)[];

  constructor(junctions: readonly TrackJunction[]) {
    this.cycles = junctions.map((j) => j.signal ?? null);
  }

  /** One per junction, in the track's order. */
  get count(): number {
    return this.cycles.length;
  }

  /** Colour shown to group `group` (0 or 1) of junction `junction` at `tick`. */
  state(junction: number, group: 0 | 1, tick: number): Signal {
    const c = this.cycles[junction];
    if (!c) return SIGNAL.GREEN;
    const t = this.phase(junction, group, tick);
    if (t < c.green) return SIGNAL.GREEN;
    if (t < c.green + c.amber) return SIGNAL.AMBER;
    return SIGNAL.RED;
  }

  /**
   * Seconds until group `group` of junction `junction` changes colour after `tick`: what the
   * countdown on the light shows. Infinity for a junction without lights.
   */
  remaining(junction: number, group: 0 | 1, tick: number): number {
    const c = this.cycles[junction];
    if (!c) return Infinity;
    const t = this.phase(junction, group, tick);
    if (t < c.green) return c.green - t;
    if (t < c.green + c.amber) return c.green + c.amber - t;
    return 2 * (c.green + c.amber + c.allRed) - t;
  }

  /** Seconds into the junction's cycle as group `group` sees it: green, amber, then red. */
  private phase(junction: number, group: 0 | 1, tick: number): number {
    const c = this.cycles[junction]!;
    const half = c.green + c.amber + c.allRed;
    const period = 2 * half;
    return (((tick / SIM_HZ + c.offset + (group === 1 ? half : 0)) % period) + period) % period;
  }

  /** Two values per junction: the colour for group 0, then for group 1. */
  snapshot(out: Uint8Array, tick: number): void {
    for (let j = 0; j < this.cycles.length; j++) {
      out[j * 2] = this.state(j, 0, tick);
      out[j * 2 + 1] = this.state(j, 1, tick);
    }
  }
}
