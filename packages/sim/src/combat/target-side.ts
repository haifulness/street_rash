/** Which side a swing goes: -1 left, 1 right. */
export type Side = -1 | 1;

interface Point {
  x: number;
  z: number;
}

/**
 * The side to swing at: toward the closest opponent, judged by the rider's right vector. With nobody
 * around the swing still goes toward the closest opponent anywhere, or right if there is none.
 * An opponent dead ahead or behind counts as right.
 */
export function swingSide(me: Point, right: Point, opponents: readonly Point[]): Side {
  let best: Point | undefined;
  let bestD = Infinity;
  for (const o of opponents) {
    const d = (o.x - me.x) ** 2 + (o.z - me.z) ** 2;
    if (d < bestD) {
      bestD = d;
      best = o;
    }
  }
  if (!best) return 1;
  const side = (best.x - me.x) * right.x + (best.z - me.z) * right.z;
  return side < 0 ? -1 : 1;
}
