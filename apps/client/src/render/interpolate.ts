import { SNAPSHOT_STRIDE, type SimSnapshot } from '@street-rash/sim';
import { Quaternion, type Object3D } from 'three';

const qa = new Quaternion();
const qb = new Quaternion();

/**
 * Place each object between its previous and current sim transform.
 * `alpha` = 0 shows the previous tick, 1 the current one.
 */
export function applyInterpolated(
  prev: SimSnapshot,
  curr: SimSnapshot,
  alpha: number,
  objects: readonly Object3D[],
): void {
  const a = prev.riders;
  const b = curr.riders;
  for (let i = 0; i < objects.length; i++) {
    const o = i * SNAPSHOT_STRIDE;
    if (o + SNAPSHOT_STRIDE > b.length) break;
    const obj = objects[i]!;
    obj.position.set(
      lerp(a[o]!, b[o]!, alpha),
      lerp(a[o + 1]!, b[o + 1]!, alpha),
      lerp(a[o + 2]!, b[o + 2]!, alpha),
    );
    qa.set(a[o + 3]!, a[o + 4]!, a[o + 5]!, a[o + 6]!);
    qb.set(b[o + 3]!, b[o + 4]!, b[o + 5]!, b[o + 6]!);
    obj.quaternion.slerpQuaternions(qa, qb, alpha);
  }
}

const lerp = (a: number, b: number, t: number): number => a + (b - a) * t;
