import { SNAPSHOT_STRIDE, type SimSnapshot } from '@street-rash/sim';
import { Quaternion, type Object3D } from 'three';

const qa = new Quaternion();
const qb = new Quaternion();

/** Rider `index`'s value at `field` (see SNAPSHOT), blended between the previous and current tick. */
export function lerpField(
  prev: SimSnapshot,
  curr: SimSnapshot,
  alpha: number,
  index: number,
  field: number,
): number {
  const o = index * SNAPSHOT_STRIDE + field;
  const a = prev.riders[o] ?? 0;
  const b = curr.riders[o] ?? a;
  return a + (b - a) * alpha;
}

/**
 * Place an object at rider `index`'s pose between the previous and current tick.
 * `alpha` = 0 shows the previous tick, 1 the current one.
 */
export function applyInterpolatedPose(
  prev: SimSnapshot,
  curr: SimSnapshot,
  alpha: number,
  index: number,
  obj: Object3D,
): void {
  const o = index * SNAPSHOT_STRIDE;
  const a = prev.riders;
  const b = curr.riders;
  if (o + SNAPSHOT_STRIDE > b.length || o + SNAPSHOT_STRIDE > a.length) return;
  obj.position.set(
    lerp(a[o]!, b[o]!, alpha),
    lerp(a[o + 1]!, b[o + 1]!, alpha),
    lerp(a[o + 2]!, b[o + 2]!, alpha),
  );
  qa.set(a[o + 3]!, a[o + 4]!, a[o + 5]!, a[o + 6]!);
  qb.set(b[o + 3]!, b[o + 4]!, b[o + 5]!, b[o + 6]!);
  obj.quaternion.slerpQuaternions(qa, qb, alpha);
}

const lerp = (a: number, b: number, t: number): number => a + (b - a) * t;
