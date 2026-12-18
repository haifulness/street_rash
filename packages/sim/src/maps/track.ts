import type { Surface, TrackMeta } from '@street-rash/track-format';
import type { StaticMap, StaticShape } from '../map';

/** Tyre grip on each road surface (Rapier friction coefficient). */
export const SURFACE_FRICTION: Record<Surface, number> = {
  asphalt: 0.9,
  concrete: 0.85,
  dirt: 0.7,
  grass: 0.6,
};

/** Collision and starting grid of a track: its trimeshes, boxes and speed bumps. */
export function mapFromTrack(track: TrackMeta): StaticMap {
  const shapes: StaticShape[] = [];
  for (const mesh of track.collision.trimeshes) {
    shapes.push({
      kind: 'trimesh',
      vertices: Float32Array.from(mesh.vertices),
      indices: Uint32Array.from(mesh.indices),
      friction: SURFACE_FRICTION[mesh.surface],
      tag: mesh.surface,
    });
  }
  for (const box of track.collision.boxes) {
    // Knockable props are sensors the sim adds separately (`KnockableProps`).
    if (box.knockable) continue;
    shapes.push({
      kind: 'box',
      halfExtents: box.halfExtents,
      position: box.position,
      rotation: [0, box.yaw, 0],
      friction: 0.5,
      tag: 'wall',
    });
  }
  for (const bump of track.bumps) {
    shapes.push({
      kind: 'cylinderX',
      radius: bump.radius,
      halfLength: bump.halfLength,
      position: bump.position,
      yaw: bump.yaw,
      tag: 'bump',
    });
  }
  return { name: track.id, shapes, spawns: track.spawns };
}
