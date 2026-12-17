import { SIM_HZ } from '@street-rash/shared';
import { dot, length, v3, WORLD_UP, type V3 } from '../vec';

/** Beyond this tilt from vertical the bike counts as fallen over (65°). */
const MAX_UPRIGHT_TILT_COS = Math.cos((65 * Math.PI) / 180);
/** How often the last good riding spot (where a lost bike is brought back) is refreshed. */
export const SAFE_POINT_INTERVAL_TICKS = SIM_HZ;

/**
 * impact: hit something solid; fell: tipped over; agent: ran into a pedestrian, animal or vehicle;
 * hit: a weapon hit took the rider's last health.
 */
export type CrashCause = 'impact' | 'fell' | 'agent' | 'hit';

/**
 * Decide whether the last physics step knocked the rider off.
 * @param before velocity after the rider's own control impulses, just before the step
 * @param after velocity after the step: any big horizontal change came from hitting something
 */
export function detectCrash(
  before: V3,
  after: V3,
  up: V3,
  crashSpeedLoss: number,
): CrashCause | null {
  const horizontalChange = length(v3(after.x - before.x, 0, after.z - before.z));
  if (horizontalChange > crashSpeedLoss) return 'impact';
  if (dot(up, WORLD_UP) < MAX_UPRIGHT_TILT_COS) return 'fell';
  return null;
}
