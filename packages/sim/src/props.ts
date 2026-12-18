import RAPIER from '@dimforge/rapier3d-compat';
import type { TrackBox } from '@street-rash/track-format';
import { eulerQuat } from './vec';

/** A riding bike knocked a small prop over (it lies where it fell for the rest of the race). */
export interface PropKnock {
  riderId: number;
  /** Index into the track's knockable boxes, in `track.collision.boxes` order. */
  prop: number;
  x: number;
  z: number;
}

/**
 * Small street furniture (tables) that bikes ride through and knock over. Each is a sensor, so it
 * never stops a bike; once knocked it stops counting.
 */
export class KnockableProps {
  private readonly byHandle = new Map<number, number>();
  private readonly colliders: RAPIER.Collider[] = [];

  constructor(
    private readonly world: RAPIER.World,
    private readonly boxes: readonly TrackBox[],
  ) {
    const body = world.createRigidBody(RAPIER.RigidBodyDesc.fixed());
    boxes.forEach((box, i) => {
      const [hx, hy, hz] = box.halfExtents;
      const collider = world.createCollider(
        RAPIER.ColliderDesc.cuboid(hx, hy, hz)
          .setRotation(eulerQuat(0, box.yaw, 0))
          .setTranslation(...box.position)
          .setSensor(true),
        body,
      );
      this.byHandle.set(collider.handle, i);
      this.colliders.push(collider);
    });
  }

  /** Props that riding bikes went into this step. Each is knocked over once. */
  update(
    bikes: readonly { collider: RAPIER.Collider; crashed: boolean }[],
    out: PropKnock[],
  ): void {
    if (this.boxes.length === 0) return;
    bikes.forEach((bike, riderId) => {
      if (bike.crashed) return;
      this.world.intersectionPairsWith(bike.collider, (other) => {
        const prop = this.byHandle.get(other.handle);
        if (prop === undefined || !this.colliders[prop]!.isEnabled()) return;
        this.colliders[prop]!.setEnabled(false);
        const [x, , z] = this.boxes[prop]!.position;
        out.push({ riderId, prop, x, z });
      });
    });
  }
}
