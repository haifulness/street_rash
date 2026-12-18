import RAPIER from '@dimforge/rapier3d-compat';
import { eulerQuat } from './vec';

type Vec3Tuple = readonly [number, number, number];

/** Static level geometry as plain data, so the renderer can draw exactly what the physics collides with. */
export type StaticShape =
  | {
      kind: 'box';
      halfExtents: Vec3Tuple;
      position: Vec3Tuple;
      /** Euler XYZ radians. */
      rotation?: Vec3Tuple;
      friction?: number;
      /** Hint for the renderer. */
      tag?: string;
    }
  | {
      /** Cylinder lying along X: speed bumps, pipes, kerbs. */
      kind: 'cylinderX';
      radius: number;
      halfLength: number;
      position: Vec3Tuple;
      /** Yaw in radians. */
      yaw?: number;
      friction?: number;
      tag?: string;
    }
  | {
      /** Triangle mesh in world space: road surfaces, terrain. */
      kind: 'trimesh';
      /** x, y, z per vertex. */
      vertices: Float32Array;
      /** Three vertex indices per triangle. */
      indices: Uint32Array;
      friction?: number;
      tag?: string;
    };

/** A starting-grid slot. Yaw 0 faces -Z. */
export interface SpawnPoint {
  /** Ground position; the bike is placed above it. */
  position: Vec3Tuple;
  yaw: number;
}

/**
 * Rapier shape casts (used by the wheels) start missing against boxes this large: measured clean up to
 * 400 m half-extents, ~75% misses at 2000 m. Tile large areas instead.
 */
export const MAX_BOX_HALF_EXTENT = 500;

export interface StaticMap {
  name: string;
  shapes: readonly StaticShape[];
  /** Starting grid, pole first. Without it riders line up two-wide behind the origin facing -Z. */
  spawns?: readonly SpawnPoint[];
}

export function buildMap(world: RAPIER.World, map: StaticMap): void {
  const body = world.createRigidBody(RAPIER.RigidBodyDesc.fixed());
  for (const shape of map.shapes) {
    let desc: RAPIER.ColliderDesc;
    if (shape.kind === 'box') {
      const [hx, hy, hz] = shape.halfExtents;
      if (Math.max(hx, hy, hz) > MAX_BOX_HALF_EXTENT) {
        throw new RangeError(
          `${map.name}: box half-extent ${Math.max(hx, hy, hz)} m exceeds ${MAX_BOX_HALF_EXTENT} m; split it into tiles`,
        );
      }
      const [rx, ry, rz] = shape.rotation ?? [0, 0, 0];
      desc = RAPIER.ColliderDesc.cuboid(hx, hy, hz).setRotation(eulerQuat(rx, ry, rz));
    } else if (shape.kind === 'trimesh') {
      // Without fixing internal edges a fast body meets the edges between road triangles as ghost
      // contacts with steep normals, and stops dead on flat road.
      desc = RAPIER.ColliderDesc.trimesh(shape.vertices, shape.indices, RAPIER.TriMeshFlags.FIX_INTERNAL_EDGES);
    } else {
      // Rapier cylinders run along Y; roll 90° about Z to lay them along X, then apply yaw.
      desc = RAPIER.ColliderDesc.cylinder(shape.halfLength, shape.radius).setRotation(
        eulerQuat(0, shape.yaw ?? 0, Math.PI / 2),
      );
    }
    const [x, y, z] = shape.kind === 'trimesh' ? [0, 0, 0] : shape.position;
    world.createCollider(desc.setTranslation(x, y, z).setFriction(shape.friction ?? 0.9), body);
  }
}
