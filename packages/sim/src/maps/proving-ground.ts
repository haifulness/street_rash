import type { StaticMap, StaticShape } from '../map';

/**
 * Flat test area for tuning bike physics: a long straight with speed bumps, a jump ramp,
 * a crash wall and loose obstacles. Riders spawn near the origin facing -Z.
 */
const shapes: StaticShape[] = [
  { kind: 'box', halfExtents: [400, 0.5, 400], position: [0, -0.5, 0], tag: 'ground' },
];

// Speed bumps across the main straight: 7.5 cm tall humps every 12 m.
for (let i = 0; i < 5; i++) {
  shapes.push({
    kind: 'cylinderX',
    radius: 0.25,
    halfLength: 4,
    position: [0, -0.175, -60 - i * 12],
    tag: 'bump',
  });
}

// Kicker ramp 1.2 m high at the end of the straight.
shapes.push({
  kind: 'box',
  halfExtents: [3, 0.1, 4],
  position: [0, 0.55, -180],
  rotation: [0.15, 0, 0],
  tag: 'ramp',
});

// Crash wall off to the right of the start.
shapes.push({ kind: 'box', halfExtents: [8, 1.5, 0.5], position: [30, 1.5, -40], tag: 'wall' });

// Pillars to weave through on the left.
for (let i = 0; i < 6; i++) {
  shapes.push({
    kind: 'box',
    halfExtents: [0.4, 1, 0.4],
    position: [-25 + (i % 2) * 3, 1, -30 - i * 15],
    tag: 'pillar',
  });
}

export const PROVING_GROUND: StaticMap = { name: 'proving-ground', shapes };
