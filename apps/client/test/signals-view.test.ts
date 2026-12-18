import { SIGNAL } from '@street-rash/sim';
import type { TrackMeta } from '@street-rash/track-format';
import { junctionTrack } from '@street-rash/track-format/testing';
import { describe, expect, it } from 'vitest';
import { countdownText, litLamp, signalPosts } from '../src/render/signals-view';

/** The junction track with lights, a light facing down each road, and a lamp post that isn't one. */
function litJunction(): TrackMeta {
  const base = junctionTrack();
  return {
    ...base,
    junctions: base.junctions.map((j) => ({ ...j, signal: { green: 6, amber: 2, allRed: 1, offset: 0 } })),
    render: {
      ...base.render,
      props: [
        // On the route's kerb south of the junction, facing traffic coming up the route (+Z).
        { model: 'traffic_light_32', position: [4.5, 0, -40], yaw: 0 },
        // On the side street's kerb, facing traffic coming in along it (+X).
        { model: 'traffic_light_22', position: [12, 0, -54.5], yaw: Math.PI / 2 },
        { model: 'street_lamp', position: [4.5, 0, -44], yaw: 0 },
      ],
    },
  };
}

describe('live traffic lights', () => {
  it('lights the lamp for each colour, top to bottom', () => {
    expect(litLamp(SIGNAL.RED)).toBe(0);
    expect(litLamp(SIGNAL.AMBER)).toBe(1);
    expect(litLamp(SIGNAL.GREEN)).toBe(2);
  });

  it('counts down in whole seconds, rounded up, and is blank without lights', () => {
    expect(countdownText(5.98)).toBe('6');
    expect(countdownText(6)).toBe('6');
    expect(countdownText(0.01)).toBe('1');
    expect(countdownText(140)).toBe('99');
    expect(countdownText(Infinity)).toBe('');
  });

  it('gives each light the junction and approach it faces', () => {
    const posts = signalPosts(litJunction());
    expect(posts.map((p) => [p.prop.model, p.junction, p.group])).toEqual([
      ['traffic_light_32', 0, 0],
      ['traffic_light_22', 0, 1],
    ]);
  });

  it('leaves lights at a junction without a signal dark', () => {
    const track = litJunction();
    expect(signalPosts({ ...track, junctions: junctionTrack().junctions })).toEqual([]);
  });
});
