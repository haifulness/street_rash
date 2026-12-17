import type { InputCommand } from '@street-rash/shared';
import { SNAPSHOT, SNAPSHOT_STRIDE, type SimSnapshot } from '@street-rash/sim';
import { Path, type TrackMeta } from '@street-rash/track-format';

/**
 * Dev-only driver (`?autopilot`): follows the racing line, slowing for bends. For checking a whole
 * circuit (streaming, frame rate, collision) without driving it by hand.
 */
export class Autopilot {
  private readonly line: Path;

  constructor(track: TrackMeta) {
    this.line = new Path(track.racingLine, true);
  }

  drive(snap: SimSnapshot, rider: number): InputCommand {
    const o = rider * SNAPSHOT_STRIDE;
    const r = snap.riders;
    const x = r[o + SNAPSHOT.POS]!;
    const z = r[o + SNAPSHOT.POS + 2]!;
    const [qx, qy, qz, qw] = [r[o + 3]!, r[o + 4]!, r[o + 5]!, r[o + 6]!];
    // Heading: the bike's -Z axis.
    const fx = -2 * (qx * qz + qw * qy);
    const fz = -(1 - 2 * (qx * qx + qy * qy));
    const speed = r[o + SNAPSHOT.SPEED]!;
    const s = this.line.project(x, z).s;
    const target = this.line.pointAt(s + 8 + speed * 0.6);
    const dx = target.x - x;
    const dz = target.z - z;
    const angle = Math.atan2(fx * dz - fz * dx, fx * dx + fz * dz);
    const a = this.line.yawAt(s + 10);
    const b = this.line.yawAt(s + 40);
    const bend = Math.abs(Math.atan2(Math.sin(b - a), Math.cos(b - a)));
    const limit = bend > 0.9 ? 9 : bend > 0.5 ? 13 : bend > 0.25 ? 18 : 30;
    return {
      throttle: speed < limit ? 1 : 0,
      brake: speed > limit + 3 ? 0.6 : 0,
      steer: Math.max(-1, Math.min(1, angle * 2.2)),
      swing: false,
      nitro: false,
    };
  }
}
