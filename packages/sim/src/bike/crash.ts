import { SIM_HZ } from '@street-rash/shared';
import { dot, length, v3, WORLD_UP, type V3 } from '../vec';

/** Seconds a knocked-off rider spends on the ground before respawning. */
export const CRASH_RECOVERY_SEC = 2.5;
export const CRASH_RECOVERY_TICKS = Math.round(CRASH_RECOVERY_SEC * SIM_HZ);
/** Beyond this tilt from vertical the bike counts as fallen over (65°). */
const MAX_UPRIGHT_TILT_COS = Math.cos((65 * Math.PI) / 180);
/** How often the respawn point is refreshed while riding cleanly. */
export const SAFE_POINT_INTERVAL_TICKS = SIM_HZ;

export type CrashCause = 'impact' | 'fell';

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
